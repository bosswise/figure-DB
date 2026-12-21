#!/usr/bin/env python3
"""공식 피규어 사진의 게시용 저해상도 썸네일(최대 400px)만 만든다.

- 입력: data/items.json(먼저 build.py 실행), data/candidates.jsonl
- 출력: optimized_images/thumb_external/uid-<uid>.webp,
        optimized_images/thumb_external/candidate-<candidate_id>.webp
- 원본/큰 파일은 저장하지 않는다. 다운로드한 바이트는 메모리에서 축소만 한다.
- rights_status=removed 항목은 만들지 않는다.
- 이미 있는 썸네일은 --force 없이는 다시 받지 않는다.
"""
import argparse
import io
import json
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "optimized_images" / "thumb_external"
MAX_PX = 400


def targets():
    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    for it in items:
        if (it.get("photo_credit") or {}).get("rights_status") == "removed":
            continue
        ext = it.get("external_images") or []
        if ext and not it.get("available_images"):
            yield f"uid-{it['uid']}", ext[0]
    cand_path = ROOT / "data" / "candidates.jsonl"
    if cand_path.exists():
        for line in cand_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            c = json.loads(line)
            if c.get("status") not in ("pending_review", "approved"):
                continue
            imgs = [i for i in (c.get("images") or []) if i.get("source_url")]
            if imgs and c.get("candidate_id"):
                yield f"candidate-{c['candidate_id']}", imgs[0]["source_url"]


def make_one(url, dst):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; SalamanderFigureArchive/1.0; +https://salamanderfigure.co.kr/report.html)",
        "Accept": "image/webp,image/png,image/jpeg"  # AVIF를 받으면 Pillow가 못 여는 환경이 있어 제외,
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(15_000_000)
    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, "white")
            bg.paste(im, mask=im.split()[-1])
            im = bg
        else:
            im = im.convert("RGB")
        im.thumbnail((MAX_PX, MAX_PX), Image.LANCZOS)
        dst.parent.mkdir(parents=True, exist_ok=True)
        im.save(dst, "WEBP", quality=78, method=6)
        return im.size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", default="", help="uid-123 또는 candidate-... 하나만")
    ap.add_argument("--delay", type=float, default=0.12)
    args = ap.parse_args()
    done, skipped, failed = [], [], []
    for name, url in targets():
        if args.only and name != args.only:
            continue
        dst = OUT / f"{name}.webp"
        if dst.exists() and not args.force:
            skipped.append(name)
            continue
        try:
            size = make_one(url, dst)
            done.append({"name": name, "size": size})
        except Exception as exc:  # 실패 항목은 빌드에서 placeholder + 공식 링크로 처리
            failed.append({"name": name, "error": f"{type(exc).__name__}: {exc}"[:240]})
        if args.delay:
            time.sleep(args.delay)
    print(json.dumps({"created": len(done), "skipped_existing": len(skipped),
                      "failed": failed}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
