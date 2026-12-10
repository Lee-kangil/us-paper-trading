# -*- coding: utf-8 -*-
"""GTAA — Faber 13 단순형 (10개 자산).

매월 첫 거래일 종가가 10개월 SMA 위인 자산만 동등가중, 하나도 없으면 AGG 100%.
"""
import pandas as pd

from indicators import sma_months_asof
from ._common import monthly_due

NAME = "gtaa"
TITLE = "GTAA (Faber 13 단순형) — 10개 자산 10개월 추세"
UNIVERSE = ("SPY", "IWM", "QQQ", "VGK", "EWJ", "VWO", "VNQ", "DBC", "GLD", "TLT")
SYMBOLS = UNIVERSE + ("AGG",)


def decide(hist, asof, ctx):
    if not monthly_due(ctx, asof):
        return None
    above, detail = [], {}
    for sym in UNIVERSE:
        if sym not in hist.columns:
            continue
        px = hist[sym]
        s = sma_months_asof(px, asof, 10)
        last = px.loc[:asof].dropna()
        if s is None or len(last) == 0:
            detail[sym] = None
            continue
        close = float(last.iloc[-1])
        detail[sym] = round(close / s - 1.0, 4)  # SMA 대비 괴리율
        if close > s:
            above.append(sym)
    if not above:
        return {"targets": {"AGG": 1.0}, "signal": {"above": [], "gap_vs_sma": detail, "pick": "AGG"}}
    w = 1.0 / len(above)
    return {
        "targets": {s: w for s in above},
        "signal": {"above": above, "gap_vs_sma": detail, "pick": f"{len(above)}개 동등가중"},
    }
