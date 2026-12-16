#!/usr/bin/env python3
"""샐러맨더 앱 아이콘·플레이스토어 그래픽 생성.

텍스트 로고 기반(마스코트 금지, docs/rebrand_salamander.md).
V&A 아카이브 테마 색상: 종이 #F3EFE6, 잉크 #1B1710, 주홍 #B93A1F.
산출물:
  assets/icons/icon-192.png, icon-512.png, icon-maskable-512.png,
  assets/icons/apple-touch-icon.png(180), favicon.png(64)
  playstore/icon-512.png, feature-graphic.png(1024x500),
  playstore/screenshot-1..4.png(1080x1920, 실제 소장품 사진 사용)
"""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
PAPER = (243, 239, 230)
SURFACE = (251, 249, 243)
INK = (27, 23, 16)
INK2 = (74, 68, 56)
MUTED = (122, 114, 97)
LINE = (217, 209, 190)
ACCENT = (185, 58, 31)
SERIF = "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc"
SANS = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
SANS_R = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"


def font(path, size):
    return ImageFont.truetype(path, size)


def text_w(draw, s, f, tracking=0):
    return sum(draw.textlength(ch, font=f) + tracking for ch in s) - tracking


def draw_tracked(draw, xy, s, f, fill, tracking=0, anchor_top=True):
    x, y = xy
    for ch in s:
        draw.text((x, y), ch, font=f, fill=fill)
        x += draw.textlength(ch, font=f) + tracking
    return x


def icon_master(maskable=False):
    """1024 마스터. maskable은 안전 영역(중앙 80%) 안에 내용을 넣는다."""
    S = 1024
    img = Image.new("RGB", (S, S), PAPER)
    d = ImageDraw.Draw(img)
    inset = 150 if maskable else 72
    # 아카이브 액자: 이중 테두리
    d.rectangle([inset, inset, S - inset, S - inset], outline=INK, width=14)
    d.rectangle([inset + 34, inset + 34, S - inset - 34, S - inset - 34],
                outline=INK, width=4)
    # 텍스트 로고 2x2
    f = font(SERIF, 285 if maskable else 315)
    lines = ["샐러", "맨더"]
    lh = 345 if maskable else 375
    total_h = lh * 2
    y = (S - total_h) // 2 - 46
    for line in lines:
        w = text_w(d, line, f, tracking=6)
        draw_tracked(d, ((S - w) // 2, y), line, f, INK, tracking=6)
        y += lh
    # 주홍 점 (topbar의 ● 모티프)
    r = 26
    cx, cy = S // 2, y + 34
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=ACCENT)
    return img


def save_resized(img, path, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    img.resize((size, size), Image.LANCZOS).save(path)
    print("wrote", path.relative_to(ROOT), size)


def thumb_path(item):
    imgs = item.get("available_images") or []
    if not imgs:
        return None
    p = ROOT / "optimized_images" / "full" / (Path(imgs[0]).stem + ".webp")
    return p if p.exists() else None


def cover(img, w, h):
    """중앙 크롭으로 w x h 채우기."""
    scale = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * scale), round(img.height * scale)),
                     Image.LANCZOS)
    x = (img.width - w) // 2
    y = (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def pick_items(items, uids):
    by = {it["uid"]: it for it in items}
    out = []
    for u in uids:
        it = by.get(u)
        if it and thumb_path(it):
            out.append(it)
    return out


def feature_graphic(items):
    W, H = 1024, 500
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W - 1, H - 1], outline=INK, width=6)
    # 오른쪽 사진 3장
    picks = pick_items(items, [651, 485, 1347])[:3]
    pw = 148
    x = W - pw * 3 - 56
    for it in picks:
        ph = Image.open(thumb_path(it)).convert("RGB")
        img.paste(cover(ph, pw, H - 96), (x, 48))
        d.rectangle([x, 48, x + pw, H - 48], outline=LINE, width=2)
        x += pw + 14
    d = ImageDraw.Draw(img)
    draw_tracked(d, (56, 84), "SALAMANDER ● FIGURE ARCHIVE",
                 font(SANS, 19), ACCENT, tracking=3)
    d.text((52, 128), "샐러맨더", font=font(SERIF, 104), fill=INK)
    d.text((56, 262), "피규어 아카이브", font=font(SERIF, 44), fill=INK2)
    d.text((56, 340), "넨도로이드·피그마·스케일 2,772점의\n제조사·발매일·기록가 도감",
           font=font(SANS_R, 25), fill=MUTED, spacing=10)
    out = ROOT / "playstore" / "feature-graphic.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    print("wrote", out.relative_to(ROOT))


def header(d, W, title, sub):
    d.rectangle([0, 0, W, 92], fill=INK)
    draw_tracked(d, (48, 32), "SALAMANDER ● FIGURE ARCHIVE",
                 font(SANS, 26), PAPER, tracking=3)
    d.text((48, 132), title, font=font(SERIF, 76), fill=INK)
    if sub:
        d.text((50, 232), sub, font=font(SANS_R, 32), fill=MUTED)


def card(img, d, it, x, y, w):
    ph_h = int(w * 1.08)
    ph = Image.open(thumb_path(it)).convert("RGB")
    img.paste(cover(ph, w, ph_h), (x, y))
    d.rectangle([x, y, x + w, y + ph_h], outline=LINE, width=2)
    name = it.get("display_name") or it.get("character") or ""
    # 두 줄까지, 넘치면 말줄임
    f = font(SANS, 30)
    lines, cur = [], ""
    for word in name.split():
        trial = (cur + " " + word).strip()
        if d.textlength(trial, font=f) > w - 4 and cur:
            lines.append(cur)
            cur = word
            if len(lines) == 2:
                break
        else:
            cur = trial
    else:
        if cur:
            lines.append(cur)
    if len(lines) == 2 and len(" ".join(lines)) < len(name):
        lines[1] = lines[1][:-1] + "…"
    ty = y + ph_h + 16
    for ln in lines[:2]:
        d.text((x, ty), ln, font=f, fill=INK)
        ty += 40
    meta = " · ".join(v for v in [it.get("manufacturer"), it.get("series")] if v)
    d.text((x, ty + 2), meta[:26], font=font(SANS_R, 26), fill=MUTED)
    price = it.get("original_price")
    if price:
        d.text((x, ty + 42), f"기록가 {price:,}원", font=font(SANS, 28), fill=ACCENT)
    return ph_h + 16 + 40 * min(len(lines), 2) + 84


def screenshot_grid(items, uids, title, sub, fname):
    W, H = 1080, 1920
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    header(d, W, title, sub)
    picks = pick_items(items, uids)
    col_w, gap, x0, y = 472, 40, 48, 330
    heights = [y, y]
    for i, it in enumerate(picks[:6]):
        col = i % 2
        x = x0 + col * (col_w + gap)
        heights[col] += card(img, d, it, x, heights[col], col_w) + 36
    out = ROOT / "playstore" / fname
    img.save(out)
    print("wrote", out.relative_to(ROOT))


def screenshot_detail(items):
    W, H = 1080, 1920
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    header(d, W, "소장품 기록", "제원·발매일·기록가·가격 변동 그래프")
    it = pick_items(items, [651, 1401, 485])[0]
    ph = Image.open(thumb_path(it)).convert("RGB")
    img.paste(cover(ph, W - 96, 900), (48, 330))
    d.rectangle([48, 330, W - 48, 1230], outline=LINE, width=2)
    name = it.get("display_name") or it.get("character") or ""
    d.text((48, 1270), name[:24], font=font(SERIF, 54), fill=INK)
    rows = [("제조사", it.get("manufacturer")), ("시리즈", it.get("series")),
            ("발매일", it.get("release_date")),
            ("기록가", f"{it['original_price']:,}원" if it.get("original_price") else None)]
    y = 1380
    for k, v in rows:
        if not v:
            continue
        d.line([48, y - 14, W - 48, y - 14], fill=LINE, width=2)
        d.text((48, y), k, font=font(SANS, 32), fill=MUTED)
        d.text((300, y), str(v)[:26], font=font(SANS, 34), fill=INK)
        y += 84
    d.line([48, y - 14, W - 48, y - 14], fill=LINE, width=2)
    draw_tracked(d, (48, y + 26), "사진 출처 · PHOTO CREDIT — 제조사 공식 제품 사진",
                 font(SANS_R, 26), MUTED, tracking=1)
    out = ROOT / "playstore" / "screenshot-2.png"
    img.save(out)
    print("wrote", out.relative_to(ROOT))


def main():
    icons = ROOT / "assets" / "icons"
    any_icon = icon_master(maskable=False)
    mask_icon = icon_master(maskable=True)
    save_resized(any_icon, icons / "icon-192.png", 192)
    save_resized(any_icon, icons / "icon-512.png", 512)
    save_resized(mask_icon, icons / "icon-maskable-512.png", 512)
    save_resized(any_icon, icons / "apple-touch-icon.png", 180)
    save_resized(any_icon, icons / "favicon.png", 64)
    save_resized(any_icon, ROOT / "playstore" / "icon-512.png", 512)

    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    feature_graphic(items)
    screenshot_grid(items, [651, 485, 1347, 1512, 2174, 2339], "소장품 도감",
                    "넨도로이드·피그마·스케일 2,772점", "screenshot-1.png")
    screenshot_detail(items)
    screenshot_grid(items, [210, 981, 1843, 2009, 2504, 1146], "오늘 발표된 피규어",
                    "제조사 발표 정보를 매일 수집해 등록합니다", "screenshot-3.png")
    screenshot_grid(items, [1401, 2174, 1512, 2339, 485, 651], "이름으로 찾기",
                    "짧은 이름으로 검색해도 풀 이름으로 연결됩니다", "screenshot-4.png")


if __name__ == "__main__":
    main()
