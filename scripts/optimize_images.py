#!/usr/bin/env python3
"""이미지 썸네일+WebP 변환 표본 측정 / 전체 변환.

기본은 표본 100장 측정만 한다. 전체 변환은 --all 을 명시할 때만.
원본은 절대 지우거나 덮어쓰지 않는다.
"""
import argparse, json, time
from multiprocessing import Pool
from pathlib import Path
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT.parent / "extracted" / "figure-DB-main" / "images"

def convert_one(src: Path, out_dir: Path):
    # 재개 지원: 두 산출물이 모두 있고 원본보다 새로우면 건너뛴다
    dsts = [out_dir / name / (src.stem + ".webp") for name in ("thumb", "full")]
    if all(d.exists() and d.stat().st_size > 0 and d.stat().st_mtime >= src.stat().st_mtime for d in dsts):
        return {"thumb": dsts[0].stat().st_size, "full": dsts[1].stat().st_size, "skipped": True}
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        results = {}
        for name, max_px, quality in [("thumb", 400, 80), ("full", 1200, 82)]:
            thumb = im.copy()
            thumb.thumbnail((max_px, max_px), Image.LANCZOS)
            dst = out_dir / name / (src.stem + ".webp")
            dst.parent.mkdir(parents=True, exist_ok=True)
            thumb.save(dst, "WEBP", quality=quality, method=2)
            results[name] = dst.stat().st_size
        return results

def work(arg):
    p, out_dir = Path(arg[0]), Path(arg[1])
    try:
        r = convert_one(p, out_dir)
        return (p.stat().st_size, r["thumb"], r["full"], None, bool(r.get("skipped")))
    except Exception as e:
        return (0, 0, 0, {"file": p.name, "error": str(e)[:200]}, False)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=100)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "image_sample"))
    ap.add_argument("--jobs", type=int, default=1)
    args = ap.parse_args()
    files = sorted([p for p in SRC.iterdir() if p.suffix.lower() in (".jpg", ".jpeg")],
                   key=lambda p: p.name)
    total_bytes = sum(p.stat().st_size for p in files)
    if args.all:
        chosen = files
    else:
        step = max(1, len(files) // args.sample)
        chosen = files[::step][:args.sample]
    out_dir = Path(args.out)
    orig = thumb_b = full_b = 0
    failed = []
    t0 = time.time()
    tasks = [(str(p), str(out_dir)) for p in chosen]
    if args.jobs > 1:
        with Pool(args.jobs) as pool:
            results = []
            for i, r in enumerate(pool.imap_unordered(work, tasks, chunksize=20), 1):
                results.append(r)
                if i % 500 == 0 or i == len(tasks):
                    print(f"progress {i}/{len(tasks)}", flush=True)
    else:
        results = [work(t) for t in tasks]
    skipped = 0
    for o, t, f, err, was_skipped in results:
        orig += o; thumb_b += t; full_b += f; skipped += int(was_skipped)
        if err: failed.append(err)
    elapsed = time.time() - t0
    n = len(chosen) - len(failed)
    report = {
        "mode": "all" if args.all else f"sample-{args.sample}",
        "source_files": len(files), "source_total_bytes": total_bytes,
        "converted": n, "skipped_existing": skipped, "failed": failed,
        "sample_original_bytes": orig, "sample_thumb_bytes": thumb_b, "sample_full_bytes": full_b,
        "thumb_ratio": round(thumb_b / orig, 4) if orig else None,
        "full_ratio": round(full_b / orig, 4) if orig else None,
        "estimated_all_thumb_bytes": int(total_bytes * thumb_b / orig) if orig else None,
        "estimated_all_full_bytes": int(total_bytes * full_b / orig) if orig else None,
        "elapsed_seconds": round(elapsed, 2),
        "estimated_all_seconds": round(elapsed / n * len(files), 1) if n else None,
        "settings": {"thumb": "max 400px, WebP q80", "full": "max 1200px, WebP q82"},
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))

if __name__ == "__main__":
    main()
