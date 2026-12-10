# -*- coding: utf-8 -*-
"""저변동성 20 — S&P500 구성종목 중 최근 60거래일 일수익률 표준편차가 낮은 20개.

매월 첫 거래일 리밸런싱. 종목당 동등가중(초기자금 기준 100만 원), 개별 손절 없음.
생존편향: 오늘의 구성종목으로 과거를 평가한다(README 한계 참고).
"""
import pandas as pd

from indicators import stdev_returns
from universe import sp500_symbols
from ._common import monthly_due

NAME = "lowvol20"
TITLE = "저변동성 20 — S&P500 저변동 상위 20 동등가중"
TOP_N = 20
SYMBOLS = ()  # 유니버스는 data/sp500.csv

_uni = None


def universe():
    global _uni
    if _uni is None:
        _uni = sp500_symbols()
    return _uni


def rank(hist, asof):
    """(종목, 60일 변동성) 리스트를 변동성 오름차순으로. 데이터 부족 종목은 제외."""
    out = []
    for sym in universe():
        if sym not in hist.columns:
            continue
        px = hist[sym].loc[:asof]
        sd = stdev_returns(px, 60, 60)
        if sd is None or pd.isna(sd):
            continue
        out.append((sym, float(sd)))
    out.sort(key=lambda x: x[1])
    return out


def decide(hist, asof, ctx):
    if not monthly_due(ctx, asof):
        return None
    ranked = rank(hist, asof)
    if len(ranked) < TOP_N:
        return None
    picks = ranked[:TOP_N]
    w = 1.0 / TOP_N
    return {
        "targets": {s: w for s, _ in picks},
        "signal": {
            "n_universe": len(ranked),
            "picks": [{"symbol": s, "vol60": round(v, 5)} for s, v in picks],
        },
    }
