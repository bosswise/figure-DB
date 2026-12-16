#!/usr/bin/env python3
"""수집 공통 기반: robots 존중 HTTP, 간격/캐시, 정규화, 중복 검사, 대기열 적재.

원칙
- 공식 제품/목록 페이지만 읽는다. 로그인·우회·프록시 회전 없음.
- robots.txt를 호스트마다 먼저 확인한다. 404면 제한 파일 없음으로 보되
  설정 간격을 지키고, 403이면 그 호스트는 막힌 것으로 보고 중단한다.
- robots의 Crawl-delay가 설정 간격보다 크면 그 값을 따른다.
- 429/503은 Retry-After를 존중해 최대 1회만 재시도하고, 그래도 막히면
  해당 어댑터만 실패로 기록한다(다른 제조사 수집은 계속).
- 사진은 내려받지 않는다. URL + 공식 페이지 URL + 출처 표기 문구만 기록.
- 후보는 status=pending_review 로만 적재한다. 자동 게시 없음.
"""
import hashlib, html, json, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib import robotparser

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from candidate_intake import dedupe, norm_key, proposed_filenames  # noqa: E402

CACHE_DIR = ROOT / ".cache" / "collectors"


class BlockedError(RuntimeError):
    pass


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def text_lines(page):
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", page, flags=re.S)
    return [l.strip() for l in html.unescape(re.sub(r"<[^>]+>", "\n", text)).splitlines() if l.strip()]


def after_label(lines, labels):
    for i, l in enumerate(lines):
        if l in labels and i + 1 < len(lines):
            return lines[i + 1]
    return None


class HttpClient:
    def __init__(self, user_agent, min_interval=3.0, use_cache=True):
        self.ua = user_agent
        self.min_interval = min_interval
        self.use_cache = use_cache
        self._last_at = {}       # host -> monotonic
        self._robots = {}        # host -> (parser|None, crawl_delay)
        self.requests = 0
        self.cache_hits = 0

    # -- robots ---------------------------------------------------------
    def _load_robots(self, scheme, host):
        if host in self._robots:
            return self._robots[host]
        url = f"{scheme}://{host}/robots.txt"
        parser, delay = None, None
        try:
            body, _ = self._raw_get(url, respect_interval=False)
            parser = robotparser.RobotFileParser()
            parser.parse(body.splitlines())
            delay = parser.crawl_delay(self.ua) or parser.crawl_delay("*")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                parser = None  # 제한 파일 없음
            elif e.code in (401, 403):
                raise BlockedError(f"robots.txt {e.code} {url}: 호스트가 자동 접근을 막음")
            else:
                parser = None
        except Exception:
            parser = None
        self._robots[host] = (parser, float(delay) if delay else None)
        return self._robots[host]

    def check_robots(self, url):
        parts = urllib.parse.urlsplit(url)
        parser, delay = self._load_robots(parts.scheme, parts.netloc)
        if parser is not None and not parser.can_fetch(self.ua, url):
            raise BlockedError(f"robots.txt가 금지한 경로: {url}")
        return delay

    # -- fetching -------------------------------------------------------
    def _wait(self, host, interval):
        last = self._last_at.get(host)
        if last is not None:
            gap = interval - (time.monotonic() - last)
            if gap > 0:
                time.sleep(gap)
        self._last_at[host] = time.monotonic()

    def _raw_get(self, url, respect_interval=True, interval=None):
        host = urllib.parse.urlsplit(url).netloc
        if respect_interval:
            self._wait(host, interval if interval is not None else self.min_interval)
        req = urllib.request.Request(url, headers={
            "User-Agent": self.ua, "Accept-Language": "ja,en;q=0.8,ko;q=0.6"})
        self.requests += 1
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode("utf-8", "ignore"), r.url

    def get(self, url, cache_ttl_sec=1800):
        """robots 확인 -> 캐시 -> 간격 준수 GET. (body, final_url) 반환."""
        delay = self.check_robots(url)
        interval = max(self.min_interval, delay or 0)
        cache_file = CACHE_DIR / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".json")
        if self.use_cache and cache_file.exists():
            try:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                age = time.time() - cached["fetched_at_epoch"]
                if age < cache_ttl_sec:
                    self.cache_hits += 1
                    return cached["body"], cached["final_url"]
            except Exception:
                pass
        try:
            body, final_url = self._raw_get(url, interval=interval)
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                retry_after = e.headers.get("Retry-After") if e.headers else None
                wait = min(int(retry_after), 120) if (retry_after or "").isdigit() else 30
                print(f"RATE_LIMIT {e.code} {url}: {wait}s 대기 후 1회 재시도", file=sys.stderr)
                time.sleep(wait)
                body, final_url = self._raw_get(url, interval=interval)
            elif e.code in (401, 403):
                raise BlockedError(f"HTTP {e.code} {url}: 접근 차단, 우회하지 않음")
            else:
                raise
        if self.use_cache:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(
                {"url": url, "final_url": final_url, "fetched_at_epoch": time.time(),
                 "body": body}, ensure_ascii=False), encoding="utf-8")
        return body, final_url


class Adapter:
    """제조사 어댑터 인터페이스.

    discover(client, cfg) -> [제품 페이지 URL, ...]  (공식 목록에서, 최신순)
    parse(url, page) -> {"fields": {...}, "extracted": {...},
                         "image_urls": [...], "warnings": [...]}
    fields는 candidate_schema.json의 fields와 같은 키를 쓴다. 모르는 값은 None.
    extracted에는 원문 제원(가격 통화, 발매월, 소재, 스케일 비율 등)을 남긴다.
    """
    name = "base"
    manufacturer_db = None
    attribution = "출처: 제조사 공식 제품 페이지"

    def discover(self, client, cfg):
        raise NotImplementedError

    def parse(self, url, page):
        raise NotImplementedError


# 공식 표기 -> 기존 DB 제조사 표기 정규화
MANUFACTURER_MAP = {
    "Good Smile Company": "GOODSMILE",
    "Good Smile Arts Shanghai": "GOODSMILE아츠상하이",
    "Orange Rouge": "Orange Rouge",
    "ORANGE ROUGE": "Orange Rouge",
    "Max Factory": "Max Factory",
    "MAX FACTORY": "Max Factory",
    "FREEing": "FREEing",
    "FREEING": "FREEing",
    "Phat!": "Phat!",
    "APEX": "APEX", "AEPX": "APEX",
    "ALTER": "Alter", "Alter": "Alter",
    "Medicos": "Medicos", "MEDICOS": "Medicos",
    "Medicos 엔터테인먼트": "Medicos",
    "FuRyu": "FuRyu", "FURYU": "FuRyu", "フリュー株式会社": "FuRyu",
}


def dedupe_with_english(fields, items):
    """기존 1차 키 검사 + 영문명 완전일치 검사."""
    result = dedupe(fields, items)
    english = norm_key(fields.get("english_name"))
    if english:
        matched = [it["uid"] for it in items if norm_key(it.get("english_name")) == english]
        if matched:
            result = {"verdict": "duplicate",
                      "matched_uids": sorted(set(result["matched_uids"] + matched)),
                      "similar": result["similar"]}
    return result


def build_candidate(adapter, url, parsed, items, max_images=6):
    fields = {
        "manufacturer": None, "series": None, "character": None, "scale": None,
        "original_price": None, "limited": None, "position": None, "category": None,
        "real_name": None, "release_date": None, "search_keyword": None,
        "english_name": None, "memo": None,
    }
    fields.update({k: v for k, v in parsed.get("fields", {}).items() if k in fields})
    if fields["manufacturer"]:
        lowered = {k.casefold(): v for k, v in MANUFACTURER_MAP.items()}
        fields["manufacturer"] = lowered.get(fields["manufacturer"].casefold(),
                                             fields["manufacturer"])
    if not fields["search_keyword"]:
        fields["search_keyword"] = fields["english_name"] or fields["character"]

    # 사진 순서 규칙(docs/photo_policy.md): 1번은 본체 전신 사진이어야 한다.
    # 받침대/박스/부품/설명서/특전으로 보이는 URL은 뒤로 보낸다.
    _tail_keys = ("stand", "base", "box", "package", "parts", "manual",
                  "instruction", "bonus", "acrylic", "badge", "keyring")
    _urls = list(dict.fromkeys(parsed.get("image_urls", [])))
    image_urls = ([u for u in _urls if not any(k in u.lower() for k in _tail_keys)]
                  + [u for u in _urls if any(k in u.lower() for k in _tail_keys)])[:max_images]
    existing = {img for it in items for img in it.get("images", [])}
    filenames = proposed_filenames(fields, len(image_urls), existing)
    attribution = parsed.get("attribution") or adapter.attribution
    copyright_line = (parsed.get("extracted") or {}).get("copyright")
    if copyright_line:
        attribution = f"{attribution} / {copyright_line}"

    warnings = list(parsed.get("warnings", []))
    if len(image_urls) < 3:
        warnings.append(f"공식 사진 URL {len(image_urls)}장만 추출됨(목표 3장). 검수 시 공식 페이지에서 보완할 것")
    warnings.append("이미지 출처 정책 확인 전에는 공식 사진을 복사/게시하지 않음 (URL+출처만 기록)")
    warnings.append("사진 순서 검수 필수: 1번이 본체 전신 사진인지 눈으로 확인하고, 받침대/박스/부품/설명서/특전 사진은 뒤로 보낼 것")

    return {
        "candidate_id": hashlib.sha256(url.encode()).hexdigest()[:16],
        "status": "pending_review",
        "source": {"type": "manufacturer_watch", "adapter": adapter.name,
                   "url": url, "fetched_at": now_iso()},
        "fields": fields,
        "extracted": parsed.get("extracted", {}),
        "images": [{"source_url": u, "source_type": "official_page",
                    "rights_status": "unknown", "proposed_filename": fn,
                    "page_url": url, "attribution": attribution}
                   for u, fn in zip(image_urls, filenames)],
        "dedupe": dedupe_with_english(fields, items),
        "proposed_uid": None,  # 승인 시점에 부여, 반려 시 번호 소비 안 함
        "extraction_warnings": warnings,
        "review": {"reviewed_at": None, "decision": None, "note": None},
        "created_at": now_iso(),
    }
