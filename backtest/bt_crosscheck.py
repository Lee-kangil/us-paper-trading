# -*- coding: utf-8 -*-
"""backtrader 교차검증 — 자체 엔진과 독립된 프레임워크로 같은 기간을 돌려 비교.

회계를 맞추기 위해 여기서는 USD 기준(환율 1.0, 환전 스프레드 0)으로 돌린다.
자체 엔진도 같은 조건(fx=1.0, fx_spread=0)으로 돌리므로, 남는 차이는 체결·수량
계산·수수료 적용 방식의 구현 차이다. 신호는 backtrader 지표로 따로 계산한다.

알려진 차이
-----------
* backtrader는 목표비중 100% 주문을 수수료 때문에 증거금 부족으로 거부한다
  (엔진은 현금 한도 안에서 비례 축소한다). 여기서는 목표의 99.5%만 주문하고,
  거부되면 다음 봉에 0.5% 줄여 다시 낸다.
* 신호 계산이 미세하게 다르다: 엔진 GEM은 달력 12개월, backtrader는 252거래일
  비율(PctChange) / 엔진 GTAA는 달력 10개월 평균, backtrader는 210일 SMA.
* backtrader는 정수 주 단위로만 주문한다(엔진은 소수점 허용).

실행: python backtest/bt_crosscheck.py
"""
import os
import sys
import time

import backtrader as bt
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import data as D            # noqa: E402
import engine as E          # noqa: E402
import strategies as S      # noqa: E402
from universe import sp500_symbols  # noqa: E402
from run_backtest import metrics as bt_metrics  # noqa: E402

USD_CAPITAL = 1_000_000.0
COMMISSION = 0.003        # 수수료 0.25% + 슬리피지 0.05%
FULL = 0.99               # 100% 주문은 수수료 때문에 증거금 부족으로 거부 → 1% 현금 여유


def feed(df, sym):
    d = pd.DataFrame({
        "open": df[sym], "high": df[sym], "low": df[sym],
        "close": df[sym], "volume": 0.0, "openinterest": 0.0,
    }, index=pd.DatetimeIndex(df.index)).dropna()
    return bt.feeds.PandasData(dataname=d)


class Safe(bt.Strategy):
    """거부된 주문을 다음 봉에 축소 재제출하는 기본 전략."""
    rejections = 0
    params = (("start", None),)

    def __init__(self):
        self._pending = {}
        self._retry = []

    def gate(self):
        """백테스트 시작일 이전에는 아무것도 하지 않는다(그 전 데이터는 워밍업)."""
        if self.p.start is None:
            return True
        return self.datas[0].datetime.date(0) >= pd.Timestamp(self.p.start).date()

    def safe_target(self, d, w):
        o = self.order_target_percent(d, w)
        if o is not None:
            self._pending[o.ref] = (d, w)

    def notify_order(self, o):
        st = o.status
        if st == 7:                      # Margin / Rejected
            Safe.rejections += 1
            d, w = self._pending.pop(o.ref, (o.data, 0.0))
            if w > 0 and Safe.rejections < 100:
                self._retry.append((d, w * 0.98))
        elif st in (4, 5):               # Completed / Canceled
            self._pending.pop(o.ref, None)

    def flush_retry(self):
        for d, w in self._retry:
            self.safe_target(d, w)
        self._retry = []


class GEM(Safe):
    def __init__(self):
        super().__init__()
        self.a, self.b = self.datas[0], self.datas[1]
        self.ma = bt.indicators.PctChange(self.a.close, period=252)
        self.mb = bt.indicators.PctChange(self.b.close, period=252)
        self.last = None

    def next(self):
        self.flush_retry()
        if not self.gate():
            return
        d = self.a.datetime.date(0)
        if self.last == (d.year, d.month) or len(self.a) < 254:
            return
        self.last = (d.year, d.month)
        if self.ma[0] > self.mb[0]:
            self.safe_target(self.a, FULL)
            self.safe_target(self.b, 0.0)
        else:
            self.safe_target(self.a, 0.0)
            self.safe_target(self.b, FULL)


class GTAA(Safe):
    def __init__(self):
        super().__init__()
        self.etfs = list(self.datas[:-1])
        self.agg = self.datas[-1]
        self.smas = [bt.indicators.SMA(d.close, period=210) for d in self.etfs]
        self.last = None

    def next(self):
        self.flush_retry()
        if not self.gate():
            return
        d = self.etfs[0].datetime.date(0)
        if self.last == (d.year, d.month) or len(self.etfs[0]) < 211:
            return
        self.last = (d.year, d.month)
        above = [d0 for d0, sma in zip(self.etfs, self.smas) if d0.close[0] > sma[0]]
        # 같은 종목에 매도·매수를 동시에 내면 backtrader가 두 번째 주문을 버린다.
        # 대상에서 빠지는 종목만 0으로 팔고, 남는 종목은 목표비중으로 바로 맞춘다.
        picked = {d0._name for d0 in above}
        for d0 in self.etfs:
            if d0._name not in picked:
                self.safe_target(d0, 0.0)
        if above:
            w = FULL / len(above)
            for d0 in above:
                self.safe_target(d0, w)
            self.safe_target(self.agg, 0.0)
        else:
            self.safe_target(self.agg, FULL)


class Trend200(Safe):
    def __init__(self):
        super().__init__()
        self.sma = bt.indicators.SMA(self.data.close, period=200)
        self.on = None

    def next(self):
        self.flush_retry()
        if not self.gate() or len(self.data) < 201:
            return
        want = self.data.close[0] > self.sma[0]
        if self.on == want:
            return
        self.on = want
        self.safe_target(self.data, FULL if want else 0.0)


class LowVol20(Safe):
    def __init__(self):
        super().__init__()
        self.sd = []
        for d in self.datas:
            r = bt.indicators.PctChange(d.close, period=1)
            self.sd.append(bt.indicators.StdDev(r, period=60))
        self.last = None
        self.n = 20

    def next(self):
        self.flush_retry()
        if not self.gate():
            return
        d = self.datas[0].datetime.date(0)
        if self.last == (d.year, d.month):
            return
        vals = []
        for d0, sd in zip(self.datas, self.sd):
            try:
                v = sd[0]
            except (IndexError, TypeError):
                continue
            if v is None or not np.isfinite(v) or len(d0) < 62:
                continue
            vals.append((d0, v))
        if len(vals) < self.n:
            return
        self.last = (d.year, d.month)
        vals.sort(key=lambda x: x[1])
        picks = {d0._name for d0, _ in vals[: self.n]}
        w = FULL / self.n
        for d0, _ in vals:
            if d0._name not in picks:
                self.safe_target(d0, 0.0)
        for d0, _ in vals:
            if d0._name in picks:
                self.safe_target(d0, w)


class ValueRec(bt.Analyzer):
    """매 봉의 계좌 평가액을 그대로 기록(수익률 재구성 오차 제거)."""
    def start(self):
        self.values = {}

    def next(self):
        try:
            d = self.strategy.datas[0].datetime.date(0)
        except Exception:  # noqa: BLE001
            return
        self.values[d] = self.strategy.broker.getvalue()


def run_bt(name, df, symbols, strat_cls, start, end):
    Safe.rejections = 0
    cerebro = bt.Cerebro(stdstats=False)
    for s in symbols:
        cerebro.adddata(feed(df, s), name=s)
    cerebro.addstrategy(strat_cls, start=start)
    cerebro.broker.setcash(USD_CAPITAL)
    cerebro.broker.setcommission(commission=COMMISSION)
    cerebro.broker.set_coc(True)          # 종가 결정 → 그 종가에 체결
    cerebro.addanalyzer(ValueRec, _name="val")
    t0 = time.time()
    res = cerebro.run()
    val = cerebro.broker.getvalue()
    rec = res[0].analyzers.val.values
    curve = pd.Series({pd.Timestamp(k): v for k, v in rec.items()}).sort_index()
    curve = curve[curve.index >= pd.Timestamp(start)]
    print(f"  backtrader[{name}] {time.time()-t0:.1f}s 최종 ${val:,.0f} "
          f"(거부 {Safe.rejections}건, 현금 {cerebro.broker.getcash()/val*100:.1f}%)")
    return val, curve


def run_engine(strategy, df, symbols, days):
    fx = pd.Series(1.0, index=pd.DatetimeIndex(days))
    cost = E.CostModel(fee=0.0025, slip=0.0005, fx_spread=0.0)
    st = E.new_state(strategy.NAME, strategy.TITLE, USD_CAPITAL)
    fills = []
    for asof in days:
        out = E.step(st, strategy, df, fx, asof, cost)
        fills += out["fills"]
    return st, fills


def main():
    syms = list(dict.fromkeys(list(S.all_symbols()) + sp500_symbols()))
    panel = D.fetch_panel(syms, start="2013-12-01")
    first_ok = {c: panel[c].first_valid_index() for c in panel.columns}

    start_all, end = pd.Timestamp("2015-01-01"), panel["SPY"].dropna().index.max()
    lv_symbols = tuple(s for s in sp500_symbols()
                       if first_ok.get(s) is not None and first_ok[s] <= pd.Timestamp("2014-12-31"))
    print(f"저변동성 교차검증: {len(lv_symbols)}종목(2014년말 이전 상장) · {start_all.date()}~{end.date()}")

    runs = [
        ("GEM", "gem", S.BY_NAME["gem"], GEM, S.BY_NAME["gem"].SYMBOLS, start_all),
        ("GTAA", "gtaa", S.BY_NAME["gtaa"], GTAA, S.BY_NAME["gtaa"].UNIVERSE + ("AGG",), start_all),
        ("200일선", "trend200", S.BY_NAME["trend200"], Trend200, ("SPY",), start_all),
        ("저변동성20", "lowvol20", S.BY_NAME["lowvol20"], LowVol20, lv_symbols, start_all),
    ]

    rows = []
    for label, key, strat, bt_cls, symbols, start in runs:
        days = [d for d in panel.index if start <= pd.Timestamp(d) <= end]
        sub = panel.loc[:end] if key != "lowvol20" else panel.loc[:end, list(symbols)]
        st, fills = run_engine(strat, sub, symbols, days)
        m_eng = bt_metrics(st["equity_history"], USD_CAPITAL)
        val_bt, curve_bt = run_bt(key, sub, symbols, bt_cls, start, end)
        m_bt = bt_metrics([{"date": d.date().isoformat(), "equity_krw": v}
                           for d, v in curve_bt.items()], USD_CAPITAL)
        diff = (m_bt["cagr"] - m_eng["cagr"]) * 100
        rows.append({
            "strategy": label, "key": key, "start": m_eng["start"], "end": m_eng["end"],
            "engine_cagr": round(m_eng["cagr"], 6), "bt_cagr": round(m_bt["cagr"], 6),
            "cagr_diff_pctp": round(diff, 4),
            "engine_mdd": round(m_eng["mdd"], 6), "bt_mdd": round(m_bt["mdd"], 6),
            "engine_final_usd": round(m_eng["final_krw"], 0), "bt_final_usd": round(val_bt, 0),
            "engine_fills": len(fills),
            "bt_final_diff_pct": round((val_bt / m_eng["final_krw"] - 1) * 100, 3),
        })
        print(f"  {label:8s} 엔진 CAGR {m_eng['cagr']*100:6.2f}% / BT {m_bt['cagr']*100:6.2f}% "
              f"(차 {diff:+.2f}%p) · 최종액 차 {rows[-1]['bt_final_diff_pct']:+.2f}%")

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "crosscheck.csv")
    pd.DataFrame(rows).to_csv(out, index=False)
    print("저장:", out)


if __name__ == "__main__":
    main()
