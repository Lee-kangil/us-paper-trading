# -*- coding: utf-8 -*-
"""GEM — Antonacci Global Equity Momentum (단순형).

매월 첫 미국 거래일 종가 기준 12개월 총수익률로 SPY와 AGG 중 하나를 100% 보유한다.
"""
import pandas as pd

from indicators import momentum_months
from ._common import monthly_due

NAME = "gem"
TITLE = "GEM (Antonacci 단순형) — SPY / AGG 12개월 모멘텀"
SYMBOLS = ("SPY", "AGG")


def decide(hist, asof, ctx):
    if not monthly_due(ctx, asof):
        return None
    if "SPY" not in hist.columns or "AGG" not in hist.columns:
        return None
    r_spy = momentum_months(hist["SPY"], asof, 12)
    r_agg = momentum_months(hist["AGG"], asof, 12)
    if r_spy is None or r_agg is None:
        return None
    pick = "SPY" if r_spy > r_agg else "AGG"
    return {
        "targets": {pick: 1.0},
        "signal": {
            "SPY_12m": round(r_spy, 4),
            "AGG_12m": round(r_agg, 4),
            "pick": pick,
        },
    }
