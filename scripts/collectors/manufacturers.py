#!/usr/bin/env python3
"""제조사별 어댑터: 굿스마일(계열 전체), APEX, 알터, Medicos, 후류.

전부 공식 목록/제품 페이지만 읽는다. 막힌 곳(코토부키야 403 등)은
config/collectors.json에 상태와 대안을 기록하고 어댑터를 만들지 않는다.
"""
import html, re, urllib.parse
from .base import Adapter, after_label, text_lines


def _og(page):
    og = dict(re.findall(r'<meta[^>]+property="(og:[^"]+)"[^>]+content="([^"]*)"', page))
    return {k: html.unescape(v) for k, v in og.items()}


class GoodSmileAdapter(Adapter):
    """goodsmile.com 공식 스토어. GOODSMILE/Orange Rouge/Max Factory/FREEing/
    Phat!/상하이 계열이 한 스토어에 모여 있어 기존 DB 약 88%를 커버한다.
    감시: 메인(/en)의 최신·예약 제품 링크. 예약 마감 캘린더는 JS 렌더링이라
    정적 수집 대상에서 제외한다."""
    name = "goodsmile"
    attribution = "출처: Good Smile Company 공식 제품 페이지"

    def discover(self, client, cfg):
        urls = []
        for watch in cfg["watch_urls"]:
            page, _ = client.get(watch, cache_ttl_sec=1800)
            for href in re.findall(r'href="(https://www\.goodsmile\.com/en/product/\d+/[^"]+)"', page):
                title = urllib.parse.unquote_plus(href.rsplit("/", 1)[-1])
                if any(k in title for k in cfg.get("exclude_title_keywords", [])):
                    continue
                if cfg.get("include_title_prefixes") and not any(
                        title.startswith(p) for p in cfg["include_title_prefixes"]):
                    continue
                if href not in urls:
                    urls.append(href)
        return urls

    def parse(self, url, page):
        og = _og(page)
        lines = text_lines(page)
        title = (og.get("og:title") or "").split("｜")[0].strip()
        series = after_label(lines, {"Series"})
        spec = after_label(lines, {"Specifications"})
        sculptor = after_label(lines, {"Sculptor"})
        manufacturer = after_label(lines, {"Manufacturer"})
        price = next((l for l in lines if re.fullmatch(r"[￥¥][\d,]+", l)), None)
        number = None
        for i, l in enumerate(lines):
            if l == title and i + 1 < len(lines) and re.fullmatch(r"\d{3,4}", lines[i + 1]):
                number = lines[i + 1]
                break
        english = title
        if number and title.startswith("Nendoroid "):
            english = f"Nendoroid {number} " + title[len("Nendoroid "):]
        height = re.search(r"Approximately\s+(\d+)\s*mm", spec or "")
        ratio = re.search(r"\b(1/\d+)\s*scale", spec or "", re.I)
        material = re.search(r"(Painted plastic|Painted PVC|PVC|ABS|plastic)", spec or "", re.I)
        copyright_line = next((l for l in lines if l.startswith("©")), None)
        # 갤러리 이미지: /gsc-webrevo.../product/image/<제품id>/... 상대경로 포함.
        # 페이지 하단 관련 제품 이미지(다른 제품 id)가 섞이므로 자기 제품 id만 남긴다.
        # 2026-12-15 실측: 제품 3건에서 자기 id 갤러리 5/9/5장 안정 추출.
        product_id_match = re.search(r"/product/(\d+)/", url)
        product_id = product_id_match.group(1) if product_id_match else None
        images = []
        for src in re.findall(r'(?:src|data-zoom-src)="([^"]+/product/image/[^"]+\.(?:jpg|png|webp))"', page):
            absolute = urllib.parse.urljoin(url, html.unescape(src))
            if product_id and f"/product/image/{product_id}/" not in absolute:
                continue
            if absolute not in images:
                images.append(absolute)
        if og.get("og:image") and og["og:image"] not in images:
            if not product_id or f"/product/image/{product_id}/" in og["og:image"]:
                images.append(og["og:image"])
        # JSON-LD: gtin(JAN)과 예약 기간. availabilityStarts는 예약 개시일이지
        # 발매일이 아니므로 release_date로 쓰지 않는다.
        jan = preorder_start = preorder_end = None
        ld = re.search(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S)
        if ld:
            raw = ld.group(1)
            for key in ("gtin", "availabilityStarts", "availabilityEnds"):
                m = re.search(rf'"{key}"\s*:\s*"([^"]*)"', raw)
                if m and key == "gtin":
                    jan = m.group(1)
                elif m and key == "availabilityStarts":
                    preorder_start = m.group(1)
                elif m:
                    preorder_end = m.group(1)
        position = None
        for prefix, pos in [("Nendoroid", "Nendoroid"), ("figma", "figma"),
                            ("POP UP PARADE", "Scale"), ("MODEROID", "plastic model")]:
            if title.startswith(prefix):
                position = pos
                break
        warnings = [f"한국어 제품명/시리즈 변환 검수 필요: 공식 Series={series}"]
        if price:
            warnings.append(f"가격 검수 필요: 공식가 {price} JPY. DB 기록가는 원화 기준이라 환산/국내가 확인 전에는 비워 둠")
        warnings.append("발매일 검수 필요: 영문 공식 페이지 정적 HTML에 확정 발매일이 없음")
        return {
            "fields": {
                "manufacturer": manufacturer, "series": series,
                "character": english, "english_name": english,
                "scale": height.group(1) if height else None,
                "position": position, "memo": spec,
            },
            "extracted": {
                "product_number": number, "series_official": series,
                "specifications": spec, "sculptor": sculptor,
                "manufacturer_official": manufacturer,
                "price": int(price.replace("￥", "").replace("¥", "").replace(",", "")) if price else None,
                "price_currency": "JPY" if price else None,
                "height_mm": int(height.group(1)) if height else None,
                "scale_ratio": ratio.group(1) if ratio else None,
                "material": material.group(1) if material else None,
                "copyright": copyright_line,
                "jan": jan, "official_product_id": product_id,
                "preorder_start": preorder_start, "preorder_end": preorder_end,
            },
            "image_urls": images,
            "warnings": warnings,
        }


class ApexAdapter(Adapter):
    """apex-toys.com 공식 사이트. robots Allow:/ (단 /site-api/ 금지라 쓰지 않음).
    제품 페이지에 Product Name / Title / Specifications / Release Date /
    Official Price가 구조화돼 있다."""
    name = "apex"
    attribution = "출처: APEX-TOYS 공식 제품 페이지"

    def discover(self, client, cfg):
        urls = []
        for watch in cfg["watch_urls"]:
            page, _ = client.get(watch, cache_ttl_sec=1800)
            for href in re.findall(r'href="(/product/apex-toys/[^"?]+)', page):
                absolute = urllib.parse.urljoin(watch, href)
                if absolute not in urls:
                    urls.append(absolute)
        return urls

    def parse(self, url, page):
        lines = text_lines(page)
        name = after_label(lines, {"Product Name"})
        origin = after_label(lines, {"Title / Origin", "Title/Origin"})
        spec = after_label(lines, {"Specifications"})
        release = after_label(lines, {"Release Date"})
        price = after_label(lines, {"Official Price"})
        ratio = re.search(r"\b(1/\d+)\s*Scale", spec or "", re.I)
        height_cm = re.search(r"Approximately\s+([\d.]+)\s*cm", spec or "", re.I)
        height_mm = str(round(float(height_cm.group(1)) * 10)) if height_cm else None
        price_match = re.search(r"([A-Z]{3})\s*([\d,]+)", price or "")
        release_month = None
        if release and re.fullmatch(r"\d{4}[./-]\d{1,2}", release.strip()):
            y, m = re.split(r"[./-]", release.strip())
            release_month = f"{y}-{int(m):02d}"
        images = []
        for src in re.findall(r'https://res\.apex-toys\.com/cms/website/product/[^"\'\s]+?\.(?:jpg|png|webp)', page):
            if src not in images:
                images.append(src)
        warnings = [f"한국어 제품명/시리즈 변환 검수 필요: 공식 Title={origin}"]
        if price_match:
            warnings.append(f"가격 검수 필요: 공식가 {price_match.group(1)} {price_match.group(2)}. DB 기록가는 원화 기준이라 비워 둠")
        if release_month:
            warnings.append(f"발매월 {release_month} 예정(월 단위). 확정일 확인 전에는 release_date 비워 둠")
        return {
            "fields": {
                "manufacturer": "APEX", "series": origin,
                "character": name, "english_name": name,
                "scale": height_mm, "position": "Scale" if ratio else None,
                "memo": spec,
            },
            "extracted": {
                "series_official": origin, "specifications": spec,
                "scale_ratio": ratio.group(1) if ratio else None,
                "height_mm": int(height_mm) if height_mm else None,
                "price": int(price_match.group(2).replace(",", "")) if price_match else None,
                "price_currency": price_match.group(1) if price_match else None,
                "release_month": release_month,
            },
            "image_urls": images,
            "warnings": warnings,
        }


class AlterAdapter(Adapter):
    """alter-web.jp 공식 사이트(robots.txt 없음=404). 일본어 제원 표:
    作品名/発売月/価格/サイズ/製品仕様. 목록은 메인+제품 일람의 /products/<id>/."""
    name = "alter"
    attribution = "출처: ALTER 공식 제품 페이지"

    def discover(self, client, cfg):
        urls = []
        for watch in cfg["watch_urls"]:
            page, _ = client.get(watch, cache_ttl_sec=1800)
            for href in re.findall(r'href="(/products/\d+/)"', page):
                absolute = urllib.parse.urljoin("https://alter-web.jp", href)
                if absolute not in urls:
                    urls.append(absolute)
        # 제품 ID가 클수록 최근 등록 경향이라 내림차순으로 본다
        return sorted(urls, key=lambda u: int(re.search(r"/products/(\d+)/", u).group(1)), reverse=True)

    def parse(self, url, page):
        lines = text_lines(page)
        title_tag = lines[0] if lines else ""
        name_jp = title_tag.split("|")[0].strip() or None
        series_jp = after_label(lines, {"作品名"})
        # Title/Name 다음 두 줄이 영문 작품명, 영문 제품명인 경우가 많다
        english_series = english_name = None
        for i, l in enumerate(lines):
            if l == "Title/Name" and i + 2 < len(lines):
                english_series, english_name = lines[i + 1], lines[i + 2]
                break
        release = after_label(lines, {"発売月"})
        price = after_label(lines, {"価格"})
        size = after_label(lines, {"サイズ"})
        spec = after_label(lines, {"製品仕様：", "製品仕様"})
        sculptor = after_label(lines, {"原 型", "原型"})
        release_month = None
        m = re.search(r"(\d{4})年(\d{1,2})月", release or "")
        if m:
            release_month = f"{m.group(1)}-{int(m.group(2)):02d}"
        price_match = re.search(r"([\d,]+)円", price or "")
        ratio = re.search(r"\b(1/\d+)\s*スケール", size or "")
        # 全高：約520mm 같은 줄이 사이즈 다음에 온다
        height = None
        for l in lines:
            hm = re.search(r"全高[：:]\s*約\s*(\d+)\s*mm", l)
            if hm:
                height = hm.group(1)
                break
        material = spec
        copyright_line = next((l for l in lines if l.startswith("©")), None)
        images = []
        for src in re.findall(r'(?:src|href)="(/uploads/products/[^"]+\.(?:jpg|png|webp))"', page):
            absolute = urllib.parse.urljoin(url, src)
            if absolute not in images:
                images.append(absolute)
        warnings = [f"한국어 제품명/시리즈 변환 검수 필요: 作品名={series_jp}, 製品名={name_jp}"]
        if price_match:
            warnings.append(f"가격 검수 필요: 공식가 {price_match.group(1)} JPY(세금 포함 표기). DB 기록가는 원화 기준이라 비워 둠")
        if release_month:
            warnings.append(f"발매월 {release_month} 예정(월 단위). 확정일 확인 전에는 release_date 비워 둠")
        return {
            "fields": {
                "manufacturer": "Alter", "series": english_series or series_jp,
                "character": english_name or name_jp, "english_name": english_name,
                "scale": height, "position": "Scale" if ratio else None,
                "memo": " / ".join(x for x in [size, spec] if x) or None,
            },
            "extracted": {
                "name_jp": name_jp, "series_jp": series_jp,
                "series_official": english_series or series_jp,
                "specifications": spec, "size_text": size, "sculptor": sculptor,
                "scale_ratio": ratio.group(1) if ratio else None,
                "height_mm": int(height) if height else None,
                "price": int(price_match.group(1).replace(",", "")) if price_match else None,
                "price_currency": "JPY" if price_match else None,
                "release_month": release_month, "material": material,
                "copyright": copyright_line,
            },
            "image_urls": images,
            "warnings": warnings,
        }


class MedicosAdapter(Adapter):
    """medicos-e.net 공식 사이트 GALLERY(제품 상세). robots는 /wp-admin/만 차단.
    공식 숍(medicos-e-shop.net)은 robots.txt 포함 403이라 읽지 않는다(우회 없음).
    그래서 가격/JAN은 갤러리 페이지에 없어 검수 경고로 남긴다.
    제원 표: 商品名/仕様/サイズ/発売時期/材質・素材/原型製作."""
    name = "medicos"
    attribution = "출처: MEDICOS ENTERTAINMENT 공식 제품 페이지"

    def discover(self, client, cfg):
        urls = []
        for watch in cfg["watch_urls"]:
            page, _ = client.get(watch, cache_ttl_sec=1800)
            for href in re.findall(r'href="(https://www\.medicos-e\.net/gallery/[^"]+)"', page):
                href = html.unescape(href)
                if "/page/" in href or href.rstrip("/").endswith(("/gallery", "/feed")):
                    continue
                if href not in urls:
                    urls.append(href)
        return urls

    def parse(self, url, page):
        lines = text_lines(page)
        name = after_label(lines, {"商品名"})
        spec = after_label(lines, {"仕様"})
        size = after_label(lines, {"サイズ"})
        release = after_label(lines, {"発売時期"})
        material = after_label(lines, {"材質・素材", "材質"})
        sculptor = after_label(lines, {"原型製作"})
        if sculptor in {"仕様", "サイズ", "発売時期", "材質・素材", "備考"}:
            sculptor = None
        # 시리즈는 "온라인숍에서 구매" 링크 바로 앞 줄
        series = None
        for i, l in enumerate(lines):
            if l == "オンラインショップで購入する" and i > 0:
                series = lines[i - 1]
                break
        height = re.search(r"全高約\s*(\d+)\s*mm", size or "")
        ratio = re.search(r"\((1/\d+)\s*スケール\)", size or "") or \
            re.search(r"\b(1/\d+)\b", name or "")
        release_month = None
        m = re.search(r"(\d{4})年(\d{1,2})月", release or "")
        if m:
            release_month = f"{m.group(1)}-{int(m.group(2)):02d}"
        # 사진: wp-content/uploads 변형(-200x300 등) 중 같은 원본의 최대 폭만
        best = {}
        order = []
        for src in re.findall(r'(?:src|href)="(https://www\.medicos-e\.net/wp-content/uploads/[^"]+\.(?:jpg|png|webp))"', page):
            variant = re.search(r"-(\d+)x(\d+)(\.\w+)$", src)
            base = src[:variant.start()] + variant.group(3) if variant else src
            width = int(variant.group(1)) if variant else 10 ** 6
            if base not in best:
                order.append(base)
                best[base] = (width, src)
            elif width > best[base][0]:
                best[base] = (width, src)
        images = [best[b][1] for b in order]
        copyright_line = next((l for l in lines
                               if l.startswith("©") and "MEDICOS" not in l), None)
        position = None
        if name and ("ねんどろいど" in name or "Nendoroid" in name):
            position = "Nendoroid"
        elif ratio:
            position = "Scale"
        warnings = [f"한국어 제품명/시리즈 변환 검수 필요: 商品名={name}, 시리즈={series}"]
        warnings.append("가격/JAN 검수 필요: 공식 숍이 robots 403이라 읽지 않음. 갤러리 페이지에 가격 없음")
        if release_month:
            warnings.append(f"발매월 {release_month} 예정(월 단위). 확정일 확인 전에는 release_date 비워 둠")
        return {
            "fields": {
                "manufacturer": "Medicos", "series": series,
                "character": name, "english_name": None,
                "scale": height.group(1) if height else None,
                "position": position,
                "memo": " / ".join(x for x in [spec, size] if x) or None,
            },
            "extracted": {
                "name_jp": name, "series_official": series,
                "specifications": spec, "size_text": size,
                "sculptor": sculptor,
                "scale_ratio": ratio.group(1) if ratio else None,
                "height_mm": int(height.group(1)) if height else None,
                "price": None, "price_currency": None,
                "release_month": release_month, "material": material,
                "copyright": copyright_line,
            },
            "image_urls": images,
            "warnings": warnings,
        }


class FuryuAdapter(Adapter):
    """후류 공식몰 furyu-hm.com(Shopify, robots Allow) + 프라이즈 공식
    furyuprize.com/schedule(정적 목록). 공식몰 신착/발매예정 컬렉션에는
    Blu-ray 등 비피규어가 섞여 제목 키워드로 거르고, 프라이즈는
    フィギュア 포함 항목만 본다(ぬいぐるみ 등 제외).
    공식몰 제원 표: 【作品名】【商品名】【SKU】【商品サイズ】【仕様】【原型】
    【彩色】【お届け時期】【ブランド】【商品タイプ】. 사진은 ImageObject
    JSON-LD의 contentUrl(자기 제품 갤러리)만 쓴다.
    프라이즈 상세: 작품명/제품명/등장 주/種類/サイズ, 사진 pi-*-<id>.webp.
    세 소스를 라운드로빈으로 섞어 한 소스가 다른 소스를 굶기지 않게 한다."""
    name = "furyu"
    attribution = "출처: FURYU 공식 제품 페이지"

    def discover(self, client, cfg):
        per_source = []
        for watch in cfg["watch_urls"]:
            page, _ = client.get(watch, cache_ttl_sec=1800)
            urls = []
            if "furyuprize.com" in watch:
                for href, inner in re.findall(
                        r'href="(https://furyuprize\.com/item/\d+)"[^>]*>(.*?)</a>',
                        page, re.S):
                    text = " ".join(html.unescape(
                        re.sub(r"<[^>]+>", " ", inner)).split())
                    if "フィギュア" in text and href not in urls:
                        urls.append(href)
            else:
                titled = {}
                for href, inner in re.findall(
                        r'href="(/products/[^"?#]+)"[^>]*>(.*?)</a>', page, re.S):
                    text = " ".join(html.unescape(
                        re.sub(r"<[^>]+>", " ", inner)).split())
                    if len(text) > 3:
                        titled.setdefault(href, text)
                for href, title in titled.items():
                    if any(k in title for k in cfg.get("exclude_title_keywords", [])):
                        continue
                    absolute = urllib.parse.urljoin(watch, href)
                    if absolute not in urls:
                        urls.append(absolute)
            per_source.append(urls)
        merged = []
        for i in range(max((len(s) for s in per_source), default=0)):
            for source in per_source:
                if i < len(source) and source[i] not in merged:
                    merged.append(source[i])
        return merged

    def parse(self, url, page):
        if "furyuprize.com" in url:
            return self._parse_prize(url, page)
        return self._parse_shop(url, page)

    def _parse_shop(self, url, page):
        og = _og(page)
        lines = text_lines(page)
        name = after_label(lines, {"【商品名】"})
        series = after_label(lines, {"【作品名】"})
        if not name and og.get("og:title"):
            name = og["og:title"].split("｜")[0].strip()
            if not series and "｜" in og["og:title"]:
                series = og["og:title"].split("｜", 1)[1].strip()
        size = after_label(lines, {"【商品サイズ】"})
        spec = after_label(lines, {"【仕様】"})
        sculptor = after_label(lines, {"【原型】"})
        painter = after_label(lines, {"【彩色】"})
        brand = after_label(lines, {"【ブランド】"})
        product_type = after_label(lines, {"【商品タイプ】"})
        sku = after_label(lines, {"【SKU】"})
        delivery = after_label(lines, {"【お届け時期】"})
        release_month = None
        m = re.search(r"(\d{4})年(\d{1,2})月", delivery or "")
        if m:
            release_month = f"{m.group(1)}-{int(m.group(2)):02d}"
        height = None
        hm = re.search(r"全高[：:]?\s*約?\s*([\d.]+)\s*(mm|cm)", size or "")
        if hm:
            height = round(float(hm.group(1)) * (10 if hm.group(2) == "cm" else 1))
        ratio = re.search(r"\b(1/\d+)\s*スケール", name or "")
        price = None
        pm = re.search(r'property="og:price:amount"[^>]+content="([\d,]+)"', page)
        if pm and int(pm.group(1).replace(",", "")) > 0:
            price = int(pm.group(1).replace(",", ""))
        images = []
        for src in re.findall(r'"contentUrl"\s*:\s*"(https://furyu-hm\.com/cdn/shop/files/[^"]+\.(?:jpg|png|webp)[^"]*)"', page):
            src = html.unescape(src)
            if src not in images:
                images.append(src)
        if not images and og.get("og:image:secure_url"):
            images.append(og["og:image:secure_url"])
        copyright_line = next((l for l in lines
                               if l.startswith("©") and len(l) > 1), None)
        position = "Noodle Stopper" if (
            "ぬーどるストッパー" in (name or "") or
            "ぬーどるストッパー" in (product_type or "")) else "Scale"
        warnings = [f"한국어 제품명/시리즈 변환 검수 필요: 作品名={series}, 商品名={name}"]
        if not size and not spec:
            warnings.append("제원 미공개(발매예정 티저 페이지): 크기/가격/발매월이 아직 없음. 예약 개시 후 공식 페이지에서 보완할 것")
        if price:
            warnings.append(f"가격 검수 필요: 공식몰가 {price:,} JPY(세금 포함). DB 기록가는 원화 기준이라 비워 둠")
        if release_month:
            warnings.append(f"발송 예정 {release_month}(월 단위). 확정일 확인 전에는 release_date 비워 둠")
        return {
            "fields": {
                "manufacturer": "FuRyu", "series": series,
                "character": name, "english_name": None,
                "scale": str(height) if height else None,
                "position": position,
                "memo": " / ".join(x for x in [brand, product_type, size, spec] if x) or None,
            },
            "extracted": {
                "name_jp": name, "series_official": series,
                "brand": brand, "product_type": product_type, "sku": sku,
                "specifications": spec, "size_text": size,
                "sculptor": sculptor, "painter": painter,
                "scale_ratio": ratio.group(1) if ratio else None,
                "height_mm": height,
                "price": price, "price_currency": "JPY" if price else None,
                "release_month": release_month, "material": spec,
                "copyright": copyright_line,
            },
            "image_urls": images,
            "warnings": warnings,
            "attribution": "출처: FURYU HOBBY MALL 공식 제품 페이지",
        }

    def _parse_prize(self, url, page):
        lines = text_lines(page)
        series = name = release_text = None
        for i, l in enumerate(lines):
            if re.fullmatch(r"\d{4}年\d{1,2}月\d週", l) and i >= 2:
                series, name, release_text = lines[i - 2], lines[i - 1], l
                break
        kinds = after_label(lines, {"種類"})
        size = after_label(lines, {"サイズ"})
        height = None
        hm = re.search(r"約?\s*([\d.]+)\s*(mm|cm)", size or "")
        if hm:
            height = round(float(hm.group(1)) * (10 if hm.group(2) == "cm" else 1))
        release_month = None
        m = re.search(r"(\d{4})年(\d{1,2})月", release_text or "")
        if m:
            release_month = f"{m.group(1)}-{int(m.group(2)):02d}"
        item_id = re.search(r"/item/(\d+)", url)
        images = []
        if item_id:
            found = re.findall(
                rf'https://furyuprize\.com/files/images/prz/pi-(main|sub\d+)-{item_id.group(1)}\.webp',
                page)
            ordered = sorted(set(found),
                             key=lambda k: (0, 0) if k == "main" else (1, int(k[3:])))
            images = [f"https://furyuprize.com/files/images/prz/pi-{k}-{item_id.group(1)}.webp"
                      for k in ordered]
        position = "Noodle Stopper" if "ぬーどるストッパー" in (name or "") else "Scale"
        warnings = [f"한국어 제품명/시리즈 변환 검수 필요: 작품={series}, 제품명={name}"]
        warnings.append("가격 검수 필요: 프라이즈(크레인 게임 경품)라 공식 가격 없음. 국내 시세 확인 전에는 비워 둠")
        if release_month:
            warnings.append(f"등장 {release_text}(주 단위). 확정일 확인 전에는 release_date 비워 둠")
        return {
            "fields": {
                "manufacturer": "FuRyu", "series": series,
                "character": name, "english_name": None,
                "scale": str(height) if height else None,
                "position": position,
                "memo": " / ".join(x for x in ["프라이즈", kinds, size] if x) or None,
            },
            "extracted": {
                "name_jp": name, "series_official": series,
                "product_type": "프라이즈", "kinds": kinds,
                "size_text": size, "height_mm": height,
                "price": None, "price_currency": None,
                "release_month": release_month, "release_text": release_text,
                "material": None, "copyright": "© FURYU CORPORATION",
            },
            "image_urls": images,
            "warnings": warnings,
            "attribution": "출처: フリュープライズ 공식 제품 페이지",
        }


ADAPTERS = {
    "goodsmile": GoodSmileAdapter(),
    "apex": ApexAdapter(),
    "alter": AlterAdapter(),
    "medicos": MedicosAdapter(),
    "furyu": FuryuAdapter(),
}
