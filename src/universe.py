# -*- coding: utf-8 -*-
"""저변동성 20 전략의 유니버스 — 현재 S&P500 구성종목 (data/sp500.csv).

주의: 오늘의 구성종목으로 과거를 평가하므로 생존편향이 있다(README 참고).
"""
import os

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SP500_CSV = os.path.join(ROOT, "data", "sp500.csv")


def to_yahoo(symbol):
    """위키 표기(BRK.B)를 야후 표기(BRK-B)로."""
    return symbol.replace(".", "-")


def load_sp500():
    if not os.path.exists(SP500_CSV):
        raise FileNotFoundError(f"S&P500 목록이 없습니다: {SP500_CSV} (scripts/fetch_sp500.py 실행)")
    df = pd.read_csv(SP500_CSV)
    df["yahoo"] = df["symbol"].map(to_yahoo)
    return df


def sp500_symbols():
    return load_sp500()["yahoo"].tolist()
