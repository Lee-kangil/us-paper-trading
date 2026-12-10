# -*- coding: utf-8 -*-
"""S&P500 전 종목 시세 수집(재개 가능). 실행: azure

    python scripts/fetch_universe.py --start 0 --count 200

이미 받은 종목은 data/cache/raw 에 있어 건너뛴다.
"""
import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import data as D          # noqa: E402
from universe import sp500_symbols  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--count", type=int, default=200)
    ap.add_argument("--start-date", default="2014-01-01")
    ap.add_argument("--refresh", action="store_true", help="이미 받은 종목도 다시 받는다")
    args = ap.parse_args()
    syms = sp500_symbols()[args.start:args.start + args.count]
    t0 = time.time()
    ok = fail = skip = 0
    for i, s in enumerate(syms, 1):
        if not args.refresh and D.read_raw(s) is not None:
            skip += 1
            continue
        ser = D.fetch_series(s, start=args.start_date, use_raw=False)
        if ser is None or not len(ser):
            fail += 1
            print(f"  FAIL {s}")
        else:
            ok += 1
        if i % 25 == 0:
            print(f"  {i}/{len(syms)} ok={ok} fail={fail} skip={skip} {time.time()-t0:.0f}s")
    print(f"완료: ok={ok} fail={fail} skip={skip} ({time.time()-t0:.0f}s)")


if __name__ == "__main__":
    main()
