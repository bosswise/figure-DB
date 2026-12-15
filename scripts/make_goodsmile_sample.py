#!/usr/bin/env python3
"""굿스마일 소량 테스트 표본 후보 2건 생성 (2026-12-03 Nendoroid FUNS 공개 제품).

공식 사진을 복사하지 않는다. 출처 URL과 검수 경고만 스테이징에 기록한다.
기존 2,750행과 중복 검사를 거치고, 한국어 변환/가격/발매일은
검수 대기열에서 사람이 확인하도록 표시한다.
"""
import subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAGING = ROOT / "data" / "candidates_sample_goodsmile.jsonl"

CANDIDATES = [
    {
        "url": "https://akibabrief.com/news/nendoroid-kagamine-rin-len-nt-preorder/",
        "series": "카가미네 린",
        "character": "넨도로이드 3221 보컬로이드 카가미네린 NT",
        "english": "Nendoroid 3221 Kagamine Rin NT",
        "extra_warning": "공식 제품 페이지 URL은 굿스마일 어댑터가 확인할 것 (표본은 보도 기사 출처)",
    },
    {
        "url": "https://www.goodsmile.com/en/product/1143259/Nendoroid+Kagamine+Len+NT",
        "series": "카가미네 렌",
        "character": "넨도로이드 3222 보컬로이드 카가미네렌 NT",
        "english": "Nendoroid 3222 Kagamine Len NT",
        "extra_warning": "공식 이미지 URL은 굿스마일 어댑터가 출처와 함께 기록할 것",
    },
]

def main():
    STAGING.unlink(missing_ok=True)
    for c in CANDIDATES:
        cmd = [sys.executable, str(ROOT / "scripts" / "candidate_intake.py"),
               "--staging", str(STAGING), "--url", c["url"],
               "--manufacturer", "GOODSMILE", "--series", c["series"],
               "--character", c["character"], "--scale", "100",
               "--position", "Nendoroid", "--category", "Vocaloid",
               "--english-name", c["english"], "--search-keyword", c["character"],
               "--warning", f"한국어 제품명/시리즈 변환 검수 필요: 공식 Series는 Piapro Characters, 기존 DB 관례는 시리즈={c['series']}",
               "--warning", "가격 검수 필요: 공식가 7,800 JPY. DB 기록가는 원화 기준이라 환산/국내가 확인 전에는 비워 둠",
               "--warning", "발매일 검수 필요: 2027-06 예정(월 단위). 확정일 확인 전에는 비워 둠",
               "--warning", c["extra_warning"] + ". 이미지 복사/게시는 하지 않음"]
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    print(f"표본 후보 {len(CANDIDATES)}건 -> {STAGING}")

if __name__ == "__main__":
    main()
