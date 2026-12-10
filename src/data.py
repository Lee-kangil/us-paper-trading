# -*- coding: utf-8 -*-
"""가격 데이터 수집 (야후 파이낸스 차트 API v8 일봉, 조정종가).

- 조정종가(adjclose)는 배당·분할을 반영한 총수익 기준 가격이다. 모든 전략은 이 값을
  체결가·평가가로 쓴다(배당 재투자 가정).
- 1차: 야후(query1 → query2). 429가 잦아 요청 간격을 두고(약 0.5초) 재시도한다.
- 2차: 나스닥 공개 API(최근 10년, 배당 미반영 종가).
- 수집 결과는 data/cache/raw/{종목}.csv 에 개별 저장해 중단 후 재개할 수 있고,
  이를 모아 data/cache/prices.csv (날짜 × 종목) 로 캐시한다.
"""
import io
import json
import os
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(ROOT, "data", "cache")
RAW_DIR = os.path.join(CACHE_DIR, "raw")
# 짧은 UA를 쓴다. 브라우저 전체 UA(+sec-ch 헤더 없음)는 야후가 봇으로 보고 429를 준다.
UA = "Mozilla/5.0"

YAHOO = ("https://{host}.finance.yahoo.com/v8/finance/chart/{sym}"
         "?period1={p1}&period2={p2}&interval=1d&events=div%2Csplit")
NASDAQ = ("https://api.nasdaq.com/api/quote/{sym}/historical"
          "?assetclass={ac}&fromdate={f}&todate={t}&limit=9999")

CACHE_ROWS = 750          # 캐시에 남길 최근 거래일 수(약 3년)
MIN_INTERVAL = 0.45       # 요청 간 최소 간격(초)

_lock = threading.Lock()
_last_call = [0.0]


def _pace():
    with _lock:
        wait = MIN_INTERVAL - (time.time() - _last_call[0])
        if wait > 0:
            time.sleep(wait + random.uniform(0, 0.15))
        _last_call[0] = time.time()


def _http(url, timeout=30, tries=4, backoff=(4, 12, 30, 60)):
    last = None
    for i in range(tries):
        _pace()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(backoff[min(i, len(backoff) - 1)])
                continue
            if e.code in (404, 400):
                return None
            raise
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(backoff[min(i, len(backoff) - 1)])
    raise RuntimeError(f"HTTP 실패: {url} ({last})")


def _epoch(day):
    return int(pd.Timestamp(day, tz="UTC").timestamp())


def fetch_yahoo(symbol, start="2014-01-01", end=None):
    """야후 일봉 조정종가 Series (index=datetime.date). 실패 시 None."""
    p1, p2 = _epoch(start), (_epoch(end) if end else int(time.time()))
    q = urllib.parse.quote(symbol, safe="")
    for host in ("query1", "query2"):
        url = YAHOO.format(host=host, sym=q, p1=p1, p2=p2)
        try:
            raw = _http(url)
        except Exception as e:  # noqa: BLE001
            print(f"    [yahoo 실패] {symbol}@{host}: {e}")
            continue
        if not raw:
            continue
        try:
            js = json.loads(raw.decode("utf-8"))
            res = (js.get("chart") or {}).get("result")
            if not res:
                continue
            r = res[0]
            ts = r.get("timestamp") or []
            ind = r.get("indicators") or {}
            adj = (ind.get("adjclose") or [{}])[0].get("adjclose")
            cl = (ind.get("quote") or [{}])[0].get("close")
            vals = adj if adj else cl
            if not ts or not vals:
                continue
            off = int((r.get("meta") or {}).get("gmtoffset") or 0)
            idx = pd.to_datetime([t + off for t in ts], unit="s").normalize()
            s = pd.Series(vals, index=idx, dtype="float64")
            s = s[~s.index.duplicated(keep="last")].dropna().sort_index()
            s.index = pd.DatetimeIndex(s.index).date
            if len(s):
                return s
        except Exception as e:  # noqa: BLE001
            print(f"    [yahoo 파싱 실패] {symbol}: {e}")
    return None


def fetch_nasdaq(symbol, start="2016-12-01", end=None):
    """나스닥 공개 API 폴백 — 종가만(배당 미반영). 실패 시 None."""
    ac = "etf" if symbol in {"SPY", "AGG", "IWM", "QQQ", "VGK", "EWJ", "VWO",
                             "VNQ", "DBC", "GLD", "TLT"} else "stocks"
    f = pd.Timestamp(start).date().isoformat()
    t = (pd.Timestamp(end) if end else pd.Timestamp.today()).date().isoformat()
    try:
        raw = _http(NASDAQ.format(sym=symbol, ac=ac, f=f, t=t))
        if not raw:
            return None
        d = json.loads(raw.decode("utf-8"))
        rows = ((d.get("data") or {}).get("tradesTable") or {}).get("rows") or []
        if not rows:
            return None
        recs = []
        for r in rows:
            try:
                recs.append((pd.Timestamp(r["date"]).date(), float(str(r["close"]).replace("$", "").replace(",", ""))))
            except Exception:  # noqa: BLE001
                continue
        if not recs:
            return None
        s = pd.Series(dict(recs)).sort_index()
        s.index = pd.DatetimeIndex(s.index).date
        print(f"    [나스닥 폴백] {symbol} — 배당 미반영")
        return s[s.index >= pd.Timestamp(start).date()]
    except Exception as e:  # noqa: BLE001
        print(f"    [나스닥 실패] {symbol}: {e}")
        return None


def _safe(sym):
    return sym.replace("^", "_").replace("=", "_").replace("/", "_").replace(".", "-")


def raw_path(sym):
    return os.path.join(RAW_DIR, f"{_safe(sym)}.csv")


def read_raw(sym):
    p = raw_path(sym)
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p, index_col=0)
    if df.empty:
        return None
    df.index = pd.to_datetime(df.index)
    s = df.iloc[:, 0].astype("float64").dropna()
    s.index = pd.DatetimeIndex(s.index).date
    return s


def write_raw(sym, series):
    """개별 종목 파일에 이어 쓴다(최근 구간만 받았을 때 과거 이력을 날리지 않도록)."""
    os.makedirs(RAW_DIR, exist_ok=True)
    old = read_raw(sym)
    if old is not None and len(old):
        series = pd.concat([old, series])
        series = series[~series.index.duplicated(keep="last")].sort_index()
    pd.DataFrame({"adjclose": series}).to_csv(raw_path(sym), float_format="%.6g")


def fetch_series(symbol, start="2014-01-01", use_raw=True):
    if use_raw:
        s = read_raw(symbol)
        if s is not None and len(s):
            return s
    s = fetch_yahoo(symbol, start=start)
    if s is None:
        s = fetch_nasdaq(symbol, start=start)
    if s is not None and len(s):
        write_raw(symbol, s)
    return s


def fetch_panel(symbols, start="2014-01-01", workers=1, use_raw=True):
    """여러 종목 → 넓은 DataFrame (날짜 × 종목, 조정종가)."""
    out = {}
    todo = list(dict.fromkeys(symbols))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(fetch_series, s, start, use_raw): s for s in todo}
        done = 0
        for f in as_completed(futs):
            s = futs[f]
            done += 1
            try:
                ser = f.result()
            except Exception as e:  # noqa: BLE001
                print(f"    [수집 실패] {s}: {e}")
                ser = None
            if ser is not None and len(ser):
                out[s] = ser
            if done % 50 == 0:
                print(f"    ... {done}/{len(todo)}")
    if not out:
        return pd.DataFrame()
    df = pd.DataFrame(out)
    df.index = pd.to_datetime(df.index)
    return df.sort_index()


# ---------------------------------------------------------------- 캐시


def cache_path(kind):
    return os.path.join(CACHE_DIR, f"{kind}.csv")


def load_cache(kind):
    p = cache_path(kind)
    if not os.path.exists(p):
        return pd.DataFrame()
    df = pd.read_csv(p, index_col=0)
    df.index = pd.to_datetime(df.index)
    return df.sort_index()


def save_cache(kind, df, rows=CACHE_ROWS):
    os.makedirs(CACHE_DIR, exist_ok=True)
    if len(df) > rows:
        df = df.tail(rows)
    df = df.round(6)
    df.index.name = "date"
    tmp = cache_path(kind) + ".tmp"
    df.to_csv(tmp, float_format="%.6g")
    os.replace(tmp, cache_path(kind))


def update_cache(kind, symbols, start="2014-01-01", full=False, tail_days=10):
    """캐시 갱신 — 요청 종목만 최근 구간을 다시 받아 이어 붙이고, 없는 종목은 전 구간 수집."""
    old = load_cache(kind)
    if full or old.empty:
        fresh = fetch_panel(symbols, start=start)
        merged = fresh if not fresh.empty else old
    else:
        have = set(old.columns)
        missing = [s for s in symbols if s not in have]
        # 신호에 쓰는 최장 구간(12개월+60거래일)보다 길게 다시 받아, 배당 조정계수가
        # 바뀌어도 쓰는 구간 안에서는 한 가지 기준으로 이어지게 한다.
        fetch_from = (old.index.max() - pd.Timedelta(days=max(tail_days, 600))).date().isoformat()
        tail = fetch_panel([s for s in symbols if s in have], start=fetch_from,
                           use_raw=False) if symbols else pd.DataFrame()
        merged = old
        if not tail.empty:
            merged = pd.concat([old, tail])
            merged = merged[~merged.index.duplicated(keep="last")].sort_index()
        if missing:
            extra = fetch_panel(missing, start=start)
            if not extra.empty:
                merged = pd.concat([merged, extra])
                merged = merged[~merged.index.duplicated(keep="last")].sort_index()
    for c in symbols:
        if c not in merged.columns:
            merged[c] = pd.NA
    save_cache(kind, merged)
    return load_cache(kind)
