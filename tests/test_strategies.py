# -*- coding: utf-8 -*-
"""단위 테스트: 이동평균, 12개월 모멘텀 경계, 리밸런싱 날짜 판정, 데이터·결손 처리, 회계."""
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import engine as E                    # noqa: E402
import indicators as I                # noqa: E402
from strategies import gem, gtaa, trend200, _common  # noqa: E402


def bdates(n, start="2020-01-01"):
    return pd.bdate_range(start, periods=n)


# ---------------------------------------------------------------- 이동평균

def test_sma_basic():
    s = pd.Series([1, 2, 3, 4, 5], index=bdates(5))
    out = I.sma(s, 3)
    assert np.isnan(out.iloc[1])
    assert out.iloc[2] == pytest.approx(2.0)
    assert out.iloc[4] == pytest.approx(4.0)


def test_sma_asof_needs_full_window():
    s = pd.Series(range(10), index=bdates(10), dtype=float)
    assert I.sma_asof(s, s.index[-1], 10) == pytest.approx(4.5)
    assert I.sma_asof(s, s.index[-1], 11) is None   # 관측치 부족 → 신호 없음


def test_sma_asof_ignores_future_rows():
    idx = bdates(10)
    s = pd.Series([1.0] * 9 + [1000.0], index=idx)
    # 마지막 값(미래)을 쓰지 않는다
    assert I.sma_asof(s, idx[8], 5) == pytest.approx(1.0)


# ---------------------------------------------------------------- 모멘텀

def test_momentum_12m_exact():
    idx = pd.date_range("2020-01-31", periods=400, freq="B")
    s = pd.Series(np.linspace(100, 200, 400), index=idx)
    asof = idx[-1]
    base_date = s.index[s.index <= asof - pd.DateOffset(months=12)][-1]
    expect = s.iloc[-1] / s.loc[base_date] - 1
    assert I.momentum_months(s, asof, 12) == pytest.approx(expect)


def test_momentum_12m_short_history_none():
    idx = bdates(100)
    s = pd.Series(np.linspace(100, 200, 100), index=idx)
    assert I.momentum_months(s, idx[-1], 12) is None


def test_momentum_boundary_equal_is_not_winner():
    """12개월 수익률이 같으면 SPY가 아니라 AGG를 고른다(>) — 경계 조건."""
    idx = pd.date_range("2019-01-01", periods=800, freq="B")
    flat = pd.Series(100.0, index=idx)
    hist = pd.DataFrame({"SPY": flat, "AGG": flat}, index=idx)
    out = gem.decide(hist, idx[-1], {"last_rebal_month": None})
    assert out["targets"] == {"AGG": 1.0}


def test_gem_picks_spy_when_higher():
    idx = pd.date_range("2019-01-01", periods=800, freq="B")
    hist = pd.DataFrame({
        "SPY": pd.Series(np.linspace(100, 160, 800), index=idx),
        "AGG": pd.Series(np.linspace(100, 101, 800), index=idx),
    }, index=idx)
    out = gem.decide(hist, idx[-1], {"last_rebal_month": None})
    assert out["targets"] == {"SPY": 1.0}


# ---------------------------------------------------------------- 리밸런싱 날짜

def test_monthly_due_once_per_month():
    ctx = {"last_rebal_month": "2026-12"}
    assert _common.monthly_due(ctx, "2026-12-15") is False
    assert _common.monthly_due(ctx, "2027-01-04") is True
    assert _common.monthly_due({"last_rebal_month": None}, "2026-12-10") is True


def test_catch_up_mid_month_still_rebalances():
    """첫 거래일 실행을 놓쳐도 그 달 안에서 한 번은 판단한다."""
    idx = pd.date_range("2019-01-01", periods=800, freq="B")
    hist = pd.DataFrame({
        "SPY": pd.Series(np.linspace(100, 160, 800), index=idx),
        "AGG": pd.Series(np.linspace(100, 101, 800), index=idx),
    }, index=idx)
    mid = idx[(idx >= "2021-03-10")][5]          # 3월 중순
    assert gem.decide(hist, mid, {"last_rebal_month": "2021-02"})["targets"] == {"SPY": 1.0}
    assert gem.decide(hist, mid, {"last_rebal_month": "2021-03"}) is None


# ---------------------------------------------------------------- 데이터 결손

def test_trend200_needs_200_observations():
    idx = bdates(199)
    hist = pd.DataFrame({"SPY": pd.Series(np.linspace(100, 200, 199), index=idx)}, index=idx)
    assert trend200.decide(hist, idx[-1], {}) is None


def test_trend200_uses_last_available_price_when_gap():
    idx = bdates(260)
    px = pd.Series(100.0, index=idx)
    px.iloc[-1] = np.nan                  # 마지막 날 결손
    px.iloc[-2] = 150.0                   # 직전 값으로 판단
    hist = pd.DataFrame({"SPY": px}, index=idx)
    out = trend200.decide(hist, idx[-1], {})
    assert out["targets"] == {"SPY": 1.0}


def test_gtaa_all_below_goes_agg():
    idx = pd.date_range("2018-01-01", periods=600, freq="B")
    cols = {}
    for s in gtaa.UNIVERSE:
        # 10개월 SMA 아래로 내려오는 하락 추세
        cols[s] = pd.Series(np.linspace(200, 100, 600), index=idx)
    cols["AGG"] = pd.Series(np.linspace(100, 110, 600), index=idx)
    hist = pd.DataFrame(cols, index=idx)
    out = gtaa.decide(hist, idx[-1], {"last_rebal_month": None})
    assert out["targets"] == {"AGG": 1.0}


def test_gtaa_equal_weight_above():
    idx = pd.date_range("2018-01-01", periods=600, freq="B")
    cols = {}
    for k, s in enumerate(gtaa.UNIVERSE):
        if k < 4:
            cols[s] = pd.Series(np.linspace(100, 200, 600), index=idx)   # 상승
        else:
            cols[s] = pd.Series(np.linspace(200, 100, 600), index=idx)   # 하락
    cols["AGG"] = pd.Series(np.linspace(100, 110, 600), index=idx)
    hist = pd.DataFrame(cols, index=idx)
    out = gtaa.decide(hist, idx[-1], {"last_rebal_month": None})
    assert set(out["targets"]) == set(gtaa.UNIVERSE[:4])
    assert all(w == pytest.approx(0.25) for w in out["targets"].values())


# ---------------------------------------------------------------- 회계

def _panel(sym="SPY", n=5, px=100.0):
    idx = bdates(n)
    return pd.DataFrame({sym: pd.Series(px, index=idx, dtype=float)}, index=idx)


def test_buy_and_sell_costs():
    idx = bdates(3)
    panel = pd.DataFrame({"SPY": pd.Series(100.0, index=idx)}, index=idx)
    fx = pd.Series(1300.0, index=idx)
    st = E.new_state("t", "test")
    cost = E.CostModel()
    st["last_date"] = idx[0].date().isoformat()
    E.apply_targets(st, {"SPY": 1.0}, panel, 1300.0, idx[1], cost)
    # 왕복 후 평가액은 초기자금보다 비용만큼 줄어야 한다
    eq, _ = E.equity_of(st, panel, 1300.0, idx[1])
    assert eq < E.CAPITAL_KRW
    assert abs(st["cash_krw"]) < E.CAPITAL_KRW * 0.02     # 현금은 거의 다 씀
    E.apply_targets(st, {}, panel, 1300.0, idx[2], cost)
    eq2, _ = E.equity_of(st, panel, 1300.0, idx[2])
    round_trip = 1 - eq2 / E.CAPITAL_KRW
    # 수수료 0.5% + 슬리피지 0.1% + 환전 0.3% ≈ 0.9% 안팎
    assert 0.006 < round_trip < 0.012
    assert st["positions"] == {}


def test_buy_respects_cash_limit():
    idx = bdates(3)
    panel = pd.DataFrame({"SPY": pd.Series(100.0, index=idx)}, index=idx)
    st = E.new_state("t", "test")
    E.apply_targets(st, {"SPY": 1.5, "AGG": 1.5}, panel, 1300.0, idx[1], E.CostModel())
    assert st["cash_krw"] >= -1e-6


def test_equity_history_and_idempotent_skip():
    idx = bdates(3)
    panel = pd.DataFrame({"SPY": pd.Series(100.0, index=idx)}, index=idx)
    fx = pd.Series(1300.0, index=idx)
    st = E.new_state(gem.NAME, gem.TITLE)

    def fake(hist, asof, ctx):
        return {"targets": {"SPY": 1.0}, "signal": {}}

    class S:
        decide = staticmethod(fake)
        NAME = "gem"
        TITLE = "x"

    out = E.step(st, S, panel, fx, idx[1], E.CostModel())
    assert st["last_date"] == idx[1].date().isoformat()
    assert len(st["equity_history"]) == 1
    assert st["last_rebal_month"] == "2020-01"
    assert out["equity_krw"] < E.CAPITAL_KRW
