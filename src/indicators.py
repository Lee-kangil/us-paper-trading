# -*- coding: utf-8 -*-
"""지표 계산 — 미래참조 없는 순수 함수 모음."""
import pandas as pd


def sma(series, n):
    """n개 단순이동평균."""
    return series.rolling(n, min_periods=n).mean()


def sma_asof(series, asof, n):
    s = series.loc[:asof].dropna()
    if len(s) < n:
        return None
    return float(s.tail(n).mean())


def sma_months_asof(series, asof, months=10):
    """달력 기준 months 개월 구간의 단순평균(10개월 SMA)."""
    s = series.loc[:asof].dropna()
    if len(s) == 0:
        return None
    start = pd.Timestamp(asof) - pd.DateOffset(months=months)
    win = s.loc[s.index > start]
    if len(win) < max(60, months * 15):  # 구간이 지나치게 비면 계산하지 않는다
        return None
    return float(win.mean())


def momentum_months(series, asof, months=12):
    """달력 기준 months 개월 총수익률(조정종가 기준)."""
    s = series.loc[:asof].dropna()
    if len(s) < 2:
        return None
    target = pd.Timestamp(asof) - pd.DateOffset(months=months)
    hist = s.loc[s.index <= target]
    if len(hist) == 0:
        return None
    base_date = hist.index[-1]
    base = float(hist.iloc[-1])
    if base <= 0:
        return None
    # 기간이 너무 짧으면(데이터 결손) 신호를 만들지 않는다
    if (pd.Timestamp(asof) - pd.Timestamp(base_date)).days < int(months * 30 * 0.85):
        return None
    return float(s.iloc[-1]) / base - 1.0


def month_key(d):
    return pd.Timestamp(d).strftime("%Y-%m")


def first_session_of_month(index, d):
    """d가 속한 달의 첫 거래일(인덱스 기준)."""
    d = pd.Timestamp(d)
    idx = pd.DatetimeIndex(index)
    in_month = idx[(idx.year == d.year) & (idx.month == d.month)]
    if len(in_month) == 0:
        return None
    return in_month.min()


def daily_returns(series, n=None):
    r = series.dropna().pct_change()
    r = r.replace([float("inf"), float("-inf")], pd.NA).dropna()
    if n is not None:
        r = r.tail(n)
    return r


def stdev_returns(series, n=60, min_obs=60):
    """최근 n거래일 일수익률 표준편차(표본). 관측치 부족 시 None."""
    r = daily_returns(series, n)
    if len(r) < min_obs:
        return None
    return float(r.std(ddof=1))
