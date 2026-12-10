# -*- coding: utf-8 -*-
"""초기 상태 생성 — 캐시의 마지막 확정 세션에서 전략당 현금 2,000만 원으로 시작.

실행: python scripts/init_state.py [--asof YYYY-MM-DD] [--reset]
"""
import argparse
import json
import os
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import data as D        # noqa: E402
import engine as E      # noqa: E402
import strategies as S  # noqa: E402

STATE_PATH = os.path.join(ROOT, "state", "paper_state.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asof", default=None)
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()
    if os.path.exists(STATE_PATH) and not args.reset:
        raise SystemExit("state/paper_state.json 이 이미 있습니다 (--reset 으로 덮어쓰기)")

    prices = D.load_cache("prices")
    if prices.empty or "SPY" not in prices.columns:
        raise SystemExit("data/cache/prices.csv 없음 — 먼저 run_daily.py 로 데이터를 받으세요")
    asof = pd.Timestamp(args.asof) if args.asof else prices["SPY"].dropna().index.max()
    asof = prices["SPY"].loc[:asof].dropna().index.max()

    st = {}
    for s in S.STRATEGIES:
        state = E.new_state(s.NAME, s.TITLE)
        state["last_date"] = asof.date().isoformat()
        state["equity_history"] = [{"date": asof.date().isoformat(),
                                    "equity_krw": float(E.CAPITAL_KRW)}]
        st[s.NAME] = state
    st["_meta"] = {"universe_refresh_month": None, "initialized_at": asof.date().isoformat()}
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    print(f"초기 상태 생성: 기준 {asof.date()} · 전략 4개 × {E.CAPITAL_KRW:,}원 현금")


if __name__ == "__main__":
    main()
