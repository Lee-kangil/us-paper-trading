# -*- coding: utf-8 -*-
"""페이퍼 엔진 — 전략이 낸 목표비중을 가상 2천만 원 계좌에 적용하고 상태를 전진시킨다.

회계 원칙
---------
* 계좌 통화는 원화. 현금은 원화로 들고, 매수·매도 시점에 USD/KRW로 환산한다.
* 체결가 = 조정종가(배당 재투자 가정) × (1 ± 슬리피지 0.05%).
* 수수료 = 거래대금의 0.25%(매수·매도 각각).
* 환전 스프레드 = 0.15%(편도), 그래서 매수 시 fx×(1+0.0015), 매도 시 fx×(1-0.0015).
* 소수점 주식 허용(페이퍼 전용). 실제 브로커는 정수 주만 가능하다.
* 일 최소 거래금액 = 자기자본의 0.5%(잔금 흔들림으로 인한 과잉 매매 방지).
"""
import math

import pandas as pd

CAPITAL_KRW = 20_000_000
MIN_TRADE_FRAC = 0.005


class CostModel:
    def __init__(self, fee=0.0025, slip=0.0005, fx_spread=0.003):
        self.fee = fee
        self.slip = slip
        self.fx_spread = fx_spread

    def buy(self, shares, px, fx):
        gross = shares * px * (1 + self.slip)
        fee = gross * self.fee
        krw = (gross + fee) * fx * (1 + self.fx_spread / 2)
        return krw, fee * fx

    def sell(self, shares, px, fx):
        gross = shares * px * (1 - self.slip)
        fee = gross * self.fee
        krw = (gross - fee) * fx * (1 - self.fx_spread / 2)
        return krw, fee * fx


def new_state(name, title, capital=CAPITAL_KRW):
    return {
        "name": name,
        "title": title,
        "capital_krw": capital,
        "cash_krw": float(capital),
        "positions": {},          # symbol -> {"shares": float, "avg_cost_usd": float}
        "last_date": None,
        "last_rebal_month": None,
        "trades": 0,
        "equity_history": [],
        "current_targets": {},
        "last_signal": {},
    }


def price_at(panel, sym, asof):
    """asof 이하 마지막 유효 가격(결손은 직전 값으로 대체)."""
    if sym not in panel.columns:
        return None
    s = panel[sym].loc[:asof].dropna()
    if len(s) == 0:
        return None
    v = float(s.iloc[-1])
    return v if v > 0 else None


def fx_at(fx, asof, default=None):
    if fx is None or len(fx) == 0:
        return default
    if isinstance(fx, pd.DataFrame):
        if fx.shape[1] == 0:
            return default
        fx = fx.iloc[:, 0]
    if not isinstance(fx.index, pd.DatetimeIndex):
        fx = fx.copy()
        fx.index = pd.to_datetime(fx.index)
    s = fx.loc[:asof].dropna()
    if len(s) == 0:
        return default
    return float(s.iloc[-1])


def positions_value(state, panel, fx_rate, asof):
    total = 0.0
    detail = {}
    for sym, pos in state["positions"].items():
        px = price_at(panel, sym, asof)
        if px is None:
            px = pos.get("last_px") or pos.get("avg_cost_usd") or 0.0
        v = pos["shares"] * px * fx_rate
        total += v
        detail[sym] = v
    return total, detail


def equity_of(state, panel, fx_rate, asof):
    pv, detail = positions_value(state, panel, fx_rate, asof)
    return state["cash_krw"] + pv, detail


def weights_of(state, panel, fx_rate, asof):
    eq, detail = equity_of(state, panel, fx_rate, asof)
    if eq <= 0:
        return {}, eq
    return {s: v / eq for s, v in detail.items()}, eq


def apply_targets(state, targets, panel, fx_rate, asof, cost, min_trade_frac=MIN_TRADE_FRAC):
    """목표비중(targets)으로 계좌를 맞춘다. 매도 먼저, 그다음 매수."""
    fills = []
    eq, detail = equity_of(state, panel, fx_rate, asof)
    if eq <= 0:
        return fills, eq
    min_krw = max(1000.0, eq * min_trade_frac)
    prices = {}
    for sym in set(list(targets.keys()) + list(state["positions"].keys())):
        px = price_at(panel, sym, asof)
        if px is not None:
            prices[sym] = px

    # 1) 매도 (목표 축소·청산)
    for sym in list(state["positions"].keys()):
        pos = state["positions"][sym]
        px = prices.get(sym)
        if px is None:
            continue
        cur_val = pos["shares"] * px * fx_rate
        tgt_w = float(targets.get(sym, 0.0))
        tgt_val = eq * tgt_w
        diff = tgt_val - cur_val
        if tgt_w == 0.0:
            shares = pos["shares"]
        elif diff < -min_krw:
            shares = min(pos["shares"], (cur_val - tgt_val) / (px * fx_rate))
        else:
            continue
        if shares <= 0:
            continue
        krw, fee_krw = cost.sell(shares, px, fx_rate)
        state["cash_krw"] += krw
        pos["shares"] -= shares
        pos["last_px"] = px
        if pos["shares"] <= 1e-9:
            state["positions"].pop(sym, None)
        state["trades"] += 1
        fills.append({
            "date": pd.Timestamp(asof).date().isoformat(), "strategy": state["name"],
            "symbol": sym, "side": "SELL", "shares": round(shares, 6),
            "price_usd": round(px, 4), "fx": round(fx_rate, 2),
            "amount_krw": round(krw, 0), "fee_krw": round(fee_krw, 0),
        })

    # 2) 매수 (현금 한도 안에서 비례 축소)
    need = {}
    for sym, w in targets.items():
        if w <= 0 or sym not in prices:
            continue
        px = prices[sym]
        cur_val = state["positions"].get(sym, {}).get("shares", 0.0) * px * fx_rate
        diff = eq * w - cur_val
        if diff >= min_krw:
            need[sym] = diff
    total_need = sum(need.values())
    scale = 1.0
    if total_need > state["cash_krw"] and total_need > 0:
        scale = max(0.0, state["cash_krw"] / total_need) * 0.999
    for sym, diff in need.items():
        px = prices[sym]
        budget = diff * scale
        if budget < 1000:
            continue
        # 예산 = (주가×(1+슬리피지) + 수수료) × 환율 × (1+환전스프레드/2)
        unit_krw = px * (1 + cost.slip) * (1 + cost.fee) * fx_rate * (1 + cost.fx_spread / 2)
        shares = budget / unit_krw
        if shares <= 0:
            continue
        krw, fee_krw = cost.buy(shares, px, fx_rate)
        if krw > state["cash_krw"]:
            shares *= state["cash_krw"] / krw * 0.999
            krw, fee_krw = cost.buy(shares, px, fx_rate)
        if shares <= 0 or krw > state["cash_krw"] + 1e-6:
            continue
        state["cash_krw"] -= krw
        pos = state["positions"].setdefault(sym, {"shares": 0.0, "avg_cost_usd": 0.0})
        old_sh = pos["shares"]
        new_sh = old_sh + shares
        pos["avg_cost_usd"] = ((pos["avg_cost_usd"] * old_sh) + px * shares) / new_sh if new_sh else 0.0
        pos["shares"] = new_sh
        pos["last_px"] = px
        state["trades"] += 1
        fills.append({
            "date": pd.Timestamp(asof).date().isoformat(), "strategy": state["name"],
            "symbol": sym, "side": "BUY", "shares": round(shares, 6),
            "price_usd": round(px, 4), "fx": round(fx_rate, 2),
            "amount_krw": round(krw, 0), "fee_krw": round(fee_krw, 0),
        })
    return fills, eq


def step(state, strategy, panel, fx, asof, cost, min_trade_frac=MIN_TRADE_FRAC):
    """한 거래일 전진: 신호 → 목표비중 → 체결 → 평가."""
    asof = pd.Timestamp(asof).normalize()
    fx_rate = fx_at(fx, asof)
    if fx_rate is None:
        raise RuntimeError(f"{asof.date()} USD/KRW 환율이 없습니다")
    ctx = {
        "last_rebal_month": state.get("last_rebal_month"),
        "traded": state.get("trades", 0) > 0,
    }
    out = strategy.decide(panel, asof, ctx)
    fills = []
    targets = None
    if out is not None:
        targets = out.get("targets", {})
        state["last_signal"] = out.get("signal", {})
        state["current_targets"] = dict(targets)
        if out.get("rebalanced", True):
            state["last_rebal_month"] = asof.strftime("%Y-%m")
        fills, _ = apply_targets(state, targets, panel, fx_rate, asof, cost, min_trade_frac)
    eq, detail = equity_of(state, panel, fx_rate, asof)
    state["last_date"] = asof.date().isoformat()
    state["equity_history"] = [h for h in state["equity_history"][-6000:]]
    state["equity_history"].append({"date": asof.date().isoformat(), "equity_krw": round(eq, 0)})
    weights = {s: v / eq for s, v in detail.items()} if eq > 0 else {}
    return {
        "date": asof.date().isoformat(),
        "equity_krw": eq,
        "cash_krw": state["cash_krw"],
        "weights": weights,
        "fills": fills,
        "targets": targets,
        "signal": state.get("last_signal", {}),
    }
