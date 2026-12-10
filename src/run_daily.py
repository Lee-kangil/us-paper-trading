# -*- coding: utf-8 -*-
"""하루 1회 실행: 데이터 갱신 → 전략 step → 상태·로그 저장 → 리포트.

사용:
    python src/run_daily.py            # 최신 확정 세션으로 갱신(멱등)
    python src/run_daily.py --force    # 이미 처리한 날이어도 리포트만 다시 만든다
    python src/run_daily.py --asof 2026-12-09   # 특정 세션까지 수동 전진(검증용)
"""
import argparse
import csv
import json
import os
import sys
from datetime import datetime, time
from zoneinfo import ZoneInfo

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import data as D            # noqa: E402
import engine as E          # noqa: E402
import report as R          # noqa: E402
import strategies as S      # noqa: E402
from universe import sp500_symbols  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_PATH = os.path.join(ROOT, "state", "paper_state.json")
TRADE_LOG = os.path.join(ROOT, "log", "trades.csv")
EQUITY_LOG = os.path.join(ROOT, "log", "equity.csv")
META_KEY = "_meta"
UNIVERSE_COLS = None


def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    st = {s.NAME: E.new_state(s.NAME, s.TITLE) for s in S.STRATEGIES}
    st[META_KEY] = {"universe_refresh_month": None}
    return st


def save_state(st):
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_PATH)


def append_csv(path, rows, fields):
    if not rows:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        if new:
            w.writeheader()
        for r in rows:
            w.writerow(r)


def build_and_publish(skip_report=False):
    """리포트 생성 → gh-pages 발행(Actions에서만)."""
    if skip_report:
        return
    R.main()
    try:
        import publish_pages
        publish_pages.main()
    except Exception as e:  # noqa: BLE001 - 발행 실패가 거래 기록을 막지 않게
        print(f"::warning::Pages 발행 생략 ({e})")


def bar_is_final(asof):
    """asof 세션이 확정됐는지 — 미국 장 마감(16:00 ET) + 20분 이후면 확정."""
    et = datetime.now(ZoneInfo("America/New_York"))
    if pd.Timestamp(asof).date() == et.date() and et.time() < time(16, 20):
        return False
    return True


def universe_in_cache(cache):
    try:
        uni = sp500_symbols()
    except FileNotFoundError:
        return False, []
    have = [s for s in uni if s in cache.columns and cache[s].notna().sum() > 60]
    return (len(have) >= 0.9 * len(uni)), uni


def needs_universe_refresh(meta, asof):
    return meta.get("universe_refresh_month") != pd.Timestamp(asof).strftime("%Y-%m")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asof", default=None)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--skip-report", action="store_true")
    args = ap.parse_args()

    st = load_state()
    meta = st.setdefault(META_KEY, {})

    # 1) 필요한 종목: 정액 전략 자산 + 현재 보유 + 환율
    holdings = set()
    for name, s in st.items():
        if name == META_KEY:
            continue
        holdings.update((s.get("positions") or {}).keys())
    etfs = S.all_symbols()
    base_syms = list(dict.fromkeys(list(etfs) + sorted(holdings)))
    print(f"[1] 기준 자산 {len(base_syms)}개 + USD/KRW 갱신")
    D.update_cache("fx", ["KRW=X"], start="2014-01-01")
    prices = D.update_cache("prices", base_syms, start="2014-01-01")
    fx = D.load_cache("fx")

    # 캐시 결손 가드: 신호 계산에 필요한 만큼(약 260거래일)이 없으면 전 구간 재수집
    if "SPY" in prices.columns and prices["SPY"].notna().sum() < 300:
        print(f"::warning::가격 캐시 결손(SPY {prices['SPY'].notna().sum()}행) — 전 구간 재수집")
        prices = D.update_cache("prices", base_syms, start="2014-01-01", full=True)

    if "SPY" not in prices.columns or prices["SPY"].dropna().empty:
        print("::error::SPY 시세 없음 — 상태를 건드리지 않고 종료")
        return 1
    asof = pd.Timestamp(args.asof) if args.asof else prices["SPY"].dropna().index.max()

    # 2) 확정 세션 가드
    if not args.asof and not bar_is_final(asof):
        print(f"    최신 봉 {asof.date()}는 아직 장중 값 — 이번 실행은 건너뛴다")
        build_and_publish(args.skip_report)
        return 0

    # 3) 멱등 가드
    done = [s.get("last_date") for n, s in st.items() if n != META_KEY]
    if done and all(d and pd.Timestamp(d) >= asof for d in done) and not args.force:
        print(f"    {asof.date()} 이미 처리됨 — 건너뛴다")
        build_and_publish(args.skip_report)
        return 0

    # 4) 저변동성 유니버스: 달이 바뀌었거나 캐시에 없으면 전체 재수집
    ok, uni = universe_in_cache(prices)
    if needs_universe_refresh(meta, asof) or not ok:
        print(f"[2] S&P500 유니버스 {len(uni)}종목 시세 갱신(월 1회)")
        prices = D.update_cache("prices", base_syms + uni, start="2014-01-01", full=True)
        meta["universe_refresh_month"] = asof.strftime("%Y-%m")
    else:
        print(f"[2] 유니버스 캐시 사용 ({meta.get('universe_refresh_month')} 갱신)")

    # 5) 전략별 전진
    cost = E.CostModel()
    all_fills, equity_rows = [], []
    for s in S.STRATEGIES:
        state = st.get(s.NAME) or E.new_state(s.NAME, s.TITLE)
        st[s.NAME] = state
        if state.get("last_date") and pd.Timestamp(state["last_date"]) >= asof:
            print(f"   [{s.NAME}] {asof.date()} 이미 처리 — 건너뜀")
            continue
        out = E.step(state, s, prices, fx, asof, cost)
        print(f"   [{s.NAME}] {out['date']} 평가 {out['equity_krw']:,.0f}원 "
              f"체결 {len(out['fills'])}건 현금 {out['cash_krw']:,.0f}원")
        all_fills += out["fills"]
        equity_rows.append({"date": out["date"], "strategy": s.NAME,
                            "equity_krw": round(out["equity_krw"], 0),
                            "cash_krw": round(out["cash_krw"], 0),
                            "n_positions": len(state["positions"])})

    meta["last_run"] = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M:%S KST")
    meta["last_asof"] = asof.date().isoformat()
    save_state(st)
    append_csv(TRADE_LOG, all_fills,
               ["date", "strategy", "symbol", "side", "shares", "price_usd", "fx", "amount_krw", "fee_krw"])
    append_csv(EQUITY_LOG, equity_rows,
               ["date", "strategy", "equity_krw", "cash_krw", "n_positions"])
    if all_fills:
        print(f"[3] 체결 {len(all_fills)}건 기록 → log/trades.csv")

    build_and_publish(args.skip_report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
