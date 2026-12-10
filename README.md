# us-paper-trading

미국 주식 **페이퍼 트레이딩**(모의) — 공개 전략 4개를 매일 종가 기준으로 자동 계산합니다.
**실제 주문·결제는 하지 않습니다.** 브로커 API 연동도 없습니다.

- 리포트(GitHub Pages): https://lee-kangil.github.io/us-paper-trading/
- 전략당 초기자금 20,000,000원 · 2026-12-09 종가에 첫 진입(그 전에는 전액 현금)
- 매 평일 22:00 UTC(한국 07:00) 미국 장 마감 후 자동 실행

## 왜 이걸 돌리나

국내 5전략 페이퍼(`Lee-kangil/stock-trading_test`)가 5개월 하락장에서 전부 -35%를 맞았습니다.
로직 문제라기보다 **100% 노출** 탓이었습니다. 미국 시장 데이터로 자산배분형·추세추종형 공개
전략 4개를 병렬로 검증해, 3개월 뒤 실측 결과로 국내 전략을 교체할지 판단하려는 실험입니다.

## 4개 전략 (규칙은 코드에 그대로)

| 전략 | 자산 | 판단 | 매매 |
|---|---|---|---|
| **GEM** (Antonacci 단순형) | SPY, AGG | 매월 첫 미국 거래일: SPY 12개월 총수익률 > AGG 12개월 총수익률이면 SPY 100%, 아니면 AGG 100% | 월 1회 |
| **GTAA** (Faber 13 단순형) | SPY, IWM, QQQ, VGK, EWJ, VWO, VNQ, DBC, GLD, TLT | 매월 첫 거래일: 종가가 10개월 SMA 위인 자산만 동등가중, 하나도 없으면 AGG 100% | 월 1회 |
| **200일선 타이밍** | SPY | 종가 > 200일 SMA → SPY 100%, 아래 → 현금 100%(수익 0) | 매일 판단, 상태 바뀔 때만 |
| **저변동성 20** | 현재 S&P500 503종목 | 최근 60거래일 일수익률 표준편차 낮은 순 상위 20종목 동등가중(종목당 약 100만 원) | 월 1회, 개별 손절 없음 |

- "매월 첫 거래일" 판단은 그 달에 아직 판단하지 않았다면 **월중에 실행이 밀려도 한 번** 합니다
  (크론 지연·휴장 대비). `src/strategies/_common.py`
- 달 첫 거래일을 놓쳐도 그 달 안에서 한 번은 리밸런싱합니다.
- 12개월 모멘텀은 **달력 기준 12개월**(그 시점 이전 마지막 거래일 종가 대비), GTAA의 10개월 SMA도
  달력 10개월 구간 평균입니다. 200일 SMA만 거래일 200개입니다.

## 회계·비용 가정 (백테스트도 동일)

| 항목 | 가정 |
|---|---|
| 계좌 통화 | 원화. 현금은 원화로 보유, 매매 시점에 USD/KRW로 환산 |
| 평가·체결 가격 | 야후 파이낸스 **조정종가**(배당·분할 반영, 배당 재투자 가정) |
| 수수료 | 거래대금의 **0.25%** (매수·매도 각각) |
| 슬리피지 | **0.05%** (매수 시 +, 매도 시 −) |
| 환전 스프레드 | **0.15%** (편도). 살 때 환율×(1+0.0015), 팔 때 ×(1−0.0015) |
| 최소 거래금액 | 자기자본의 0.5% (잔금 흔들림으로 인한 과잉 매매 방지) |
| 주식 단위 | 소수점 허용(페이퍼 전용). 실제 브로커는 정수 주만 가능 |
| 세금 | **미반영** (해외주식 양도세 22%, 연 250만 원 공제 등) |

## 데이터

- 1차: 야후 파이낸스 차트 API v8 (`query1` → `query2`), 일봉 조정종가.
- 2차: 나스닥 공개 API(최근 10년, 배당 미반영 종가).
- 환율: `KRW=X` (USD/KRW) 일봉.
- 요청 간격 0.45초 + 재시도. 야후가 브라우저 전체 UA에 429를 주므로 짧은 UA를 씁니다.
- S&P500 구성종목: 위키백과 표를 `scripts/fetch_sp500.py`로 받아 `data/sp500.csv`에 커밋(수시 갱신).
- 가격 캐시(`data/cache/`)는 커밋하지 않습니다. 실행할 때마다 필요한 종목만 받습니다
  (매일 약 30종목, 달이 바뀌면 유니버스 503종목 전체).

## 실행

```bash
pip install -r requirements.txt
python src/run_daily.py            # 최신 확정 세션 반영(멱등: 같은 날 두 번 돌아도 한 번만)
python src/run_daily.py --asof 2026-12-09   # 특정 세션까지 수동 전진
python src/report.py               # docs/index.html 생성
python -m pytest tests -q          # 단위 테스트
```

- 장중(미국 16:00 ET 이전) 실행은 최종 시세가 아니므로 **상태를 갱신하지 않고 건너뜁니다**.
- 이미 처리한 세션이면 건너뜁니다(워크플로 백업 크론이 여러 번 돌아도 안전).

## 백테스트

```bash
pip install -r requirements.txt -r requirements-backtest.txt
python backtest/run_backtest.py    # 자체 엔진, 2015-01-02 ~ 최신
python backtest/bt_crosscheck.py   # backtrader 교차검증(USD 기준)
python backtest/make_summary.py    # backtest/summary.md 생성
```

결과 요약은 **[backtest/summary.md](backtest/summary.md)**. 2015-01-02 ~ 2026-12-09, 원화 기준:

| 전략 | CAGR | MDD | 샤프 | 연 회전율 |
|---|---|---|---|---|
| GEM | 5.05% | -32.2% | 0.37 | 3.7배 |
| GTAA | 5.21% | -23.4% | 0.42 | 5.3배 |
| 200일선 타이밍 | 8.48% | -23.9% | 0.68 | 5.2배 |
| 저변동성 20 | 9.02% | -30.4% | 0.61 | 9.5배 |
| *SPY Buy & Hold* | *14.69%* | *-30.2%* | *0.83* | *0.0배* |
| *60/40 SPY/AGG* | *10.18%* | *-18.3%* | *0.81* | *0.2배* |

backtrader로 같은 구간을 따로 돌린 결과와 전략별 CAGR 차이는 0.35%p 이내였습니다
(신호 계산 단위·정수 주·현금 드래그 차이). 자세한 원인은 `backtest/summary.md`.

### 이 표를 읽을 때

- **생존편향**: 저변동성 20은 *현재* S&P500 구성종목으로 과거를 평가합니다. 그 사이 지수에서
  빠진 회사(성과가 나빴던 쪽)가 빠져 있어 성과가 실제보다 좋게 나옵니다. ETF 3전략은 이 편향이 없습니다.
- **단일 표본**: 2015~2026은 미국 대형주 강세장입니다. SPY 단순보유에 진 구간이 있어도
  하락장 방어력은 MDD로만 드러납니다.
- 과거 성과는 미래를 보장하지 않습니다.

## 구조

```
src/data.py            야후/나스닥 시세 수집, 캐시
src/indicators.py      SMA·모멘텀·변동성 (미래참조 없는 순수 함수)
src/strategies/        gem.py, gtaa.py, trend200.py, lowvol20.py
src/engine.py          상태 전진, 목표비중 → 주문, 비용·환율 회계
src/run_daily.py       하루 1회 실행(데이터 → 전략 → 상태·로그 → 리포트)
src/report.py          docs/index.html 생성(자체 완결 HTML/SVG)
src/publish_pages.py   docs/ → gh-pages 브랜치 발행(Actions에서만)
state/paper_state.json 4개 계좌 상태
log/trades.csv         체결 기록
log/equity.csv         일별 평가금액
backtest/              백테스트·교차검증·결과표
data/sp500.csv         유니버스(현재 구성종목 스냅샷)
```

## 자동 실행

`.github/workflows/us_paper.yml` — `US Paper + Report`
평일 22:00 UTC(07:00 KST, 미국 마감 후) + 백업 크론 1회. 멱등 가드로 하루 한 번만 갱신합니다.
상태·로그·리포트를 `main`에 커밋하고, 같은 리포트를 `gh-pages` 브랜치로도 밀어 GitHub Pages를 갱신합니다
(`.github/workflows/us_paper.yml`은 GitHub App 권한 때문에 저장소 소유자가 직접 추가했습니다).

## 하지 않는 것

- 실제 브로커 주문·결제 연동 (페이퍼 전용)
- 다른 저장소(`stock-trading_test`, `nba-toto`, `swing-auto-trading`) 수정
