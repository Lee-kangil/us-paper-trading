# -*- coding: utf-8 -*-
"""리포트 생성 — state/*.json, log/*.csv → docs/index.html (+ 날짜별 사본).

외부 CDN 없이 자체 완결 HTML/SVG로 만든다(GitHub Pages에서 그대로 뜨도록).
"""
import csv
import json
import os
from datetime import date

import engine as E

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "state", "paper_state.json")
TRADES = os.path.join(ROOT, "log", "trades.csv")
DOCS = os.path.join(ROOT, "docs")

COLORS = ["#2563eb", "#16a34a", "#dc2626", "#9333ea", "#0891b2", "#ea580c"]


def load_state():
    if not os.path.exists(STATE):
        return {}
    with open(STATE, encoding="utf-8") as f:
        return json.load(f)


def load_trades(limit=None):
    if not os.path.exists(TRADES):
        return []
    with open(TRADES, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return rows[-limit:] if limit else rows


def fmt_krw(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "-"
    return f"{v:,.0f}"


def fmt_pct(v):
    if v is None:
        return "-"
    return f"{v*100:+.2f}%"


def asof_marks(symbols, panel, asof):
    """기준일 종가로 보유 종목 평가가를 만든다.

    종가를 못 찾은 종목은 키를 넣지 않는다(표시 단계에서 마지막 체결가·평단으로 폴백).
    종가 조회는 엔진과 같은 함수(price_at)를 써서 총 평가금액과 기준을 맞춘다.
    """
    if panel is None or not asof or getattr(panel, "empty", True):
        return {}
    marks = {}
    for sym in symbols:
        px = E.price_at(panel, sym, asof)
        if px is not None:
            marks[sym] = px
    return marks


def holding_price(pos, marks, sym):
    """보유 종목 평가 기준가: 기준일 종가 → 마지막 체결가 → 평단."""
    px = (marks or {}).get(sym)
    if px is None:
        px = pos.get("last_px")
    if px is None:
        px = pos.get("avg_cost_usd")
    return float(px or 0.0)


def mdd(series):
    peak, worst = -1e18, 0.0
    for v in series:
        peak = max(peak, v)
        if peak > 0:
            worst = min(worst, v / peak - 1)
    return worst


def spark(points, color, w=260, h=58):
    if len(points) < 2:
        return ""
    lo, hi = min(points), max(points)
    rng = (hi - lo) or 1.0
    step = w / (len(points) - 1)
    xy = [(i * step, h - 4 - (v - lo) / rng * (h - 8)) for i, v in enumerate(points)]
    d = " ".join(f"{x:.1f},{y:.1f}" for x, y in xy)
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}" preserveAspectRatio="none">'
            f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="1.6"/></svg>')


def big_chart(series_map, w=960, h=300):
    """전략별 자산곡선(시작=100 정규화) 한 장."""
    if not series_map:
        return ""
    alls = [v for s in series_map.values() for v in s]
    if not alls:
        return ""
    lo, hi = min(alls), max(alls)
    rng = (hi - lo) or 1.0
    parts = [f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}">']
    # 가로 격자
    for k in range(5):
        y = 10 + k * (h - 30) / 4
        val = hi - k * rng / 4
        parts.append(f'<line x1="44" y1="{y:.1f}" x2="{w-8}" y2="{y:.1f}" stroke="#e5e7eb"/>')
        parts.append(f'<text x="4" y="{y+4:.1f}" font-size="10" fill="#9ca3af">{val:.0f}</text>')
    for name, vals in series_map.items():
        if len(vals) < 2:
            continue
        color = COLORS[list(series_map).index(name) % len(COLORS)]
        step = (w - 56) / (len(vals) - 1)
        xy = [(44 + i * step, h - 20 - (v - lo) / rng * (h - 30)) for i, v in enumerate(vals)]
        d = " ".join(f"{x:.1f},{y:.1f}" for x, y in xy)
        parts.append(f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="1.8"/>')
    parts.append("</svg>")
    legend = " ".join(
        f'<span class="lg"><i style="background:{COLORS[i % len(COLORS)]}"></i>{n}</span>'
        for i, n in enumerate(series_map))
    return "".join(parts) + f'<div class="legend">{legend}</div>'


CSS = """
:root{--ink:#111827;--muted:#6b7280;--line:#e5e7eb;--bg:#f8fafc;--card:#fff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","Apple SD Gothic Neo","Malgun Gothic",sans-serif}
.wrap{max-width:1040px;margin:0 auto;padding:22px 16px 60px}
h1{font-size:21px;margin:0 0 2px}
h2{font-size:16px;margin:26px 0 10px}
.sub{color:var(--muted);font-size:13px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden;font-size:13.5px}
th,td{padding:8px 10px;text-align:right;border-bottom:1px solid var(--line)}
th:first-child,td:first-child{text-align:left}
th{background:#f1f5f9;font-weight:600;color:#334155;font-size:12.5px}
tr:last-child td{border-bottom:none}
.pos{color:#dc2626}.neg{color:#2563eb}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:12px 0}
.card h3{margin:0;font-size:15px}
.kv{display:flex;gap:18px;flex-wrap:wrap;margin:8px 0 4px;font-size:13px;color:#374151}
.kv b{font-weight:600}
.legend{font-size:12px;color:#475569;margin-top:6px}
.lg{display:inline-flex;align-items:center;gap:5px;margin-right:12px}
.lg i{width:14px;height:3px;border-radius:2px;display:inline-block}
.note{color:var(--muted);font-size:12.5px;margin-top:8px}
footer{margin-top:34px;color:var(--muted);font-size:12px;border-top:1px solid var(--line);padding-top:12px}
details summary{cursor:pointer;color:#334155;font-size:13px}
"""


def build(state, trades):
    names = [n for n in state.keys() if not n.startswith("_")]
    rows = []
    curves = {}
    live_days = 0
    for n in names:
        st = state[n]
        hist = st.get("equity_history") or []
        eq = hist[-1]["equity_krw"] if hist else st.get("capital_krw", 0)
        cap = st.get("capital_krw") or 1
        ret = eq / cap - 1 if cap else 0
        vals = [h["equity_krw"] for h in hist]
        live_days = max(live_days, len(vals))
        r30 = (vals[-1] / vals[-31] - 1) if len(vals) > 31 else (ret if len(vals) > 1 else None)
        dd = mdd(vals) if len(vals) > 1 else 0.0
        cash_w = (st.get("cash_krw", 0) / eq) if eq else 0
        curves[st.get("title") or n] = [round(v / cap * 100, 3) for v in vals] if cap else []
        rows.append((st.get("title") or n, eq, ret, r30, dd, len(st.get("positions", {})), cash_w))
    total = sum(r[1] for r in rows)
    total_cap = sum(state[n].get("capital_krw", 0) for n in names) or 1
    last_date = None
    for n in names:
        hist = state[n].get("equity_history") or []
        if hist:
            last_date = max(last_date or "", hist[-1]["date"])

    html = [f'<!doctype html><html lang="ko"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>US Paper Trading — 4 전략</title><style>{CSS}</style></head><body><div class="wrap">']
    html.append("<h1>🇺🇸 미국 주식 페이퍼 트레이딩 — 4 전략</h1>")
    html.append(f'<div class="sub">기준일 {last_date or "-"} · 모의(실제 주문 없음) · 전략당 초기자금 20,000,000원'
                f' · 갱신 {date.today().isoformat()}</div>')
    html.append(f'<div class="card"><div class="kv">'
                f'<span>총 평가금액 <b>{fmt_krw(total)}원</b></span>'
                f'<span>합계 수익률 <b class="{"pos" if total>=total_cap else "neg"}">{fmt_pct(total/total_cap-1)}</b></span>'
                f'<span>운용일수 <b>{live_days}일</b></span></div></div>')

    html.append("<h2>전략 요약</h2><table><tr><th>전략</th><th>평가금액(원)</th><th>시작 이후</th>"
                "<th>최근 30일</th><th>최대낙폭</th><th>보유</th><th>현금비중</th></tr>")
    for title, eq, ret, r30, dd, npos, cash_w in rows:
        cls = "pos" if ret >= 0 else "neg"
        html.append(f"<tr><td>{title}</td><td>{fmt_krw(eq)}</td>"
                    f'<td class="{cls}">{fmt_pct(ret)}</td><td>{fmt_pct(r30)}</td>'
                    f"<td>{fmt_pct(dd) if dd else '-'}</td><td>{npos}</td><td>{cash_w*100:.0f}%</td></tr>")
    html.append("</table>")

    html.append("<h2>자산곡선 (시작=100)</h2><div class='card'>" + big_chart(curves)
                + '<div class="note">각 전략을 초기자금 대비 지수로 정규화했습니다. 라이브 구간만 표시됩니다.</div></div>')

    for n in names:
        st = state[n]
        hist = st.get("equity_history") or []
        eq = hist[-1]["equity_krw"] if hist else st.get("capital_krw", 0)
        cap = st.get("capital_krw") or 1
        ret = eq / cap - 1 if cap else 0
        color = COLORS[names.index(n) % len(COLORS)]
        html.append(f'<div class="card"><h3>{st.get("title") or n}</h3>')
        html.append(f'<div class="kv"><span>평가 <b>{fmt_krw(eq)}원</b></span>'
                    f'<span>수익률 <b class="{"pos" if ret>=0 else "neg"}">{fmt_pct(ret)}</b></span>'
                    f'<span>현금 <b>{fmt_krw(st.get("cash_krw", 0))}원</b></span>'
                    f'<span>누적 체결 <b>{st.get("trades", 0)}건</b></span></div>')
        html.append(spark([h["equity_krw"] for h in hist], color))
        sig = st.get("last_signal") or {}
        if sig:
            simple = [f"{k}={v}" for k, v in sig.items() if not isinstance(v, (list, dict))]
            if isinstance(sig.get("picks"), list):
                simple.append(f"상위 {min(3, len(sig['picks']))}종목 " + ", ".join(p["symbol"] for p in sig["picks"][:3]))
            if isinstance(sig.get("above"), list):
                simple.append("SMA 위: " + (", ".join(sig["above"]) or "없음"))
            html.append(f'<div class="note">최근 신호: {"; ".join(simple) or "-"}</div>')
        pos = st.get("positions") or {}
        if pos:
            html.append("<table style='margin-top:10px'><tr><th>종목</th><th>주수</th><th>평가액(원)</th><th>비중</th></tr>")
            fx = st.get("_fx", 1) or 1
            marks = st.get("_marks") or {}
            rows_pos = []
            for sym, p in pos.items():
                v = p["shares"] * holding_price(p, marks, sym) * fx
                rows_pos.append((sym, p["shares"], v, v / eq if eq else 0))
            for sym, sh, v, w in sorted(rows_pos, key=lambda r: -r[2]):
                html.append(f"<tr><td>{sym}</td><td>{sh:,.4f}</td>"
                            f"<td>{fmt_krw(v)}</td><td>{w*100:.1f}%</td></tr>")
            html.append("</table>")
            stale = [sym for sym in pos if sym not in marks]
            if stale:
                html.append(f'<div class="note">기준일 종가 없음(마지막 체결가로 평가): {", ".join(stale)}</div>')
        else:
            html.append('<div class="note">보유 종목 없음(현금 100%)</div>')
        mine = [t for t in trades if t.get("strategy") == n][-8:]
        if mine:
            html.append("<details style='margin-top:10px'><summary>최근 체결 8건</summary><table>"
                        "<tr><th>날짜</th><th>종목</th><th>매매</th><th>주수</th><th>가격(USD)</th><th>금액(원)</th></tr>")
            for t in reversed(mine):
                side = "매수" if t["side"] == "BUY" else "매도"
                html.append(f"<tr><td>{t['date']}</td><td>{t['symbol']}</td><td>{side}</td>"
                            f"<td>{float(t['shares']):,.4f}</td><td>{float(t['price_usd']):,.2f}</td>"
                            f"<td>{fmt_krw(t['amount_krw'])}</td></tr>")
            html.append("</table></details>")
        html.append("</div>")

    html.append('<footer>모의투자입니다. 실제 주문·결제는 하지 않습니다. 체결가=조정종가(배당 재투자), '
                '수수료 0.25%·슬리피지 0.05%(매수·매도), 환전 스프레드 0.15%(편도), 소수점 주식 허용. '
                '과거 성과는 미래를 보장하지 않습니다.</footer>')
    html.append("</div></body></html>")
    return "".join(html)


def main():
    state = load_state()
    if not state:
        print("state/paper_state.json 없음 — 리포트를 만들지 않는다")
        return
    # 평가액 계산용 환율·기준일 종가를 상태에 심는다(보유 표시용).
    try:
        import data as D
        fx = D.load_cache("fx")
        prices = D.load_cache("prices")
        for st in state.values():
            hist = st.get("equity_history") or []
            if not hist:
                continue
            asof = hist[-1]["date"]
            if len(fx):
                s = fx["KRW=X"].loc[:asof].dropna()
                st["_fx"] = float(s.iloc[-1]) if len(s) else 1.0
            st["_marks"] = asof_marks((st.get("positions") or {}).keys(), prices, asof)
    except Exception as e:  # noqa: BLE001
        print(f"환율/종가 로드 생략: {e}")
    html = build(state, load_trades())
    os.makedirs(DOCS, exist_ok=True)
    with open(os.path.join(DOCS, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)
    last = None
    for st in state.values():
        hist = st.get("equity_history") or []
        if hist:
            last = max(last or "", hist[-1]["date"])
    if last:
        with open(os.path.join(DOCS, f"report_{last}.html"), "w", encoding="utf-8") as f:
            f.write(html)
    # 날짜별 사본은 최근 60개만 남긴다(리포지토리 비대화 방지)
    old = sorted(f for f in os.listdir(DOCS) if f.startswith("report_") and f.endswith(".html"))
    for f in old[:-60]:
        try:
            os.remove(os.path.join(DOCS, f))
        except OSError:
            pass
    open(os.path.join(DOCS, ".nojekyll"), "w").close()
    print(f"리포트 생성: docs/index.html ({len(html):,} bytes)")


if __name__ == "__main__":
    main()
