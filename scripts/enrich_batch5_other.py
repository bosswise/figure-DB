#!/usr/bin/env python3
"""도감화 5차 배치(타 제조사 잔여 파트) 로컬 스테이징.

대상: batch1~4 스테이징에 없고 제조사가 GOODSMILE이 아닌 잔여 전수
(2026-12-15 기준 302건). GOODSMILE 299건은 다른 담당이라 건드리지 않는다.
소스는 제조사 공식 페이지/공식 스토어만 쓴다(리테일러 대체 없음).
굿스마일 스토어는 계열사(Orange Rouge/Max Factory/FREEing 등)와 스토어에서
유통되는 타 제조사 제품의 공식 제품 페이지로 쓰되, 페이지 Manufacturer
표기가 DB 제조사와 맞는 경우만 스테이징한다.
FuRyu/TAITO 등 일본어 제목 제조사는 data/jp_name_dictionary.json의
일-영 대응(캐릭터/시리즈/라인/버전)으로 공식 제목을 매칭한다.
오매칭 방지: 캐릭터+시리즈+라인/버전이 모두 맞는 경우만 스테이징하고,
후보 복수/버전 구분 불가/제조사 불일치는 검수 후보로 분리한다.
robots/차단 존중: collectors.base.HttpClient(호스트당 3초, robots
Crawl-delay 우선, 403 우회 없음). Kotobukiya는 403 차단 유지라 시도 안 함.
산출물(전용 파일만): data/enrichment_batch5_other.jsonl,
data/enrichment_batch5_other_matching.json,
data/enrichment_batch5_other_summary.json, data/jp_name_dictionary.json.
시트/저장소/공유 corrections·review_list/preview 수정 없음. 사진 URL+출처만.

사용법: python3 scripts/enrich_batch5_other.py --phase PHASE
  PHASE = dict|gs|furyu|taito|hobby|coco|apex|alter|medicos|shops|finalize|all
"""
import argparse, collections, html, json, re, sys, threading, time, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from collectors.base import BlockedError, HttpClient, now_iso, text_lines, MANUFACTURER_MAP  # noqa: E402
from collectors.manufacturers import (  # noqa: E402
    GoodSmileAdapter, ApexAdapter, AlterAdapter, MedicosAdapter, FuryuAdapter)
import enrich_batch1 as b1  # noqa: E402
import enrich_batch3 as b3  # noqa: E402
import enrich_batch4 as b4  # noqa: E402

BATCH = "enrich_batch5_other_2026-12-15"
STAGING_PATH = ROOT / "data" / "enrichment_batch5_other.jsonl"
MATCH_PATH = ROOT / "data" / "enrichment_batch5_other_matching.json"
SUMMARY_PATH = ROOT / "data" / "enrichment_batch5_other_summary.json"
DICT_PATH = ROOT / "data" / "jp_name_dictionary.json"
PARTS_PATH = ROOT / "data" / "enrichment_batch5_other_parts.json"

JP_DICTIONARY = {
    "note": "FuRyu/TAITO 등 일본어 공식 제목 매칭용 일-영 대응 사전. 캐릭터/시리즈/라인/버전명을 영문 DB명과 대조한다. 2026-12-15 5차 배치(타 제조사)에서 작성.",
    "series": {
        "NIKKE": ["勝利の女神：NIKKE", "NIKKE"],
        "Hatsune Miku": ["初音ミク"],
        "Genshin Impact": ["原神"],
        "League of Legends": ["リーグ・オブ・レジェンド", "League of Legends"],
        "Fate/Grand Order": ["Fate/Grand Order"],
        "Touken Ranbu": ["刀剣乱舞"],
        "Haikyu!!": ["ハイキュー!!"],
        "Bungo Stray Dogs": ["文豪ストレイドッグス"],
        "Psycho-Pass": ["PSYCHO-PASS"],
        "Yuri!!! on ICE": ["ユーリ!!! on ICE"],
        "Osomatsu-san": ["おそ松さん"],
        "Laid-Back Camp": ["ゆるキャン△"],
        "JoJo's Bizarre Adventure": ["ジョジョの奇妙な冒険"],
        "The Idolmaster Cinderella Girls": ["アイドルマスター シンデレラガールズ"],
        "The Quintessential Quintuplets": ["五等分の花嫁"],
    },
    "characters": {
        "Alice": ["アリス"], "Anis": ["アニス"], "Bay": ["ベイ"],
        "Blanc": ["ブラン"], "Cinderella": ["シンデレラ"], "Clay": ["クレイ"],
        "Crown": ["クラウン"], "Dorothy": ["ドロシー"], "Elegg": ["エレグ"],
        "Emma": ["エマ"], "D": ["D：", "D:"], "Folkwang": ["フォルクヴァン"], "Grave": ["グレイブ"],
        "Guillotine": ["ギロチン"], "Guilty": ["ギルティ"], "Helm": ["ヘルム"],
        "Isabel": ["イサベル"], "Little Mermaid": ["リトルマーメイド"],
        "Marciana": ["マルチャーナ"], "Mary": ["メアリー"], "Mast": ["マスト"],
        "Mihara": ["ミハラ"], "Modernia": ["モダニア"], "Nero": ["ネロ"],
        "Noir": ["ノワール"], "Noise": ["ノイズ"], "Privaty": ["プリバティ"],
        "Quency": ["クエンシー"], "Rapi": ["ラピ"], "Rapunzel": ["ラプンツェル"],
        "Red Hood": ["レッドフード"], "Rosanna": ["ロザンナ"], "Rupee": ["ルピー"],
        "Sakura": ["サクラ"], "Scarlet": ["紅蓮"], "Shifty": ["シフティー"],
        "Soda": ["ソーダ"], "Trina": ["トリナ"], "Uni": ["ユニ"],
        "Viper": ["バイパー"], "Hanabi": ["ハナビ"],
        "Hatsune Miku": ["初音ミク"], "Sakura Miku": ["桜ミク"],
        "Snow Miku": ["雪ミク"], "Racing Miku": ["レーシングミク"],
        "Nakano Miku": ["中野三玖"], "Nakano Ichika": ["中野一花"],
        "Ayaka": ["神里綾華"], "Kamisato Ayaka": ["神里綾華"],
        "Barbara": ["バーバラ"], "Citlali": ["シトラリ"], "Eula": ["エウルア"],
        "Fischl": ["フィッシュル"], "Furina": ["フリーナ"], "Ganyu": ["甘雨"],
        "Gorou": ["ゴロー"], "Hu Tao": ["胡桃"], "Kazuha": ["楓原万葉"],
        "Kaedehara Kazuha": ["楓原万葉"], "Keqing": ["刻晴"], "Klee": ["クレー"],
        "Kokomi": ["珊瑚宮心海"], "Sangonomiya Kokomi": ["珊瑚宮心海"],
        "Lumine": ["蛍"], "Aether": ["空"], "Mavuika": ["マーヴィカ"],
        "Mona": ["モナ"], "Nahida": ["ナヒーダ"], "Ningguang": ["凝光"],
        "Paimon": ["パイモン"], "Qiqi": ["七七"], "Raiden Shogun": ["雷電将軍"],
        "Shenhe": ["申鶴"], "Tartaglia": ["タルタリヤ"], "Venti": ["ウェンティ"],
        "Wanderer": ["放浪者"], "Wriothesley": ["リオセスリ"],
        "Xiangling": ["香菱"], "Xiao": ["魈"], "Yae Miko": ["八重神子"],
        "Zhongli": ["鍾離"], "Guoba": ["グゥオパー"], "Yuegui": ["月桂"],
        "Hilichurl": ["ヒルチャール"],
        "Ahri": ["アーリ"], "Akali": ["アカリ"], "Ashe": ["アッシュ"],
        "Evelynn": ["イブリン"], "Irelia": ["イレリア"], "Janna": ["ジャンナ"],
        "Jinx": ["ジンクス"], "Kai'Sa": ["カイ＝サ"], "Lux": ["ラックス"],
        "Rakan": ["ラカン"], "Sona": ["ソナ"], "Vi": ["ヴァイ"],
        "Xayah": ["ザヤ"],
    },
    "lines": {
        "TENITOL": ["TENITOL"], "BiCute": ["BiCute"],
        "Noodle Stopper": ["ぬーどるストッパー"],
        "Wonderland": ["Wonderland"], "Fashion": ["Fashion"],
        "AMP+": ["AMP＋", "AMP+"], "Desktop Cute": ["Desktop Cute"],
        "Yumemirize": ["Yumemirize"], "Luminasta": ["Luminasta"],
        "Nendoroid": ["ねんどろいど", "Nendoroid"], "figma": ["figma"],
        "POP UP PARADE": ["POP UP PARADE"], "PLAMATEA": ["PLAMATEA"],
        "Frame Music Girl": ["フレームミュージック・ガール"],
        "Bishoujo": ["BISHOUJO"], "Look Up": ["るかっぷ"],
        "Lucrea": ["Lucrea"], "Gift+": ["Gift+"],
        "ARCTECH": ["ARCTECH"], "PICODO": ["PICODO"],
        "Shibuya Scramble": ["渋谷スクランブル"], "Kuji": ["くじ"],
    },
    "versions": {
        "Killer Wife": ["キラーワイフ"], "Pain Eater": ["ペインイーター"],
        "Wonderland Bunny": ["ワンダーランドバニー"],
        "Medical Rabbit": ["メディカルラビット"],
        "Bay Goddess": ["ベイゴッデス"],
        "Black Shadow": ["ブラックシャドウ"],
        "Nonsense Red": ["ナンセンスレッド"],
        "Glass Princess": ["グラスプリンセス"],
        "Racer's High": ["レーサーズハイ"],
        "Unkind Maid": ["アンコインドメイド"],
        "Honeymoon": ["ハネムーン"], "Midnight Stealth": ["黒夜密行"],
        "Chic Ocean": ["シックオーシャン"],
        "Magical Mirai": ["マジカルミライ"],
        "MIKU WITH YOU": ["MIKU WITH YOU"],
        "10th Anniversary": ["10th Anniversary", "10周年"],
        "16th Anniversary": ["16th Anniversary", "16周年"],
        "17th Anniversary": ["17th Anniversary", "17周年"],
        "Red Riding Hood": ["赤ずきん"],
        "Outing Dress": ["Outing Dress", "おでかけ"],
        "Wink": ["ウインク"], "Cool Style": ["クールスタイル"],
        "Yumekawa Princess": ["ゆめかわプリンセス", "夢かわプリンセス"],
        "Vintage Doll": ["ヴィンテージドール"],
        "GALAXY LIVE": ["GALAXY LIVE"], "Tropical": ["トロピカル", "Tropical"], "2D Dream Fever": ["二次元ドリームフィーバー"], "Light": ["Light"], "Dark": ["Dark"],
        "Mid Autumn": ["中秋"], "Blazer": ["ブレザー"],
        "Bust": ["バスト"], "Fig a la mode": ["Fig à la mode"],
        "China Dress": ["チャイナドレス"], "China": ["チャイナ"],
        "Chronicle": ["クロニクル"],
        "White Rabbit": ["白うさぎ", "ホワイトラビット"],
        "Pearl Color": ["パールカラー"],
        "Cat Ear Headphone": ["猫耳ヘッドフォン"],
        "Winter Festival": ["冬まつり", "Winter Festival"], "Summer Festival": ["夏まつり"],
        "Spring Festival": ["春まつり", "春節"], "Fireworks": ["花火"],
        "Sakura Dress": ["桜ドレス"], "Rody": ["ロディ"],
        "Fancy": ["ファンシー"], "Thumbelina": ["親指姫"],
        "Winter Live": ["ウィンターライブ"], "Winter Image": ["冬"],
        "Puss in Boots": ["長靴をはいた猫", "長靴を履いた猫"],
        "Birthday": ["バースデー", "Birthday"], "Party": ["パーティー"],
        "Sleeping Beauty": ["眠れる森の美女"], "Preppy": ["プレッピー"],
        "Fairy Tale": ["フェアリーテール"], "Rapunzel": ["ラプンツェル"],
        "Cherry Cushion": ["チェリークッション"],
        "Country": ["カントリー"], "Snow White": ["白雪姫"],
        "Punk": ["パンク"], "Cat Ear T-shirt": ["猫耳Tシャツ"],
        "Lolita": ["ロリータ"], "39 Day": ["39の日"],
        "39 Thank You": ["39"], "Princess": ["プリンセス"],
        "Subculture": ["サブカルチャー"], "Maid": ["メイド"],
        "Miku Day": ["ミクの日"], "Jiangshi": ["キョンシー"],
        "Sky Town": ["スカイタウン"], "Japan Tour": ["ジャパンツアー"],
        "Thunderbolt": ["サンダーボルト"], "EXPO": ["EXPO"],
        "Digital Stars": ["Digital Stars"],
        "Marshmallow Hot Cocoa": ["マシュマロホットココア"],
        "Autumn Outing": ["秋"], "Crystal Dress": ["クリスタルドレス", "Crystal Dress"], "Newly Written": ["描き下ろし"], "Cinderella": ["シンデレラ"], "Cafe": ["カフェ"],
        "Championship": ["チャンピオンシップ", "Championship"],
        "Floral Dress": ["フローラルドレス"], "RAGE": ["RAGE"],
        "Polaris": ["Polaris"], "Pretty Rabbit": ["プリティーラビット"],
        "Maneki": ["招き"], "Fantasia": ["ファンタジア"],
        "Freezing Point": ["フリージングポイント"],
        "Sing the Future": ["Sing the Future"],
        "Miracle Sound": ["ミラクルサウンド"], "Shaohua": ["韶華"],
        "Virtual Popstar": ["バーチャルポップスター"],
        "Happy 16th Birthday": ["Happy 16th Birthday"],
        "TeamUKYO": ["TeamUKYO"],
        "Challenging to the TOP": ["Challenging to the TOP"],
        "Natsuki Amashiro": ["天城なつき"], "LAM Rocker": ["LAM"],
        "Rosuuri": ["Rosuuri", "ろすうり"],
        "Spirit Blossom": ["スピリットブロッサム"],
        "Crystal Rose": ["水晶の薔薇"],
        "Immortal Journey": ["Immortal Journey"],
        "Arcane": ["アーケイン"], "K/DA": ["K/DA"], "ALL OUT": ["ALL OUT"],
        "Astral Reflection": ["Astral Reflection"],
        "Dance of the Shimmering Wave": ["Dance of the Shimmering Wave"],
        "Opulent Splendor": ["煌めく夜の宴"],
        "Wondrous Travel": ["Wondrous Travels"],
        "Emergency Food": ["非常食"],
    },
}


MFR_ALIAS = dict(MANUFACTURER_MAP)
MFR_ALIAS.update({
    "Hobby Sakura": "Hobby-sakura", "ホビーサクラ": "Hobby-sakura",
    "FLARE": "Flare", "フレア": "Flare",
    "デザインココ": "Design COCO",
    "TAITO": "TAITO", "タイトー": "TAITO",
    "SEGA": "SEGA", "セガ": "SEGA",
    "Myethos": "Myethos", "ミートス": "Myethos",
    "MegaHouse": "MEGA HOUSE", "メガハウス": "MEGA HOUSE",
    "AquaMarine": "Aqua Marine", "アクアマリン": "Aqua Marine",
    "ユニオンクリエイティブ": "Union Creative",
    "ルミナスボックス": "Luminous Box",
    "TriEagles Studio": "Trieagles studio",
    "GNF TOYZ": "GNFTOYZ",
    "HobbyMax": "하비맥스", "HOBBYMAX": "하비맥스",
    "Infinity Studio": "인피니티스튜디오",
    "コトブキヤ": "Kotobukiya",
    "GSAS": "GOODSMILE아츠상하이",
    "ホビーストック": "Hobby Stock",
    "TOYTEC": "toy tec(Toytec)(Toytec)",
    "Medicos Entertainment": "Medicos",
    "APEX-TOYS": "APEX", "Lime Pie": "APEX", "ARCTECH": "APEX",
    "miHoYo": "Mihoyo",
    "KADOKAWA Corporation": "KADOKAWA",
    "PLAY FUTURE": "Play Future",
    "S-FIRE": "SEGA",
})
MFR_EQUIV = [
    {"APEX", "AEPX", "APEX (APEX)"},
    {"Myethos", "미토스"},
    {"Wonderful Works", "Wonderful works"},
    {"GOODSMILE아츠상하이", "GOODSMILE"},
]


def mfr_match(db_mfr, official_raw):
    if not official_raw:
        return None
    lowered = {k.casefold(): v for k, v in MFR_ALIAS.items()}
    norm = lowered.get(str(official_raw).strip().casefold(),
                       str(official_raw).strip())
    if norm == db_mfr:
        return True
    for group in MFR_EQUIV:
        if db_mfr in group and norm in group:
            return True
    return False


def load_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def remaining_items():
    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    staged = set()
    for b in (1, 2, 3, 4):
        staged |= {r["uid"] for r in load_jsonl(ROOT / "data" / f"enrichment_batch{b}.jsonl")}
    rem = [i for i in items if i["uid"] not in staged
           and i.get("manufacturer") != "GOODSMILE"]
    return items, staged, rem


def staged_uids():
    return {r["uid"] for r in load_jsonl(STAGING_PATH)}


_STAGE_LOCK = threading.Lock()


def stage_record(item, parsed, source_url, attribution, match_info, flags_extra,
                 line=None, number=None):
    if item["uid"] in staged_uids():
        return None
    parsed = dict(parsed)
    parsed.pop("_attribution", None)
    for k, v in (("release_month", None), ("original_release_month", None),
                 ("rerelease_months", []), ("price", None),
                 ("manufacturer_official", None), ("height_mm", None)):
        parsed.setdefault(k, v)
    diff, flags = b1.make_diff(item, parsed)
    flags += list(flags_extra or [])
    if len(parsed.get("image_urls") or []) < 3:
        flags.append("photos_lt_3")
    if not (parsed.get("original_release_month") or parsed.get("release_month")):
        flags.append("no_official_release_month")
    attr = attribution
    if parsed.get("copyright") and parsed["copyright"] not in attr:
        attr = f"{attr} / {parsed['copyright']}"
    record = {
        "status": "pending_review", "batch": BATCH,
        "uid": item["uid"],
        "line": line or (item.get("position") or "").lower(),
        "number": number if number is not None else parsed.get("number"),
        "match": match_info, "source_url": source_url, "fetched_at": now_iso(),
        "db_snapshot": {k: item.get(k) for k in
                        ("manufacturer", "series", "character", "english_name",
                         "scale", "original_price", "release_date", "category",
                         "position")},
        "extracted": {k: v for k, v in parsed.items() if k != "image_urls"},
        "images": [{"source_url": u, "source_type": "official_page",
                    "rights_status": "unknown", "page_url": source_url,
                    "attribution": attr}
                   for u in (parsed.get("image_urls") or [])[:6]],
        "diff": diff, "flags": sorted(set(flags)),
    }
    with _STAGE_LOCK:
        with open(STAGING_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def load_parts():
    if PARTS_PATH.exists():
        return json.loads(PARTS_PATH.read_text(encoding="utf-8"))
    return {"decisions": {}, "sources": {}}


def save_part(source, decisions, source_info):
    parts = load_parts()
    for d in decisions:
        parts["decisions"][str(d["uid"])] = d
    parts["sources"][source] = source_info
    PARTS_PATH.write_text(json.dumps(parts, ensure_ascii=False, indent=1),
                          encoding="utf-8")


def norm_jp(s):
    s = html.unescape(s or "")
    s = s.replace("　", " ").replace("：", ":").replace("＋", "+")
    return re.sub(r"\s+", " ", s).strip().lower()


BRAND_WORDS = ("hobby sakura", "hobby-sakura", "design coco", "furyu",
               "max factory", "orange rouge", "freeing", "myethos",
               "lime pie", "apex", "aepx", "tenitol", "bicute", "wing",
               "goddess of victory", "nikke", "genshin impact",
               "league of legends")


def _name_in(name, text):
    pat = r"(?<![a-z])" + re.escape(name.lower()).replace(r"\ ", r"[\s\-]+") \
        + r"(?![a-z])"
    return re.search(pat, text) is not None


def jp_terms_for(item):
    en = item.get("english_name") or ""
    terms = []
    used = en.lower()
    for bw in BRAND_WORDS:
        used = used.replace(bw, " ")
    for name, jps in sorted(JP_DICTIONARY["characters"].items(),
                            key=lambda kv: -len(kv[0])):
        if _name_in(name, used):
            terms.append((name, jps))
            used = re.sub(r"(?<![a-z])" + re.escape(name.lower())
                          + r"(?![a-z])", " ", used)
            if name in ("Hatsune Miku", "Sakura Miku", "Snow Miku",
                        "Racing Miku"):
                break
    for name, jps in sorted(JP_DICTIONARY["versions"].items(),
                            key=lambda kv: -len(kv[0])):
        if _name_in(name, used):
            terms.append((name, jps))
    for name, jps in JP_DICTIONARY["lines"].items():
        if name.lower() in en.lower() or name == item.get("position"):
            terms.append((name, jps))
    years = re.findall(r"\b(20\d{2})\b", en)
    return terms, years


def jp_title_missing(title, terms, years):
    t = norm_jp(title)
    missing = []
    for name, jps in terms:
        if not any(norm_jp(j) in t for j in jps):
            missing.append(name)
    for y in years:
        if y not in t:
            missing.append(y)
    return missing


def og_meta(page):
    out = {}
    for k, v in re.findall(r'<meta[^>]+property="(og:[^"]+)"[^>]+content="([^"]*)"', page):
        out[k] = html.unescape(v)
    for v, k in re.findall(r'<meta[^>]+content="([^"]*)"[^>]+property="(og:[^"]+)"', page):
        out.setdefault(k, html.unescape(v))
    return out


def generic_parse(url, page, manufacturer_official=None, series_official=None):
    og = og_meta(page)
    lines = text_lines(page)
    title = (og.get("og:title") or "").split("｜")[0].split("|")[0].strip() or None
    if not title and lines:
        title = lines[0]
    text = "\n".join(lines)
    price = None
    pm = re.search(r'property="og:price:amount"[^>]+content="([\d,]+)"', page)
    if pm:
        price = int(pm.group(1).replace(",", "")) or None
    if not price:
        pm = re.search(r"(?:価格|定価|販売価格)[^\d]{0,12}([\d,]{4,})\s*円", text)
        if pm:
            price = int(pm.group(1).replace(",", ""))
    release_month = None
    for pat in (r"(?:発売|発送|お届け|登場)[^\d]{0,16}(\d{4})年(\d{1,2})月",
                r"(\d{4})年(\d{1,2})月(?:発売|発送|登場|予定)"):
        m = re.search(pat, text)
        if m:
            release_month = f"{m.group(1)}-{int(m.group(2)):02d}"
            break
    height = None
    hm = re.search(r"全高[：:]?\s*約?\s*([\d.]+)\s*(mm|cm)", text)
    if hm:
        height = round(float(hm.group(1)) * (10 if hm.group(2) == "cm" else 1))
    ratio = re.search(r"\b(1/\d+)\s*(?:スケール|scale)", text, re.I)
    jan = None
    jm = re.search(r"JAN[^\d]{0,8}(\d{13})", text)
    if jm:
        jan = jm.group(1)
    sculptor = None
    for i, l in enumerate(lines):
        if l in ("原型", "原型製作", "【原型】") and i + 1 < len(lines):
            sculptor = lines[i + 1]
            break
    material = None
    for i, l in enumerate(lines):
        if l in ("素材", "材質", "【仕様】", "仕様") and i + 1 < len(lines) \
                and re.search(r"PVC|ABS|塗装済", lines[i + 1]):
            material = lines[i + 1]
            break
    copyright_line = next((l for l in lines
                           if l.startswith("©") and len(l) > 2), None)
    images = []
    for src in re.findall(r'(?:src|data-src|data-zoom-src|href)="([^"]+\.(?:jpg|jpeg|png|webp)(?:\?[^"]*)?)"', page, re.I):
        absolute = urllib.parse.urljoin(url, html.unescape(src))
        low = absolute.lower()
        if any(k in low for k in ("logo", "icon", "favicon", "banner",
                                  "sprite", "noimage", "placeholder",
                                  "common/", "/img/common")):
            continue
        if absolute not in images:
            images.append(absolute)
    if og.get("og:image"):
        ogi = urllib.parse.urljoin(url, og["og:image"])
        if ogi in images:
            images.remove(ogi)
        images.insert(0, ogi)
    return {
        "title": title, "number": None,
        "series_official": series_official,
        "manufacturer_official": manufacturer_official,
        "category_official": None,
        "price": price, "price_currency": "JPY" if price else None,
        "price_raw": f"¥{price:,}" if price else None,
        "release_month": release_month, "original_release_month": None,
        "rerelease_months": [], "release_raw": None, "release_info": None,
        "released_by": manufacturer_official, "distributed_by": None,
        "specifications": None, "sculptor": sculptor, "cooperation": None,
        "height_mm": height,
        "scale_ratio": ratio.group(1) if ratio else None,
        "material": material, "copyright": copyright_line, "jan": jan,
        "image_urls": images,
    }


# ---------------------------------------------------------------- GS 재매칭
GS_STOP = {"nikke", "genshin", "impact", "league", "legends", "hatsune",
           "miku", "apex", "toys", "max", "factory", "orange", "rouge",
           "freeing", "furyu", "taito", "hobby", "sakura", "flare",
           "design", "coco", "sega", "alter", "medicos", "kotobukiya",
           "myethos", "mihoyo", "hoyoverse", "spiritale", "dmm",
           "wonderful", "works", "fine", "clover", "goddess", "victory",
           "tenitol", "bicute", "yumemirize", "stargazer", "trieagles",
           "amakuni", "anigift", "ensoutoys", "gnf", "luminous", "box",
           "reverse", "studio", "union", "creative", "snail", "shell",
           "toy", "hatsu", "weklin", "heartsum", "hanabee", "trina",
           "picodo", "genesis", "arctech", "lime", "pie", "gift",
           "wondrous", "travel", "travels", "frame", "music", "girl",
           "kuji", "amp", "desktop", "cute", "fashion", "wonderland",
           "series", "online", "sama", "love", "war", "girls", "frontline",
           "identity", "last", "tour", "dropout", "urusei", "yatsura",
           "shin", "megami", "tensei", "ojamajo", "doremi", "laid", "back",
           "camp", "bungo", "stray", "dogs", "psycho", "pass", "sinners",
           "system", "yuri", "ice", "osomatsu", "san", "haikyu", "fate",
           "grand", "order", "touken", "ranbu", "jojo", "bizarre",
           "adventure", "stardust", "crusaders", "kaguya",
           "quintessential", "idolmaster", "cinderella", "vocaloid",
           "project", "sekai", "mechatro"}
SERIES_TOKENS = {
    "NIKKE": ["nikke"], "하츠네미쿠": ["hatsune miku", "vocaloid"],
    "원신": ["genshin"], "리그오브레전드": ["league of legends"],
    "페이트/그랜드 오더": ["fate/grand order", "fate"],
    "Fate 시리즈": ["fate"], "도검난무": ["touken ranbu"],
    "하이큐!!": ["haikyu"], "문호 스트레이독스": ["bungo stray dogs"],
    "사이코패스 (PSYCHO-PASS)": ["psycho-pass"],
    "유리!!! on ICE": ["yuri"], "오소마츠 상": ["osomatsu"],
    "유루캠△": ["laid-back camp", "laid back camp"],
    "죠죠의 기묘한 모험": ["jojo"],
    "꼬마마법사 레미": ["ojamajo", "doremi"],
    "진 여신전생": ["shin megami tensei"],
    "메카트로 위고": ["mechatro"],
    "소녀전선": ["girls' frontline", "girls frontline"],
    "제5인격": ["identity v"], "소녀 종말 여행": ["girls' last tour"],
    "가브릴 드롭아웃": ["gabriel dropout"],
    "시끌별 녀석들": ["urusei yatsura"],
    "카구야 님은 고백받고 싶어": ["kaguya-sama", "kaguya sama"],
    "넨도로이드 플레이세트": ["playset"],
    "레아님 (Original)": ["lea"],
    "5등분의 신부": ["quintessential quintuplets"],
    "마에카와 미쿠": ["idolmaster", "cinderella girls"],
    "쿠드와후타": ["kud wafter"],
}


def ctoks(s):
    s = (s or "").lower()
    for src, dst in (("sengomuramasa", "sengo muramasa"),
                     ("kashukiyomitsu", "kashu kiyomitsu"),
                     ("kashuu", "kashu"), ("chuuya", "chuya"),
                     ("mechatrowe", "mechatro we"), ("wego", "we go")):
        s = s.replace(src, dst)
    return [t for t in b4.toks(s) if t not in GS_STOP and t != "of"]


def gs_allowed_lines(item):
    en = (item.get("english_name") or "").lower()
    if "nendoroid doll" in en:
        return {"nendoroid_doll"}
    if "nendoroid more" in en:
        return {"nendoroid_more"}
    if "plamatea" in en or "moderoid" in en or "plamax" in en:
        return {"plastic_model"}
    return b4.allowed_lines(item)


def gs_candidates(item, pool):
    a = {t for t in ctoks(item.get("english_name"))
         if not t.isdigit() or len(t) in (2, 4)}
    lines = gs_allowed_lines(item)
    if not a or not lines:
        return a, []
    db_low = (item.get("english_name") or "").lower()
    scored = []
    for e in pool:
        if e["_line"] not in lines:
            continue
        title_low = e["title"].lower()
        bad = False
        for sub in ("plamatea", "moderoid", "plamax", "pop up parade",
                    "hello! good smile", "tenitol", "bicute", "surprise",
                    "co-de", "doll", "playset", "ascension", "shimatsuken",
                    "coach", "uchiban", "white rose", "moody summer",
                    "teamukyo", "kentaro yabuki", "happy 16th birthday",
                    "glass princess", "nonsense red", "black shadow",
                    "wonderland bunny", "medical rabbit"):
            if sub in db_low and sub not in title_low:
                bad = True
                break
        if bad:
            continue
        for sub in ("ascension", "shimatsuken", "coach ver", "uchiban",
                    "white rose", "moody summer", "dx ver", "another color",
                    "second affection", "first affection",
                    "sparkling summer", "winter shopper",
                    "post-shower", "banquet princess"):
            if sub in title_low and sub not in db_low:
                bad = True
                break
        if bad:
            continue
        bset = set(ctoks(e["title"]))
        if not bset:
            continue
        inter = len(a & bset)
        if inter == 0 or (inter / len(bset) < 0.99 and inter / len(a) < 0.99):
            continue
        scored.append({"cont_official": round(inter / len(bset), 4),
                       "cont_db": round(inter / len(a), 4),
                       "title": e["title"], "url": e["url"],
                       "source": e["source"], "line": e["_line"],
                       "number": e.get("number"),
                       "official_product_id": e["official_product_id"]})
    uniq, seen = [], set()
    for s in sorted(scored, key=lambda x: (0 if x["source"] == "new" else 1)):
        k = s["title"].lower()
        if k in seen:
            continue
        seen.add(k)
        uniq.append(s)
    uniq.sort(key=lambda x: -x["cont_db"])
    return a, uniq[:5]


def fetch_gs_page(client, cand):
    body, final_url = client.get(cand["url"], cache_ttl_sec=30 * 24 * 3600)
    if "goodsmile.info" in final_url:
        parsed = b1.parse_product_page(final_url, body)
        parsed.update(jan=None,
                      official_product_id=cand["official_product_id"],
                      preorder_start=None, preorder_end=None)
        return parsed, final_url, b1.ATTRIBUTION
    adapter = GoodSmileAdapter()
    pa = adapter.parse(final_url, body)
    ex, fields = pa["extracted"], pa["fields"]
    release_raw, months = b3.parse_release_months(body)
    images = pa["image_urls"]
    if len(images) < 3:
        groups = collections.OrderedDict()
        for src, gid in re.findall(
                r'(?:src|data-zoom-src)="([^"]+/product/image/product/\d+/(\d+)/[^"]+\.(?:jpg|png|webp))"',
                body):
            absolute = urllib.parse.urljoin(final_url, html.unescape(src))
            groups.setdefault(gid, [])
            if absolute not in groups[gid]:
                groups[gid].append(absolute)
        if groups:
            first = next(iter(groups.values()))
            if len(first) > len(images):
                images = first
    parsed = {
        "title": fields.get("character"),
        "number": ex.get("product_number") or cand.get("number"),
        "series_official": ex.get("series_official"),
        "manufacturer_official": ex.get("manufacturer_official"),
        "category_official": cand["line"], "price": ex.get("price"),
        "price_currency": ex.get("price_currency"),
        "price_raw": f"¥{ex['price']:,}" if ex.get("price") else None,
        "release_month": months[-1] if months else None,
        "original_release_month": months[0] if len(months) > 1 else None,
        "rerelease_months": months[1:] if len(months) > 1 else [],
        "release_raw": release_raw, "release_info": release_raw,
        "released_by": ex.get("manufacturer_official"),
        "distributed_by": "Good Smile Company",
        "specifications": ex.get("specifications"),
        "sculptor": ex.get("sculptor"), "cooperation": None,
        "height_mm": ex.get("height_mm"),
        "scale_ratio": ex.get("scale_ratio"),
        "material": ex.get("material"), "copyright": ex.get("copyright"),
        "jan": ex.get("jan"),
        "official_product_id": ex.get("official_product_id"),
        "preorder_start": ex.get("preorder_start"),
        "preorder_end": ex.get("preorder_end"),
        "image_urls": images,
    }
    return parsed, final_url, b3.ATTRIBUTION


# 수동 검수에서 버전 오매칭이 확인돼 스테이징 제외한 uid
GS_MANUAL_EXCLUDE = {
    157: "Snow Miku Feast ver.인데 공식 후보는 무인 figma Snow Miku라 버전 불일치",
    672: "캐릭터명이 Moody Summer Oberon인데 후보는 Refreshing Summer Prince라 버전 불일치",
    2490: "무인 카슈 키요미츠인데 후보는 STARFLYER Pilot Ver.라 버전 불일치",
    2540: "하이바 리에프 & 야쿠 모리스케 세트인데 후보는 리에프 단품이라 확정 불가",
}


def phase_gs(client, limit=None):
    _, _, rem = remaining_items()
    pool = b4.load_pool()
    for e in pool:
        e["_line"] = b4.line_of_title(e["title"])
    done = staged_uids()
    targets = [i for i in rem if i["uid"] not in done]
    if limit:
        targets = targets[:limit]
    decisions, staged, reviewed = [], 0, 0
    for item in targets:
        if item["uid"] in GS_MANUAL_EXCLUDE:
            decisions.append(
                {"uid": item["uid"],
                 "manufacturer": item.get("manufacturer"),
                 "english_name": item.get("english_name"),
                 "source": "goodsmile_store", "verdict": "review",
                 "reason": GS_MANUAL_EXCLUDE[item["uid"]]})
            reviewed += 1
            continue
        a, cands = gs_candidates(item, pool)
        base = {"uid": item["uid"], "manufacturer": item.get("manufacturer"),
                "english_name": item.get("english_name"),
                "source": "goodsmile_store"}
        if not cands:
            decisions.append({**base, "verdict": "no_candidate",
                              "reason": "굿스마일 인덱스에 캐릭터+버전 토큰이 모두 맞는 후보 없음"})
            continue
        verdict, tried = None, []
        for cand in cands:
            try:
                parsed, final_url, attribution = fetch_gs_page(client, cand)
            except BlockedError as e:
                verdict = {**base, "verdict": "blocked", "reason": str(e),
                           "candidates": cands}
                break
            except Exception as e:
                tried.append({"title": cand["title"], "url": cand["url"],
                              "reject": f"fetch_fail {type(e).__name__} {e}"})
                continue
            mfr_ok = mfr_match(item.get("manufacturer"),
                               parsed.get("manufacturer_official"))
            series_off = (parsed.get("series_official") or "").lower()
            series_keys = SERIES_TOKENS.get(item.get("series") or "", [])
            series_ok = (not series_keys) or (not series_off) or \
                any(k in series_off for k in series_keys)
            height_ok = True
            if parsed.get("height_mm") and str(item.get("scale") or "").isdigit():
                height_ok = abs(parsed["height_mm"] - int(item["scale"])) <= 60
            info = {"title": cand["title"], "url": final_url,
                    "official_title": parsed.get("title"),
                    "manufacturer_official": parsed.get("manufacturer_official"),
                    "series_official": parsed.get("series_official"),
                    "height_mm": parsed.get("height_mm"),
                    "cont_db": cand["cont_db"]}
            if mfr_ok is False:
                tried.append({**info, "reject": "manufacturer_mismatch"})
                continue
            if not series_ok:
                tried.append({**info, "reject": "series_mismatch"})
                continue
            if not height_ok:
                tried.append({**info, "reject": "height_mismatch"})
                continue
            if cand["cont_db"] < 0.99 and len(a) >= 3 and not (
                    mfr_ok and series_ok and height_ok
                    and cand["cont_db"] >= 0.5):
                verdict = {**base, "verdict": "review",
                           "reason": "캐릭터명은 맞으나 DB 버전 토큰 일부가 공식 제목에 없어 버전 확정 불가",
                           "candidates": [info] + tried}
                break
            flags = []
            if mfr_ok is None:
                flags.append("manufacturer_unverified")
            if cand["cont_db"] < 0.99:
                flags.append("name_match_medium")
            match_info = {
                "method": "name_series_rematch_gs",
                "confidence": "high" if cand["cont_db"] >= 0.99 and mfr_ok else "medium",
                "score": cand["cont_db"],
                "cont_official": cand["cont_official"],
                "cont_db": cand["cont_db"], "index_title": cand["title"],
                "index_source": cand["source"], "candidates": cands}
            rec = stage_record(item, parsed, final_url, attribution,
                               match_info, flags, line=cand["line"],
                               number=parsed.get("number") or cand.get("number"))
            if rec:
                staged += 1
            verdict = {**base, "verdict": "staged", "source_url": final_url,
                       "official_title": parsed.get("title"),
                       "photos": len(rec["images"]) if rec else None,
                       "reason": "캐릭터+시리즈+라인 일치, 공식 페이지 제조사/높이 검증 통과"}
            break
        if verdict is None:
            verdict = {**base,
                       "verdict": "review" if tried else "no_candidate",
                       "reason": "후보가 있으나 제조사/시리즈/높이 검증에서 제외됨",
                       "candidates": tried}
        if verdict["verdict"] == "review":
            reviewed += 1
        decisions.append(verdict)
        print(f"[gs] uid={item['uid']} {item.get('manufacturer')} "
              f"{item.get('english_name')} -> {verdict['verdict']}", flush=True)
    save_part("goodsmile_store", decisions,
              {"targets": len(targets), "staged": staged, "review": reviewed,
               "requests": client.requests, "cache_hits": client.cache_hits})
    print(f"[gs] 대상 {len(targets)} 스테이징 {staged} 검수 {reviewed} "
          f"(요청 {client.requests}, 캐시 {client.cache_hits})", flush=True)
    return decisions


# ---------------------------------------------------------------- 목록 소스 공통
def anchor_entries(body, base_url, href_re):
    entries, seen = [], set()
    for href, inner in re.findall(href_re + r'[^>]*>(.*?)</a>', body, re.S):
        text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", inner)).split())
        url = urllib.parse.urljoin(base_url, html.unescape(href))
        if url in seen or len(text) < 3:
            continue
        seen.add(url)
        entries.append({"title": text, "url": url})
    return entries


def sitemap_entries(client, sitemap_url):
    body, _ = client.get(sitemap_url, cache_ttl_sec=7 * 24 * 3600)
    entries = []
    for block in re.findall(r"<url>(.*?)</url>", body, re.S):
        loc = re.search(r"<loc>([^<]+)</loc>", block)
        if not loc:
            continue
        url = html.unescape(loc.group(1))
        if "/products/" not in url:
            continue
        titles = re.findall(r"<image:title>([^<]+)</image:title>", block)
        entries.append({"title": html.unescape(titles[0]) if titles else "",
                        "url": url})
    return entries


def match_entries(item, entries, mode):
    exact, review = [], []
    if mode == "jp":
        terms, years = jp_terms_for(item)
        if not terms:
            return exact, review
        char_names = {n for n, _ in terms
                      if n in JP_DICTIONARY["characters"]}
        for e in entries:
            if not e["title"]:
                continue
            missing = jp_title_missing(e["title"], terms, years)
            if not missing:
                exact.append(e)
            elif len(missing) <= 1 and not (set(missing) & char_names):
                review.append({**e, "missing": missing})
    else:
        a = {t for t in ctoks(item.get("english_name"))
             if not t.isdigit() or len(t) == 4}
        if not a:
            return exact, review
        for e in entries:
            bset = set(ctoks(e["title"]))
            if not bset:
                continue
            inter = len(a & bset)
            if inter == len(a):
                exact.append(e)
            elif inter >= max(1, len(a) - 1) and inter / len(a) >= 0.5:
                review.append({**e, "missing": sorted(a - bset)})
    return exact, review


def run_list_source(client, name, manufacturers, attribution, discover,
                    parse_fn, mode="jp"):
    _, _, rem = remaining_items()
    done = staged_uids()
    targets = [i for i in rem if i.get("manufacturer") in manufacturers
               and i["uid"] not in done]
    base_info = {"targets": len(targets), "staged": 0, "review": 0}
    if not targets:
        save_part(name, [], base_info)
        print(f"[{name}] 대상 없음", flush=True)
        return []
    try:
        entries = discover(client)
    except BlockedError as e:
        decisions = [{"uid": i["uid"], "manufacturer": i.get("manufacturer"),
                      "english_name": i.get("english_name"), "source": name,
                      "verdict": "blocked", "reason": str(e)}
                     for i in targets]
        save_part(name, decisions, {**base_info, "blocked": str(e)})
        print(f"[{name}] BLOCKED {e}", flush=True)
        return decisions
    except Exception as e:
        decisions = [{"uid": i["uid"], "manufacturer": i.get("manufacturer"),
                      "english_name": i.get("english_name"), "source": name,
                      "verdict": "fetch_fail",
                      "reason": f"공식 목록 수집 실패: {type(e).__name__} {e}"}
                     for i in targets]
        save_part(name, decisions, {**base_info, "error": str(e)})
        print(f"[{name}] 목록 실패 {e}", flush=True)
        return decisions
    print(f"[{name}] 대상 {len(targets)}건, 공식 목록 {len(entries)}건",
          flush=True)
    decisions, staged, reviewed = [], 0, 0
    for item in targets:
        base = {"uid": item["uid"], "manufacturer": item.get("manufacturer"),
                "english_name": item.get("english_name"), "source": name}
        exact, review_cands = match_entries(item, entries, mode)
        if not exact:
            if review_cands:
                reviewed += 1
                decisions.append(
                    {**base, "verdict": "review",
                     "reason": "캐릭터는 맞으나 라인/버전/연도 일부가 공식 제목에 없어 확정 불가",
                     "candidates": review_cands[:4]})
            else:
                decisions.append(
                    {**base, "verdict": "no_candidate",
                     "reason": "공식 목록에 캐릭터+버전이 모두 맞는 제품 없음"})
            continue
        fetched = []
        for e in exact[:6]:
            try:
                parsed, final_url = parse_fn(client, item, e)
            except BlockedError as ex:
                fetched.append({"entry": e, "reject": f"blocked {ex}"})
                break
            except Exception as ex:
                fetched.append({"entry": e,
                                "reject": f"fetch_fail {type(ex).__name__} {ex}"})
                continue
            if not parsed.get("title"):
                fetched.append({"entry": e, "reject": "parse_fail_no_title",
                                "url": final_url})
                continue
            if mode == "jp":
                terms, years = jp_terms_for(item)
                missing = jp_title_missing(parsed["title"], terms, years)
                hard = [m for m in missing
                        if m in JP_DICTIONARY["characters"]
                        or m in JP_DICTIONARY["versions"]]
                if hard:
                    fetched.append({"entry": e, "url": final_url,
                                    "official_title": parsed["title"],
                                    "reject": f"title_verify_fail {hard}"})
                    continue
            db_h = int(item["scale"]) if str(item.get("scale") or "").isdigit() else None
            hdiff = abs(parsed["height_mm"] - db_h) \
                if parsed.get("height_mm") and db_h else None
            fetched.append({"entry": e, "parsed": parsed, "url": final_url,
                            "height_diff": hdiff})
        ok = [f for f in fetched if "parsed" in f]
        if not ok:
            reviewed += 1
            decisions.append(
                {**base, "verdict": "review",
                 "reason": "목록 후보는 있으나 공식 페이지 검증 실패",
                 "candidates": [{k: v for k, v in f.items() if k != "parsed"}
                                 for f in fetched]})
            continue
        chosen = None
        if len(ok) == 1:
            chosen = ok[0]
        else:
            close = [f for f in ok
                     if f["height_diff"] is not None and f["height_diff"] <= 20]
            if len(close) == 1:
                chosen = close[0]
        if chosen is None:
            reviewed += 1
            decisions.append(
                {**base, "verdict": "review",
                 "reason": "공식 후보 복수(버전/스케일 구분 불가)",
                 "candidates": [{"title": f["entry"]["title"],
                                  "url": f["url"],
                                  "official_title": f["parsed"].get("title"),
                                  "height_mm": f["parsed"].get("height_mm")}
                                 for f in ok]})
            continue
        parsed = chosen["parsed"]
        if chosen["height_diff"] is not None and chosen["height_diff"] > 60:
            reviewed += 1
            decisions.append(
                {**base, "verdict": "review",
                 "reason": "공식 높이가 DB 크기와 크게 달라 버전 의심",
                 "candidates": [{"title": chosen["entry"]["title"],
                                  "url": chosen["url"],
                                  "official_title": parsed.get("title"),
                                  "height_mm": parsed.get("height_mm"),
                                  "db_height_mm": item.get("scale")}]})
            continue
        flags = []
        if len(ok) > 1:
            flags.append("multiple_candidates_height_resolved")
        match_info = {"method": f"jp_dictionary_{name}" if mode == "jp"
                      else f"name_match_{name}",
                      "confidence": "high" if not flags else "medium",
                      "index_title": chosen["entry"]["title"],
                      "index_source": name,
                      "candidates": [{"title": f["entry"]["title"],
                                       "url": f["url"]} for f in ok]}
        rec = stage_record(item, parsed, chosen["url"], attribution,
                           match_info, flags)
        if rec:
            staged += 1
        decisions.append({**base, "verdict": "staged",
                          "source_url": chosen["url"],
                          "official_title": parsed.get("title"),
                          "photos": len(rec["images"]) if rec else None,
                          "reason": "캐릭터+시리즈+라인/버전 일치, 공식 페이지 검증 통과"})
        print(f"[{name}] uid={item['uid']} {item.get('english_name')} -> staged",
              flush=True)
    save_part(name, decisions,
              {**base_info, "staged": staged, "review": reviewed,
               "list_entries": len(entries),
               "requests": client.requests, "cache_hits": client.cache_hits})
    print(f"[{name}] 스테이징 {staged} 검수 {reviewed} "
          f"(요청 {client.requests}, 캐시 {client.cache_hits})", flush=True)
    return decisions


def adapter_parsed(pa, item, manufacturer_official):
    ex = pa["extracted"]
    return {
        "title": pa["fields"].get("character"),
        "number": None, "series_official": ex.get("series_official"),
        "manufacturer_official": manufacturer_official,
        "category_official": item.get("position"),
        "price": ex.get("price"), "price_currency": ex.get("price_currency"),
        "price_raw": None, "release_month": ex.get("release_month"),
        "original_release_month": None, "rerelease_months": [],
        "release_raw": ex.get("release_text"), "release_info": None,
        "released_by": manufacturer_official, "distributed_by": None,
        "specifications": ex.get("specifications"),
        "sculptor": ex.get("sculptor"), "cooperation": None,
        "height_mm": ex.get("height_mm"),
        "scale_ratio": ex.get("scale_ratio"),
        "material": ex.get("material"), "copyright": ex.get("copyright"),
        "jan": ex.get("jan"), "name_jp": ex.get("name_jp"),
        "brand": ex.get("brand"), "product_type": ex.get("product_type"),
        "size_text": ex.get("size_text"),
        "image_urls": pa["image_urls"],
    }


# ---------------------------------------------------------------- FuRyu
def phase_furyu(client):
    def discover(c):
        entries = []
        body, _ = c.get("https://furyu-hm.com/sitemap.xml",
                        cache_ttl_sec=7 * 24 * 3600)
        for loc in re.findall(r"<loc>([^<]+sitemap_products[^<]+)</loc>", body):
            entries += sitemap_entries(c, html.unescape(loc))
        for url in ("https://furyuprize.com/schedule",
                    "https://furyuprize.com/character"):
            try:
                body, final = c.get(url, cache_ttl_sec=7 * 24 * 3600)
            except Exception as e:
                print(f"[furyu] {url} 실패 {e}", flush=True)
                continue
            entries += anchor_entries(
                body, final, r'href="(https://furyuprize\.com/item/\d+)"')
        by_url = {}
        for e in entries:
            if e["url"] not in by_url or \
                    len(e["title"]) > len(by_url[e["url"]]["title"]):
                by_url[e["url"]] = e
        return list(by_url.values())

    adapter = FuryuAdapter()

    def parse_fn(c, item, entry):
        body, final = c.get(entry["url"], cache_ttl_sec=30 * 24 * 3600)
        pa = adapter.parse(final, body)
        return adapter_parsed(pa, item, "FuRyu"), final

    return run_list_source(client, "furyu", {"FuRyu"},
                           "출처: FURYU 공식 제품 페이지",
                           discover, parse_fn, mode="jp")


# ---------------------------------------------------------------- Hobby-sakura
def phase_hobby(client):
    def discover(c):
        entries, seen = [], set()
        for page in range(1, 8):
            url = "https://hobby-sakura.com/products/" + \
                (f"page/{page}/" if page > 1 else "")
            try:
                body, final = c.get(url, cache_ttl_sec=7 * 24 * 3600)
            except Exception as e:
                print(f"[hobby] {url} 실패 {e}", flush=True)
                break
            got = anchor_entries(
                body, final,
                r'href="(https://hobby-sakura\.com/products/[^"]+/)"')
            new = [e for e in got if e["url"] not in seen
                   and not e["url"].rstrip("/").endswith("/products")]
            for e in new:
                seen.add(e["url"])
            entries += new
            if not new:
                break
        return entries

    def parse_fn(c, item, entry):
        body, final = c.get(entry["url"], cache_ttl_sec=30 * 24 * 3600)
        parsed = generic_parse(final, body,
                               manufacturer_official="Hobby Sakura",
                               series_official="勝利の女神：NIKKE")
        parsed["image_urls"] = [u for u in parsed["image_urls"]
                                if "wp-content/uploads" in u][:6] \
            or parsed["image_urls"][:6]
        return parsed, final

    return run_list_source(client, "hobby_sakura", {"Hobby-sakura"},
                           "출처: Hobby Sakura 공식 제품 페이지",
                           discover, parse_fn, mode="jp")


# ---------------------------------------------------------------- Design COCO
def phase_coco(client):
    def discover(c):
        entries = []
        body, _ = c.get("https://coco-store.jp/sitemap.xml",
                        cache_ttl_sec=7 * 24 * 3600)
        for loc in re.findall(r"<loc>([^<]+sitemap_products[^<]+)</loc>", body):
            entries += sitemap_entries(c, html.unescape(loc))
        return entries

    def parse_fn(c, item, entry):
        body, final = c.get(entry["url"], cache_ttl_sec=30 * 24 * 3600)
        parsed = generic_parse(final, body,
                               manufacturer_official="Design COCO")
        parsed["image_urls"] = [u for u in parsed["image_urls"]
                                if "cdn/shop/files" in u][:6] \
            or parsed["image_urls"][:6]
        return parsed, final

    return run_list_source(client, "design_coco", {"Design COCO"},
                           "출처: COCO Store(디자인코코 공식 EC) 제품 페이지",
                           discover, parse_fn, mode="jp")


# ---------------------------------------------------------------- APEX
def phase_apex(client):
    def discover(c):
        entries, seen = [], set()
        for brand in ("apex-toys", "arctech", "limepie"):
            for page in range(1, 41):
                url = f"https://apex-toys.com/products?brand={brand}" + \
                    (f"&page={page}" if page > 1 else "")
                try:
                    body, final = c.get(url, cache_ttl_sec=7 * 24 * 3600)
                except Exception as e:
                    print(f"[apex] {url} 실패 {e}", flush=True)
                    break
                got = anchor_entries(body, final,
                                     r'href="(/product/[^"?]+)(?:\?[^"]*)?"')
                new = [e for e in got if e["url"] not in seen]
                for e in new:
                    seen.add(e["url"])
                entries += new
                if not new:
                    break
        return entries

    adapter = ApexAdapter()

    def parse_fn(c, item, entry):
        body, final = c.get(entry["url"], cache_ttl_sec=30 * 24 * 3600)
        pa = adapter.parse(final, body)
        return adapter_parsed(pa, item, "APEX"), final

    return run_list_source(client, "apex", {"APEX", "AEPX", "APEX (APEX)"},
                           "출처: APEX-TOYS 공식 제품 페이지",
                           discover, parse_fn, mode="en")


# ---------------------------------------------------------------- Alter
def phase_alter(client):
    def discover(c):
        entries, seen = [], set()
        urls = ["https://alter-web.jp/figure/",
                "https://alter-web.jp/collabo/",
                "https://alter-web.jp/altair/",
                "https://alter-web.jp/products/",
                "https://alter-web.jp/"]
        urls += [f"https://alter-web.jp/products/?mm={mm}"
                 for mm in range(1, 13)]
        for url in urls:
            try:
                body, final = c.get(url, cache_ttl_sec=7 * 24 * 3600)
            except Exception as e:
                print(f"[alter] {url} 실패 {e}", flush=True)
                continue
            for e in anchor_entries(body, final, r'href="(/products/\d+/)"'):
                if e["url"] not in seen:
                    seen.add(e["url"])
                    entries.append(e)
        return entries

    adapter = AlterAdapter()

    def parse_fn(c, item, entry):
        body, final = c.get(entry["url"], cache_ttl_sec=30 * 24 * 3600)
        pa = adapter.parse(final, body)
        parsed = adapter_parsed(pa, item, "Alter")
        if pa["extracted"].get("name_jp"):
            parsed["title"] = pa["extracted"]["name_jp"]
        return parsed, final

    return run_list_source(client, "alter", {"Alter"},
                           "출처: ALTER 공식 제품 페이지",
                           discover, parse_fn, mode="jp")


# ---------------------------------------------------------------- Medicos
def phase_medicos(client):
    def discover(c):
        entries, seen = [], set()
        for page in range(1, 31):
            url = "https://www.medicos-e.net/gallery/" + \
                (f"page/{page}/" if page > 1 else "")
            try:
                body, final = c.get(url, cache_ttl_sec=7 * 24 * 3600)
            except Exception as e:
                print(f"[medicos] {url} 실패 {e}", flush=True)
                break
            got = anchor_entries(
                body, final,
                r'href="(https://www\.medicos-e\.net/gallery/[^"]+)"')
            new = []
            for e in got:
                if "/page/" in e["url"] or \
                        e["url"].rstrip("/").endswith(("/gallery", "/feed")):
                    continue
                slug = urllib.parse.unquote(
                    e["url"].rstrip("/").rsplit("/", 1)[-1])
                e = {**e, "title": f"{e['title']} {slug}"}
                if e["url"] not in seen:
                    seen.add(e["url"])
                    new.append(e)
            entries += new
            if not new:
                break
        return entries

    adapter = MedicosAdapter()

    def parse_fn(c, item, entry):
        body, final = c.get(entry["url"], cache_ttl_sec=30 * 24 * 3600)
        pa = adapter.parse(final, body)
        return adapter_parsed(pa, item, "Medicos"), final

    return run_list_source(client, "medicos", {"Medicos"},
                           "출처: MEDICOS ENTERTAINMENT 공식 제품 페이지",
                           discover, parse_fn, mode="jp")



# ---------------------------------------------------------------- TAITO
def phase_taito(client):
    """TAITO 공식 프라이즈 상세(/taito-prize/<id>) 매칭.

    공식 목록은 JS 템플릿이라 정적 발견이 안 되고 sitemap에도 제품 URL이
    없다(config/collectors.json 확인 기록). 제품 URL 발견은 검색/프라이즈
    정리 페이지의 공식 링크를 후보로만 쓰고, 판정은 공식 상세 페이지의
    제목·사이즈·등장월로만 한다. robots Crawl-delay 20초 준수(HttpClient).
    """
    _, _, rem = remaining_items()
    done = staged_uids()
    targets = [i for i in rem if i.get("manufacturer") == "TAITO"
               and i["uid"] not in done]
    # 후보 URL 수집: 프라이즈 정리 페이지에 실린 공식 상세 링크
    candidate_urls = {}
    for index_url in ("https://cocoaore.jp/prize/hatsunemiku202301/",
                      "https://teles-cope.com/prize/hatsunemiku"):
        try:
            body, _ = client.get(index_url, cache_ttl_sec=7 * 24 * 3600)
        except Exception as e:
            print(f"[taito] 후보 인덱스 {index_url} 실패 {e}", flush=True)
            continue
        # h4 제품명 블록 단위로 공식 링크를 수집(제목은 후보 선별용)
        for block in re.split(r"<h4[^>]*>", body)[1:]:
            head = re.match(r"(.*?)</h4>", block, re.S)
            link = re.search(
                r"(https://(?:www\.)?taito\.co\.jp/taito-prize/\d{10})", block)
            if not head or not link:
                continue
            title = " ".join(re.sub(r"<[^>]+>", " ", head.group(1)).split())
            candidate_urls.setdefault(link.group(1), title)
    print(f"[taito] 대상 {len(targets)}건, 공식 상세 후보 URL "
          f"{len(candidate_urls)}개", flush=True)
    decisions, staged, reviewed = [], 0, 0
    for item in targets:
        base = {"uid": item["uid"], "manufacturer": item.get("manufacturer"),
                "english_name": item.get("english_name"), "source": "taito"}
        terms, years = jp_terms_for(item)
        cands = []
        for url, context in candidate_urls.items():
            missing = jp_title_missing(context, terms, years)
            if not missing:
                cands.append(url)
        if not cands:
            decisions.append(
                {**base, "verdict": "no_candidate",
                 "reason": "공식 목록 JS 렌더링+sitemap 제품 URL 없음. "
                           "후보 인덱스에서 캐릭터+버전이 맞는 공식 상세 링크를 찾지 못함"})
            continue
        fetched = []
        for url in cands[:4]:
            try:
                body, final = client.get(url, cache_ttl_sec=30 * 24 * 3600)
            except BlockedError as e:
                fetched.append({"url": url, "reject": f"blocked {e}"})
                break
            except Exception as e:
                fetched.append({"url": url,
                                "reject": f"fetch_fail {type(e).__name__} {e}"})
                continue
            og = og_meta(body)
            title = re.sub(r"タイトープライズ詳細$", "",
                           og.get("og:title") or "").strip()
            lines = text_lines(body)
            size_m = re.search(r"サイズ\s*約?\s*([\d.]+)\s*cm",
                               og.get("og:description") or "")
            height = round(float(size_m.group(1)) * 10) if size_m else None
            release_month = None
            for i, l in enumerate(lines):
                if l == title and i + 4 < len(lines) and \
                        re.fullmatch(r"\d{4}年", lines[i + 2] or ""):
                    release_month = f"{lines[i + 2][:4]}-{int(lines[i + 3]):02d}"
                    break
            missing = jp_title_missing(title, terms, years)
            hard = [m for m in missing
                    if m in JP_DICTIONARY["characters"]
                    or m in JP_DICTIONARY["versions"]]
            # 타이크레 한정판은 별도 제품이라 DB에 표기가 없으면 제외
            if "タイクレ限定" in title and "限定" not in \
                    (item.get("character") or ""):
                hard.append("taikure_limited")
            if any(k in title for k in
                   ("ぬいぐるみ", "アクリルスタンド", "マスコット",
                    "クッション", "タオル")):
                hard.append("not_figure")
            if hard:
                fetched.append({"url": final, "official_title": title,
                                "reject": f"title_verify_fail {hard}"})
                continue
            parsed = {
                "title": title, "number": None,
                "series_official": "初音ミク",
                "manufacturer_official": "TAITO",
                "category_official": "prize",
                "price": None, "price_currency": None, "price_raw": None,
                "release_month": release_month,
                "original_release_month": None, "rerelease_months": [],
                "release_raw": None, "release_info": None,
                "released_by": "TAITO", "distributed_by": None,
                "specifications": "プライズフィギュア",
                "sculptor": None, "cooperation": None,
                "height_mm": height, "scale_ratio": None,
                "material": None, "copyright": "© TAITO CORPORATION",
                "jan": None,
                "image_urls": [og["og:image"]] if og.get("og:image") else [],
            }
            db_h = int(item["scale"]) if str(item.get("scale") or "").isdigit() else None
            hdiff = abs(height - db_h) if height and db_h else None
            fetched.append({"url": final, "parsed": parsed,
                            "height_diff": hdiff})
        ok = [f for f in fetched if "parsed" in f]
        if not ok:
            reviewed += 1
            decisions.append(
                {**base, "verdict": "review",
                 "reason": "공식 상세 후보는 있으나 제목 검증 실패",
                 "candidates": [{k: v for k, v in f.items() if k != "parsed"}
                                 for f in fetched]})
            continue
        chosen = None
        if len(ok) == 1:
            chosen = ok[0]
        else:
            close = [f for f in ok
                     if f["height_diff"] is not None and f["height_diff"] <= 20]
            if len(close) == 1:
                chosen = close[0]
        if chosen is None or (chosen["height_diff"] is not None
                              and chosen["height_diff"] > 40):
            reviewed += 1
            decisions.append(
                {**base, "verdict": "review",
                 "reason": "공식 후보 복수 또는 높이가 DB와 달라 버전 확정 불가",
                 "candidates": [{"url": f["url"],
                                  "official_title": f["parsed"]["title"],
                                  "height_mm": f["parsed"]["height_mm"]}
                                 for f in ok]})
            continue
        match_info = {"method": "jp_dictionary_taito", "confidence": "high",
                      "index_title": chosen["parsed"]["title"],
                      "index_source": "taito",
                      "candidates": [{"url": f["url"]} for f in ok]}
        rec = stage_record(item, chosen["parsed"], chosen["url"],
                           "출처: TAITO 공식 프라이즈 제품 페이지",
                           match_info, ["prize_no_price"])
        if rec:
            staged += 1
        decisions.append({**base, "verdict": "staged",
                          "source_url": chosen["url"],
                          "official_title": chosen["parsed"]["title"],
                          "photos": len(rec["images"]) if rec else None,
                          "reason": "캐릭터+라인/버전 일치, 공식 상세 제목·사이즈 검증 통과"})
        print(f"[taito] uid={item['uid']} {item.get('english_name')} -> staged",
              flush=True)
    save_part("taito", decisions,
              {"targets": len(targets), "staged": staged, "review": reviewed,
               "candidate_urls": len(candidate_urls),
               "requests": client.requests, "cache_hits": client.cache_hits})
    print(f"[taito] 스테이징 {staged} 검수 {reviewed} "
          f"(요청 {client.requests}, 캐시 {client.cache_hits})", flush=True)
    return decisions


# ---------------------------------------------------------------- 기타 공식 스토어
def shopify_discover(client, host):
    entries = []
    body, _ = client.get(f"https://{host}/sitemap.xml",
                         cache_ttl_sec=7 * 24 * 3600)
    for loc in re.findall(r"<loc>([^<]+sitemap_products[^<]+)</loc>", body):
        entries += sitemap_entries(client, html.unescape(loc))
    return entries


def phase_shops(client):
    """Myethos/AMAKUNI/MegaHouse/KADOKAWA/eStream/ALPAMAX 등 공식 스토어."""
    results = []

    def generic_parse_fn(mfr, img_hint=None):
        def parse_fn(c, item, entry):
            body, final = c.get(entry["url"], cache_ttl_sec=30 * 24 * 3600)
            parsed = generic_parse(final, body, manufacturer_official=mfr)
            if not parsed.get("title") or len(parsed["title"]) < 3 or \
                    "SCRBLE" in parsed["title"] or \
                    "SCRAMBLE FIGURE" in parsed["title"]:
                parsed["title"] = entry.get("title") or parsed.get("title")
            if img_hint:
                imgs = [u for u in parsed["image_urls"] if img_hint in u]
                if imgs:
                    parsed["image_urls"] = imgs[:6]
            else:
                parsed["image_urls"] = parsed["image_urls"][:6]
            return parsed, final
        return parse_fn

    # Myethos Japan 공식 EC(Shopify 계열 /products/<JAN>)
    try:
        results += run_list_source(
            client, "myethos_jp", {"Myethos", "미토스"},
            "출처: Myethos Japan 공식 스토어 제품 페이지",
            lambda c: anchor_entries(
                c.get("https://myethos.jp/", cache_ttl_sec=7 * 24 * 3600)[0],
                "https://myethos.jp/", r'href="(/products/\d+)"'),
            generic_parse_fn("Myethos", "cdn/shop"), mode="jp")
    except Exception as e:
        print(f"[myethos_jp] 실패 {e}", flush=True)

    # AMAKUNI 공식(product/index*.html 목록)
    def amakuni_discover(c):
        entries, seen = [], set()
        for url in ("https://amakuni.info/",):
            try:
                body, final = c.get(url, cache_ttl_sec=7 * 24 * 3600)
            except Exception as e:
                print(f"[amakuni] {url} 실패 {e}", flush=True)
                continue
            for e in anchor_entries(
                    body, final,
                    r'href="((?:https://amakuni\.info/)?product/index\d+\.html)"'):
                if e["url"] not in seen:
                    seen.add(e["url"])
                    entries.append(e)
        return entries
    results += run_list_source(
        client, "amakuni", {"AMAKUNI"},
        "출처: AMAKUNI 공식 제품 페이지",
        amakuni_discover, generic_parse_fn("AMAKUNI"), mode="jp")

    # MegaHouse 공식(megahobby.jp/products/item/<id>/)
    def megahouse_discover(c):
        entries, seen = [], set()
        for page in range(1, 21):
            url = "https://www.megahobby.jp/products/" + \
                (f"{page}/?sort=new" if page > 1 else "")
            try:
                body, final = c.get(url, cache_ttl_sec=7 * 24 * 3600)
            except Exception as e:
                print(f"[megahouse] {url} 실패 {e}", flush=True)
                break
            got = anchor_entries(body, final,
                                 r'href="(/products/item/\d+/)"')
            new = [e for e in got if e["url"] not in seen]
            for e in new:
                seen.add(e["url"])
            entries += new
            if not new:
                break
        return entries
    results += run_list_source(
        client, "megahouse", {"MEGA HOUSE"},
        "출처: メガハウス 공식 제품 페이지(megahobby.jp)",
        megahouse_discover, generic_parse_fn("MegaHouse"), mode="jp")

    # KADOKAWA kdcolle 공식
    def kdcolle_discover(c):
        entries, seen = [], set()
        for page in range(1, 11):
            url = "https://kdcolle.kadokawa.co.jp/product/" + \
                (f"?page={page}" if page > 1 else "")
            try:
                body, final = c.get(url, cache_ttl_sec=7 * 24 * 3600)
            except Exception as e:
                print(f"[kdcolle] {url} 실패 {e}", flush=True)
                break
            got = anchor_entries(body, final, r'href="(/product/[^"]+/)"')
            new = [e for e in got if e["url"] not in seen
                   and not e["url"].rstrip("/").endswith("/product")]
            for e in new:
                seen.add(e["url"])
            entries += new
            if not new:
                break
        return entries
    results += run_list_source(
        client, "kdcolle", {"KADOKAWA"},
        "출처: KADOKAWA kdcolle 공식 제품 페이지",
        kdcolle_discover, generic_parse_fn("KADOKAWA"), mode="jp")

    # eStream Shibuya Scramble 공식 EC
    try:
        results += run_list_source(
            client, "estream", {"eStream"},
            "출처: 渋谷スクランブルフィギュア 공식 EC 제품 페이지",
            lambda c: anchor_entries(
                c.get("https://ec.shibuya-scramble-figure.com"
                      "/shop/product_categories/ssf",
                      cache_ttl_sec=7 * 24 * 3600)[0],
                "https://ec.shibuya-scramble-figure.com/",
                r'href="(/shop/products/\d+)"'),
            generic_parse_fn("eStream", "cdn/shop"), mode="jp")
    except Exception as e:
        print(f"[estream] 실패 {e}", flush=True)

    # ALPAMAX(알파맥스) 공식 카테고리 목록
    def alphamax_discover(c):
        entries, seen = [], set()
        for url in ("https://alphamax.jp/ja-JP/Categories/index/figure",
                    "https://alphamax.jp/ja-JP/Categories/index/CollectionFigure"):
            try:
                body, final = c.get(url, cache_ttl_sec=7 * 24 * 3600)
            except Exception as e:
                print(f"[alphamax] {url} 실패 {e}", flush=True)
                continue
            for e in anchor_entries(
                    body, final, r'href="(/ja-JP/Products/detail/[^"]+)"'):
                if e["url"] not in seen:
                    seen.add(e["url"])
                    entries.append(e)
        return entries
    results += run_list_source(
        client, "alphamax", {"ALPAMAX"},
        "출처: アルファマックス 공식 제품 페이지",
        alphamax_discover, generic_parse_fn("ALPHAMAX"), mode="jp")
    return results


# ---------------------------------------------------------------- finalize
# 공식 소스를 찾지 못했거나 이번 배치에서 시도하지 않은 제조사의 사유.
# 리테일러 대체는 하지 않으며, 후보 URL은 메모로만 남긴다.
LONGTAIL_REASONS = {
    "Kotobukiya": ("blocked_403",
                   "공식 사이트 robots.txt 포함 403 차단 유지(2026-12-15 확인 기록). 우회하지 않음",
                   None),
    "Mihoyo": ("no_official_product_page",
               "miHoYo/HoYoverse 공식 상품 페이지는 중국 공식몰(타오바오 계열)·앱 내 상점 중심이라 정적 공식 제품 페이지를 확인하지 못함. Wondrous Travels는 굿스마일 스토어 후보가 있으나 제조사 표기(GSAS)와 DB(Mihoyo)가 달라 검수 분리",
               "https://www.goodsmile.com/en"),
    "HoYoverse": ("no_official_product_page",
                  "굿즈(아크릴/장패드/머그/쿠션 등)로 공식 정적 제품 페이지를 확인하지 못함. 동일 상품명 중복 등록 의심 항목 포함",
                  None),
    "Flare": ("no_official_list_found",
              "FLARE 공식 제품 목록 페이지를 검색으로 특정하지 못함(공식 발표는 SNS/리테일러 경유). 굿스마일 스토어 후보는 FREEing 제품이라 제조사 불일치로 제외",
              None),
    "SEGA": ("js_list_no_static_detail",
             "SEGA Plaza(segaplaza.jp)는 Nuxt JS 렌더링이고 sitemap에 제품 URL이 없어 정적 수집 불가. 내부 API 역추적은 하지 않음",
             "https://segaplaza.jp/prize/"),
    "Trieagles studio": ("no_official_product_page",
                         "스튜디오 제품으로 공식 정적 제품 페이지를 확인하지 못함. 굿스마일 후보는 GSAS 제품이라 제외",
                         None),
    "GNFTOYZ": ("no_official_product_page",
                "공식 정적 제품 페이지를 확인하지 못함", None),
    "SOSKILL": ("no_official_product_page",
                "공식 정적 제품 페이지를 확인하지 못함(프라모델 브랜드)", None),
    "blokees": ("no_official_product_page",
                "공식 정적 제품 페이지를 확인하지 못함", None),
    "Genesis": ("no_official_product_page",
                "PICODO 공식 정적 제품 페이지를 확인하지 못함", None),
    "하비맥스": ("no_official_product_page",
                "HobbyMax 공식 정적 제품 페이지를 확인하지 못함", None),
    "AniGift": ("no_official_product_page",
                "공식 정적 제품 페이지를 확인하지 못함", None),
    "Stargazer": ("no_official_product_page",
                  "공식 정적 제품 페이지를 확인하지 못함", None),
    "DMM Factory": ("no_official_product_page",
                    "공식 제품 페이지를 특정하지 못함. 굿스마일 후보는 제조사/버전 확정 불가",
                    None),
    "Hobby Stock": ("no_official_product_page",
                    "공식 제품 페이지를 특정하지 못함(Digital Stars 한정 유통 추정)",
                    None),
    "spiritale": ("official_store_no_archive",
                  "TAITO 직販 TAITO GEAR&GOODS(taito-goods.jp) 수주 기간 종료 후 아카이브 제품 페이지를 확인하지 못함",
                  "https://taito-goods.jp/"),
    "Wonderful Works": ("no_official_product_page",
                        "공식 정적 제품 페이지를 확인하지 못함. 굿스마일 후보는 제조사 표기 확인 필요",
                        None),
    "Fine Clover": ("no_official_product_page",
                    "공식 정적 제품 페이지를 확인하지 못함", None),
    "Phat!": ("no_candidate",
              "굿스마일 인덱스에 Playset #09 Cafe 후보가 있으나 버전(A/B) 확정 필요",
              None),
    "Orange Rouge": ("no_candidate",
                     "굿스마일 인덱스 재매칭에서 캐릭터+버전이 모두 맞는 후보 없음(구작/한정 추정)",
                     None),
    "Max Factory": ("no_candidate",
                    "굿스마일 인덱스 재매칭에서 캐릭터+버전이 모두 맞는 후보 없음",
                    None),
    "FREEing": ("no_candidate",
                "굿스마일 인덱스에 해당 버전 제품이 없음(신작/유통 전 추정)",
                None),
    "GOODSMILE아츠상하이": ("no_candidate",
                          "굿스마일 인덱스에 캐릭터+버전이 맞는 후보 없음", None),
    "Medicos": ("no_candidate",
                "공식 GALLERY 목록에서 캐릭터+버전이 맞는 제품 없음", None),
    "Alter": ("js_list",
              "공식 목록이 JS 렌더링이라 정적 수집으로 제품 URL을 충분히 확보하지 못함",
              "https://alter-web.jp/products/"),
    "APEX": ("no_candidate",
             "APEX 공식 목록(apex-toys/arctech/limepie 브랜드 전 페이지)에 캐릭터+버전이 맞는 제품 없음(중국 내수/타 브랜드 유통 추정)",
             "https://apex-toys.com/products?brand=apex-toys"),
    "AEPX": ("no_candidate",
             "APEX 공식 목록에 캐릭터+버전이 맞는 제품 없음", None),
    "APEX (APEX)": ("no_candidate",
                    "APEX 공식 목록에 캐릭터+버전이 맞는 제품 없음", None),
    "FuRyu": ("no_candidate",
              "공식몰 sitemap+프라이즈 스케줄 목록에 캐릭터+버전이 맞는 제품 없음(프라이즈 과거분은 스케줄 아카이브 없음)",
              "https://furyuprize.com/schedule"),
    "TAITO": ("no_candidate",
              "공식 목록 JS 렌더링+sitemap 제품 URL 없음. 후보 인덱스에서 맞는 공식 상세 링크를 찾지 못함",
              "https://www.taito.co.jp/taito-prize"),
    "Hobby-sakura": ("no_candidate",
                     "공식 제품 목록에 캐릭터+버전이 맞는 제품 없음(스케일/디럭스 구분 필요)",
                     "https://hobby-sakura.com/products/"),
    "Design COCO": ("no_candidate",
                    "COCO Store 공식 목록에 캐릭터+버전이 맞는 제품 없음(판매 종료 후 삭제 추정)",
                    "https://coco-store.jp/collections/all"),
    "Myethos": ("no_candidate",
                "Myethos Japan 공식 스토어 목록에 캐릭터+버전이 맞는 제품 없음",
                "https://myethos.jp/"),
    "미토스": ("no_candidate",
              "Myethos Japan 공식 스토어 목록에 캐릭터+버전이 맞는 제품 없음",
              "https://myethos.jp/"),
    "AMAKUNI": ("no_candidate",
                "AMAKUNI 공식 목록에 캐릭터+버전이 맞는 제품 없음",
                "https://amakuni.info/"),
    "MEGA HOUSE": ("no_candidate",
                   "메가하우스 공식 목록에 캐릭터+버전이 맞는 제품 없음",
                   "https://www.megahobby.jp/products/"),
    "KADOKAWA": ("no_candidate",
                 "kdcolle 공식 목록에 캐릭터+버전이 맞는 제품 없음",
                 "https://kdcolle.kadokawa.co.jp/product/"),
    "eStream": ("no_candidate",
                "渋谷スクランブル 공식 EC 목록에 캐릭터+버전이 맞는 제품 없음",
                "https://ec.shibuya-scramble-figure.com/"),
    "ALPAMAX": ("no_candidate",
                "알파맥스 공식 목록에 캐릭터+버전이 맞는 제품 없음",
                "https://alphamax.jp/"),
}
DEFAULT_REASON = ("no_official_product_page",
                  "공식 정적 제품 페이지를 확인하지 못함. 이번 배치에서는 리테일러 대체를 하지 않음",
                  None)

VERDICT_PRIORITY = {"staged": 0, "review": 1, "blocked": 2,
                    "fetch_fail": 3, "no_candidate": 4}


def phase_finalize(client=None):
    started = time.time()
    _, prev_staged, rem = remaining_items()
    staged_records = load_jsonl(STAGING_PATH)
    staged_by_uid = {r["uid"]: r for r in staged_records}
    parts = load_parts()
    decisions = {}
    for uid_s, d in parts["decisions"].items():
        uid = int(uid_s)
        old = decisions.get(uid)
        if old is None or VERDICT_PRIORITY.get(d["verdict"], 9) < \
                VERDICT_PRIORITY.get(old["verdict"], 9):
            decisions[uid] = d
    final = []
    for item in rem:
        uid = item["uid"]
        base = {"uid": uid, "manufacturer": item.get("manufacturer"),
                "position": item.get("position"),
                "series": item.get("series"),
                "english_name": item.get("english_name"),
                "character": item.get("character"),
                "db_height_mm": item.get("scale")}
        if uid in staged_by_uid:
            rec = staged_by_uid[uid]
            final.append({**base, "verdict": "staged",
                          "source": rec["match"].get("index_source"),
                          "source_url": rec["source_url"],
                          "official_title": rec["extracted"].get("title"),
                          "photos": len(rec["images"]),
                          "confidence": rec["match"].get("confidence"),
                          "flags": rec["flags"],
                          "reason": "캐릭터+시리즈+라인/버전 일치, 공식 페이지 검증 통과"})
            continue
        d = decisions.get(uid)
        if item.get("manufacturer") == "Kotobukiya":
            d = None  # 403 차단 유지, 후보가 있어도 시도하지 않음
        if d and d["verdict"] in ("review", "blocked"):
            final.append({**base, **{k: d[k] for k in
                                     ("verdict", "source", "reason",
                                      "candidates") if k in d}})
            continue
        verdict, reason, candidate_url = LONGTAIL_REASONS.get(
            item.get("manufacturer"), DEFAULT_REASON)
        entry = {**base, "verdict": verdict, "reason": reason}
        if d and d.get("candidates"):
            entry["candidates"] = d["candidates"]
            entry["source"] = d.get("source")
        if candidate_url:
            entry["candidate_url_memo"] = candidate_url
        final.append(entry)
    verdicts = collections.Counter(d["verdict"] for d in final)
    by_mfr = {}
    for d in final:
        by_mfr.setdefault(d["manufacturer"], collections.Counter())
        by_mfr[d["manufacturer"]][d["verdict"]] += 1
    matching = {
        "batch": BATCH, "ran_at": now_iso(),
        "scope": "batch1~4 미스테이징 + 제조사 GOODSMILE 제외 전수",
        "targets": len(rem), "verdicts": dict(verdicts),
        "by_manufacturer": {k: dict(v) for k, v in sorted(by_mfr.items())},
        "sources": parts.get("sources", {}),
        "decisions": final,
    }
    MATCH_PATH.write_text(json.dumps(matching, ensure_ascii=False, indent=1),
                          encoding="utf-8")
    photos_ge3 = sum(1 for r in staged_records if len(r["images"]) >= 3)
    summary = {
        "batch": BATCH, "ran_at": now_iso(),
        "elapsed_sec": round(time.time() - started, 1),
        "targets_other_makers": len(rem),
        "staged_new": len(staged_records),
        "photos_ge_3": photos_ge3,
        "photos_lt_3": len(staged_records) - photos_ge3,
        "cumulative_staged": len(prev_staged) + len(staged_records),
        "cumulative_total": 2750,
        "verdicts": dict(verdicts),
        "by_manufacturer": {k: dict(v) for k, v in sorted(by_mfr.items())},
        "confidence": dict(collections.Counter(
            r["match"].get("confidence") for r in staged_records)),
        "flag_counts": dict(collections.Counter(
            fl for r in staged_records for fl in r["flags"])),
        "sources": parts.get("sources", {}),
        "published": 0,
        "note": "로컬 스테이징만. 시트/저장소/공유 corrections·review_list/"
                "preview/교체 zip 수정 없음. 사진 URL+출처만.",
    }
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=1),
                            encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items()
                      if k not in ("by_manufacturer", "sources")},
                     ensure_ascii=False, indent=1))
    return summary


for _sec in ("versions", "lines"):
    for _k, _v in JP_DICTIONARY[_sec].items():
        if _k not in _v:
            _v.append(_k)


def phase_dict():
    DICT_PATH.write_text(json.dumps(JP_DICTIONARY, ensure_ascii=False,
                                    indent=1), encoding="utf-8")
    print(f"일본어 사전 -> {DICT_PATH.name}: " +
          ", ".join(f"{k} {len(v)}" for k, v in JP_DICTIONARY.items()
                    if isinstance(v, dict)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", default="all")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--interval", type=float, default=3.0)
    args = ap.parse_args()
    config = json.loads((ROOT / "config" / "collectors.json")
                        .read_text(encoding="utf-8"))
    client = HttpClient(config["user_agent"], min_interval=args.interval)
    phases = {
        "dict": lambda: phase_dict(),
        "gs": lambda: phase_gs(client, args.limit),
        "furyu": lambda: phase_furyu(client),
        "hobby": lambda: phase_hobby(client),
        "coco": lambda: phase_coco(client),
        "apex": lambda: phase_apex(client),
        "alter": lambda: phase_alter(client),
        "medicos": lambda: phase_medicos(client),
        "taito": lambda: phase_taito(client),
        "shops": lambda: phase_shops(client),
        "finalize": lambda: phase_finalize(client),
    }
    if args.phase == "all":
        for name in ("dict", "gs", "furyu", "hobby", "coco", "apex",
                     "alter", "medicos", "taito", "shops", "finalize"):
            phases[name]()
    else:
        phases[args.phase]()


if __name__ == "__main__":
    main()
