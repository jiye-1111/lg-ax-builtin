"""할인 시트를 받아 data/catalog/discounts.json으로 저장한다.

    uv run python scripts/import_benefits.py            # .env의 BENEFITS_SHEET_ID
    uv run python scripts/import_benefits.py --dir 폴더  # 미리 받아 둔 CSV(summary·master·catalog.csv)로

계산 규칙은 services/recommender/recommender/benefits.py. 받은 값은 손대지 않고 그대로 옮긴다.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "recommender"))
sys.path.insert(0, str(ROOT / "services" / "core"))

from core import config  # noqa: E402,F401  (.env 읽기)
from recommender.benefits import build_snapshot  # noqa: E402

TABS = {"summary": 0, "master": 803411990, "catalog": 1228917284}  # 요약_현황·혜택_마스터·상품_카탈로그


def _fetch(sheet_id: str, gid: int) -> list[dict]:
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"
    with urllib.request.urlopen(url, timeout=60) as r:
        return list(csv.DictReader(io.StringIO(r.read().decode("utf-8"))))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", help="summary.csv·master.csv·catalog.csv가 있는 폴더")
    ap.add_argument("--out", default=str(ROOT / "data" / "catalog" / "discounts.json"))
    a = ap.parse_args()
    if a.dir:
        rows = {k: list(csv.DictReader(open(Path(a.dir) / f"{k}.csv", encoding="utf-8"))) for k in TABS}
    else:
        sid = os.environ.get("BENEFITS_SHEET_ID", "").strip()
        if not sid:
            print("BENEFITS_SHEET_ID가 .env에 없어요", file=sys.stderr)
            return 1
        rows = {k: _fetch(sid, g) for k, g in TABS.items()}
    products = json.loads((ROOT / "data" / "catalog" / "products.json").read_text(encoding="utf-8"))["products"]
    ours = {p["sku"] for p in products if not p.get("demo_only")}
    snap = build_snapshot(rows["summary"], rows["master"], rows["catalog"], ours)
    if snap["snapshot"]["status"] != "ok":
        print(f"시트 수집 상태가 ok가 아니에요({snap['snapshot']['status']}). 저장하지 않았어요", file=sys.stderr)
        return 1
    Path(a.out).write_text(json.dumps(snap, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"쿠폰 {len(snap['discounts'])}개 · 카드 할인 {len(snap['card']['items'])}개 · 기준 {snap['snapshot']['checked_at']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
