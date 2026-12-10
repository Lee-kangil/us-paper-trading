# -*- coding: utf-8 -*-
"""자체 엔진 백테스트 (2015-01-01 ~ 최신 확정 세션).

라이브와 같은 코드(engine.step)로 과거를 돌린다. 비용 가정도 라이브와 같다.
실행: python backtest/run_backtest.py [--start 2015-01-01] [--end YYYY-MM-DD]
"""
import argparse
import csv
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import data as D            # noqa: E402
import engine as E          # noqa: E402
import strategies as S      # noqa: E402
from universe import sp500_symbols  # noqa: E402

OUT = os.path.join(ROOT, "backtest")


# ------------------------------------------------------------ 벤치마크


class BuyHold:
    NAME = "spy_bh"
    TITLE = "SPY Buy & Hold"
    SYMBOLS = ("SPY",)

    def __init__(self):
        self.done = False

    def decide(self, hist, asof, ctx):
        if self.done:
            return None
        self.done = True
        return {"targets": {"SPY": 1.0}, "signal": {"pick": "SPY"}}


class SixtyForty:
    NAME = "p6040"
    TITLE = "60/40 SPY/AGG (월 리밸런싱)"
    SYMBOLS = ("SPY", "AGG")

    def decide(self, hist, asof, ctx):
        if ctx.get("last_rebal_month") == pd.Timestamp(asof).strftime("%Y-%m"):
            return None
        return {"targets": {"SPY": 0.6, "AGG": 0.4}, "signal": {"pick": "60/40"}}


# ------------------------------------------------------------ 지표


def metrics(hist, capital):
    if not hist:
        return {}
    df = pd.DataFrame(hist)
    df["date"] = pd.to_datetime(df["date"])
    df = df.drop_duplicates("date").set_index("date").sort_index()
    eq = df["equity_krw"].astype(float)
    ret = eq.pct_change().dropna()
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = (eq.iloc[-1] / capital) ** (1 / years) - 1 if years > 0 and eq.iloc[-1] > 0 else np.nan
    peak = eq.cummax()
    dd = eq / peak - 1
    sharpe = ret.mean() / ret.std(ddof=1) * np.sqrt(252) if len(ret) > 2 and ret.std(ddof=1) > 0 else np.nan
    vol = ret.std(ddof=1) * np.sqrt(252) if len(ret) > 2 else np.nan
    return {"start": eq.index[0].date().isoformat(), "end": eq.index[-1].date().isoformat(),
            "final_krw": float(eq.iloc[-1]), "total_return": float(eq.iloc[-1] / capital - 1),
            "cagr": float(cagr), "mdd": float(dd.min()), "sharpe": float(sharpe),
            "vol": float(vol), "days": len(eq), "curve": eq}


def yearly(eq):
    first = eq.iloc[0]
    out, prev = {}, first
    for idx, v in eq.resample("YE").last().items():
        out[idx.year] = v / prev - 1
        prev = v
    return out


# ------------------------------------------------------------ 실행


def run_one(strategy, panel, fx, days, capital=E.CAPITAL_KRW, cost=None):
    cost = cost or E.CostModel()
    st = E.new_state(strategy.NAME, strategy.TITLE, capital)
    fills = []
    for asof in days:
        out = E.step(st, strategy, panel, fx, asof, cost)
        fills += out["fills"]
    return st, fills


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2015-01-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    syms = list(dict.fromkeys(list(S.all_symbols()) + sp500_symbols()))
    # 환율은 캐시(최근 3년)가 아니라 raw 전 구간을 쓴다.
    fx = D.fetch_series("KRW=X", start="2013-12-01")
    if fx is None or len(fx) == 0:
        raise SystemExit("USD/KRW 데이터가 없습니다")
    panel = D.fetch_panel(syms, start="2013-12-01")   # raw 캐시에서 전 구간
    print(f"패널 {panel.shape} {panel.index.min().date()} ~ {panel.index.max().date()}")

    end = pd.Timestamp(args.end) if args.end else panel["SPY"].dropna().index.max()
    days = [d for d in panel.index
            if pd.Timestamp(args.start) <= pd.Timestamp(d) <= end]
    print(f"백테스트 구간 {days[0].date()} ~ {days[-1].date()} ({len(days)}거래일)")

    cost = E.CostModel()
    rows, curves, detail = [], {}, {}
    runs = [(s, s.NAME, "strategy") for s in S.STRATEGIES] + [
        (BuyHold(), "spy_bh", "bench"), (SixtyForty(), "p6040", "bench")]
    for strat, key, kind in runs:
        st, fills = run_one(strat, panel, fx, days, cost=cost)
        m = metrics(st["equity_history"], E.CAPITAL_KRW)
        eq = m["curve"]
        years = (eq.index[-1] - eq.index[0]).days / 365.25
        notional = sum(abs(float(f["amount_krw"])) for f in fills)
        turnover = notional / eq.mean() / years if years > 0 else np.nan
        m.update({"key": key, "kind": kind, "title": strat.TITLE, "trades": st["trades"],
                  "fill_count": len(fills), "turnover": float(turnover),
                  "final_positions": len(st["positions"])})
        curves[key] = eq
        detail[key] = {"state": {k: v for k, v in st.items() if k != "equity_history"},
                       "recent_fills": fills[-5:]}
        print(f"  {key:9s} CAGR {m['cagr']*100:6.2f}%  MDD {m['mdd']*100:7.2f}%  "
              f"Sharpe {m['sharpe']:5.2f}  거래 {len(fills):5d}건  회전 {turnover:5.2f}x/yr  "
              f"최종 {m['final_krw']:,.0f}원")
        rows.append({k: v for k, v in m.items() if k != "curve"})

    curve_df = pd.DataFrame({k: v.round(0) for k, v in curves.items()})
    curve_df.index.name = "date"
    curve_df.to_csv(os.path.join(args.out, "equity_curves.csv"), float_format="%.0f")

    yr = {k: yearly(v) for k, v in curves.items()}
    yrs = sorted({y for d in yr.values() for y in d})
    with open(os.path.join(args.out, "yearly_returns.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["year"] + list(yr.keys()))
        for y in yrs:
            w.writerow([y] + [f"{yr[k].get(y, float('nan'))*100:.2f}" for k in yr])

    with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    pd.DataFrame(rows).to_csv(os.path.join(args.out, "summary.csv"), index=False)
    with open(os.path.join(args.out, "last_state.json"), "w", encoding="utf-8") as f:
        json.dump(detail, f, ensure_ascii=False, indent=1, default=str)
    print("저장:", args.out)


if __name__ == "__main__":
    main()
