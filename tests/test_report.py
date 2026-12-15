# -*- coding: utf-8 -*-
"""단위 테스트: 리포트 보유 종목 표가 기준일(asof) 종가로 평가액·비중을 계산하는지."""
import os
import sys
import types

import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import report as R                    # noqa: E402


def bdates(n, start="2026-12-01"):
    return pd.bdate_range(start, periods=n)


def _state(shares=20.0, last_px=724.75, avg_cost=724.75, eq=None,
           asof="2026-12-03", fx=1323.47, cash=0.0, sym="SPY", name="gem"):
    return {
        name: {
            "name": name,
            "title": "테스트 전략",
            "capital_krw": 20_000_000,
            "cash_krw": cash,
            "positions": {sym: {"shares": shares, "avg_cost_usd": avg_cost, "last_px": last_px}},
            "trades": 1,
            "equity_history": [{"date": "2026-12-01", "equity_krw": 20_000_000.0},
                               {"date": asof, "equity_krw": eq if eq is not None else 0.0}],
            "last_signal": {},
            "_fx": fx,
        }
    }


def _panel(sym="SPY", closes=(720.0, 710.0, 697.5)):
    idx = bdates(len(closes))
    return pd.DataFrame({sym: pd.Series(closes, index=idx, dtype=float)}, index=idx)


# ---------------------------------------------------------------- 평가 기준가
def test_asof_marks_uses_close_on_asof():
    panel = _panel()
    asof = panel.index[-1].date().isoformat()
    marks = R.asof_marks(["SPY"], panel, asof)
    assert marks == {"SPY": pytest.approx(697.5)}


def test_asof_marks_fills_gap_with_last_available_close():
    panel = _panel(closes=(720.0, 710.0, float("nan")))
    asof = panel.index[-1].date().isoformat()
    assert R.asof_marks(["SPY"], panel, asof)["SPY"] == pytest.approx(710.0)


def test_asof_marks_ignores_future_rows():
    panel = _panel(closes=(720.0, 710.0, 1000.0))
    asof = panel.index[1].date().isoformat()
    assert R.asof_marks(["SPY"], panel, asof)["SPY"] == pytest.approx(710.0)


def test_asof_marks_skips_symbol_not_in_panel():
    assert R.asof_marks(["SPY", "ZZZZ"], _panel(), "2026-12-03") == {"SPY": pytest.approx(697.5)}
    assert R.asof_marks(["SPY"], pd.DataFrame(), "2026-12-03") == {}


def test_holding_price_fallback_chain():
    pos = {"shares": 1.0, "avg_cost_usd": 500.0, "last_px": 600.0}
    assert R.holding_price(pos, {"SPY": 697.5}, "SPY") == pytest.approx(697.5)
    assert R.holding_price(pos, {}, "SPY") == pytest.approx(600.0)
    assert R.holding_price({"avg_cost_usd": 500.0}, {}, "SPY") == pytest.approx(500.0)
    assert R.holding_price({}, {}, "SPY") == 0.0


# ---------------------------------------------------------------- 표시(HTML)
def test_holdings_table_uses_asof_close_not_last_fill_price():
    panel = _panel()
    asof = panel.index[-1].date().isoformat()
    fx, shares, close = 1323.47, 20.0, 697.5
    eq = round(shares * close * fx, 0)
    st = _state(eq=eq, asof=asof, fx=fx)
    st["gem"]["_marks"] = R.asof_marks(["SPY"], panel, asof)
    html = R.build(st, [])
    want = f"<td>{shares * close * fx:,.0f}</td>"
    assert want in html
    assert f"<td>{shares * 724.75 * fx:,.0f}</td>" not in html       # 마지막 체결가 표시 금지
    assert "<td>100.0%</td>" in html                                  # 비중이 총 평가액과 일치


def test_holdings_table_falls_back_when_close_missing():
    st = _state(eq=20_001_886.0, asof="2026-12-03")
    st["gem"]["_marks"] = {}
    html = R.build(st, [])
    assert f"<td>{20.0 * 724.75 * 1323.47:,.0f}</td>" in html
    assert "기준일 종가 없음" in html


def test_weights_sum_to_cash_plus_holdings():
    """종목 비중 합 + 현금비중 = 100% (총 평가금액과 표가 어긋나지 않음)."""
    idx = bdates(3)
    asof = idx[-1].date().isoformat()
    panel = pd.DataFrame({"SPY": [100.0, 100.0, 100.0], "AGG": [50.0, 50.0, 50.0]}, index=idx)
    st = {
        "t": {
            "name": "t", "title": "t", "capital_krw": 20_000_000, "cash_krw": 1_000_000.0,
            "positions": {"SPY": {"shares": 100.0, "avg_cost_usd": 90.0, "last_px": 90.0},
                          "AGG": {"shares": 160.0, "avg_cost_usd": 45.0, "last_px": 45.0}},
            "trades": 2, "equity_history": [{"date": asof, "equity_krw": 19_000_000.0}],
            "last_signal": {}, "_fx": 1000.0,
            "_marks": R.asof_marks(["SPY", "AGG"], panel, asof),
        }
    }
    html = R.build(st, [])
    # SPY 10,000,000원(52.6%)
    assert "<td>10,000,000</td><td>52.6%</td>" in html
    # AGG 8,000,000원(42.1%) + 현금 1,000,000원(5.3%) = 100%
    assert "<td>8,000,000</td><td>42.1%</td>" in html


def test_main_attaches_marks_from_price_cache(tmp_path, monkeypatch):
    idx = bdates(3)
    prices = _panel()
    fx = pd.DataFrame({"KRW=X": [1320.0, 1323.47, 1323.47]}, index=idx)
    fake = types.ModuleType("data")
    fake.load_cache = lambda kind: prices if kind == "prices" else (fx if kind == "fx" else pd.DataFrame())
    monkeypatch.setitem(sys.modules, "data", fake)
    monkeypatch.setattr(R, "DOCS", str(tmp_path))
    asof = idx[-1].date().isoformat()
    state = _state(eq=round(20.0 * 697.5 * 1323.47, 0), asof=asof)
    monkeypatch.setattr(R, "load_state", lambda: state)
    monkeypatch.setattr(R, "load_trades", lambda limit=None: [])

    R.main()

    assert state["gem"]["_marks"] == {"SPY": pytest.approx(697.5)}
    assert state["gem"]["_fx"] == pytest.approx(1323.47)
    html = open(os.path.join(str(tmp_path), "index.html"), encoding="utf-8").read()
    assert f"<td>{20.0 * 697.5 * 1323.47:,.0f}</td>" in html
