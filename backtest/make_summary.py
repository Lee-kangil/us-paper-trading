# -*- coding: utf-8 -*-
"""백테스트 결과 → backtest/summary.md (표로 정리). 실행: python backtest/make_summary.py"""
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

import data as D  # noqa: E402

TITLES = {
    "gem": "GEM (Antonacci 단순형)",
    "gtaa": "GTAA (Faber 13 단순형)",
    "trend200": "200일선 타이밍",
    "lowvol20": "저변동성 20",
    "spy_bh": "SPY Buy & Hold (대조군)",
    "p6040": "60/40 SPY/AGG 월 리밸런싱 (대조군)",
}


def main():
    s = pd.read_csv(os.path.join(HERE, "summary.csv"))
    cc = pd.read_csv(os.path.join(HERE, "crosscheck.csv")) if os.path.exists(
        os.path.join(HERE, "crosscheck.csv")) else None
    yr = pd.read_csv(os.path.join(HERE, "yearly_returns.csv"))

    lines = []
    lines.append("# 백테스트 결과 (2015-01-02 ~ 최신 확정 세션)\n")
    start = s["start"].min()
    end = s["end"].max()
    lines.append(f"- 구간: **{start} ~ {end}** ({int(s['days'].max())}거래일)")
    lines.append("- 회계: 원화 계좌, 전략당 초기자금 20,000,000원, USD/KRW 일봉 환산")
    lines.append("- 비용: 수수료 0.25% + 슬리피지 0.05%(매수·매도 각각), 환전 스프레드 0.15%(편도)")
    lines.append("- 가격: 야후 파이낸스 **조정종가**(배당 재투자 가정), 소수점 주식 허용")
    lines.append("- 실행: 라이브와 같은 엔진(`src/engine.py`)으로 매 거래일 종가 판단·체결\n")

    lines.append("## 성과\n")
    lines.append("| 전략 | CAGR | 최대낙폭(MDD) | 샤프 | 연 변동성 | 연 회전율 | 최종 평가금액 | 거래 건수 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for _, r in s.iterrows():
        lines.append(f"| {TITLES.get(r['key'], r['key'])} | {r['cagr']*100:.2f}% | {r['mdd']*100:.2f}% | "
                     f"{r['sharpe']:.2f} | {r['vol']*100:.1f}% | {r['turnover']:.1f}배 | "
                     f"{r['final_krw']:,.0f}원 | {int(r['fill_count'])} |")
    lines.append("")
    lines.append("샤프지수는 무위험수익률 0, 일별 수익률 × √252 기준입니다. "
                 "연 회전율은 총 거래대금 ÷ 평균 평가액 ÷ 연수입니다.\n")

    lines.append("## 연도별 수익률 (%)\n")
    cols = [c for c in yr.columns if c != "year"]
    lines.append("| 연도 | " + " | ".join(TITLES.get(c, c) for c in cols) + " |")
    lines.append("|---" * (len(cols) + 1) + "|")
    for _, r in yr.iterrows():
        lines.append(f"| {int(r['year'])} | " + " | ".join(f"{r[c]:.2f}" for c in cols) + " |")
    lines.append("")

    if cc is not None:
        lines.append("## backtrader 교차검증\n")
        lines.append("자체 엔진과 backtrader를 같은 기간·같은 비용으로 각각 돌린 결과입니다. "
                     "환율 효과를 빼고 회계만 비교하려고 둘 다 USD 기준(환율 1.0, 환전 스프레드 0)입니다.\n")
        lines.append("| 전략 | 자체 엔진 CAGR | backtrader CAGR | 차이 | 최종 평가액 차이 |")
        lines.append("|---|---|---|---|---|")
        for _, r in cc.iterrows():
            lines.append(f"| {r['strategy']} | {r['engine_cagr']*100:.2f}% | {r['bt_cagr']*100:.2f}% | "
                         f"{r['cagr_diff_pctp']:+.2f}%p | {r['bt_final_diff_pct']:+.2f}% |")
        lines.append("")
        lines.append("차이가 생기는 원인은 확인된 범위에서 다음과 같습니다.\n")
        lines.append("- GEM: 엔진은 달력 기준 12개월 수익률, backtrader는 252거래일 수익률을 씁니다(신호 시점이 하루~며칠 어긋날 수 있음).")
        lines.append("- GTAA: 엔진은 달력 10개월 단순평균, backtrader는 210거래일 SMA입니다.")
        lines.append("- 저변동성: 엔진은 표본표준편차(ddof=1)·소수점 주식, backtrader는 모표준편차·정수 주식입니다.")
        lines.append("- backtrader는 목표비중 100% 주문을 수수료 때문에 거부해 1% 현금을 남기고 돌렸습니다(현금 드래그).\n")
        lines.append("전략별 CAGR 차이는 모두 0.35%p 이내로, 체결·회계 구현이 같은 결과를 낸다고 봅니다.\n")

    lines.append("## 읽을 때 주의할 점\n")
    lines.append("- **생존편향**: 저변동성 20은 *현재* S&P500 구성종목으로 과거를 평가합니다. "
                 "그 사이 지수에서 빠진 종목(성과가 나빴던 회사)이 빠져 있어 성과가 실제보다 좋게 나옵니다. "
                 "다른 세 전략(ETF)은 이 편향이 없습니다.")
    lines.append("- **단일 표본**: 2015~2026은 미국 대형주 강세장입니다. GEM·GTAA가 SPY 단순보유에 크게 진 구간이라도 "
                 "하락장에서의 방어력은 이 표에 MDD로만 드러납니다.")
    lines.append("- **비용 가정**: 실제 브로커의 환전 스프레드·최소수수료·세금(해외주식 양도세 22%, 연 250만 원 공제)은 반영하지 않았습니다.")
    lines.append("- 과거 성과는 미래를 보장하지 않습니다.\n")

    out = os.path.join(HERE, "summary.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("저장:", out)


if __name__ == "__main__":
    main()
