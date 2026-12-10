# -*- coding: utf-8 -*-
"""200일선 타이밍 — SPY 종가가 200일 SMA 위면 SPY 100%, 아래면 현금 100%.

매일 종가로 판단하고, 방향이 바뀔 때만 매매한다.
"""
import pandas as pd

from indicators import sma_asof

NAME = "trend200"
TITLE = "200일선 타이밍 — SPY vs 200일 SMA (위험 ON/OFF)"
SYMBOLS = ("SPY",)


def decide(hist, asof, ctx):
    if "SPY" not in hist.columns:
        return None
    px = hist["SPY"].loc[:asof].dropna()
    if len(px) < 200:
        return None
    s = sma_asof(px, asof, 200)
    if s is None:
        return None
    close = float(px.iloc[-1])
    signal = {
        "close": round(close, 2),
        "sma200": round(s, 2),
        "gap": round(close / s - 1.0, 4),
        "state": "위험 ON" if close > s else "위험 OFF",
    }
    if close > s:
        return {"targets": {"SPY": 1.0}, "signal": signal}
    return {"targets": {}, "signal": signal}
