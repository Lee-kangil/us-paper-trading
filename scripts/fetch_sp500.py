# -*- coding: utf-8 -*-
"""S&P500 구성종목 목록을 위키백과에서 받아 data/sp500.csv 로 저장한다.

실행: python scripts/fetch_sp500.py
"""
import os
import sys
import urllib.request

import pandas as pd
from bs4 import BeautifulSoup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from universe import to_yahoo  # noqa: E402

URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
UA = "Mozilla/5.0 (compatible; us-paper-trading/1.0; +https://github.com/Lee-kangil)"


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8", errors="replace")
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", id="constituents")
    if table is None:
        raise SystemExit("구성종목 표를 찾지 못했습니다")
    rows = []
    for tr in table.find_all("tr")[1:]:
        cells = [c.get_text(strip=True) for c in tr.find_all(["td", "th"])]
        if not cells or not cells[0]:
            continue
        rows.append({
            "symbol": cells[0],
            "security": cells[1] if len(cells) > 1 else "",
            "gics_sector": cells[2] if len(cells) > 2 else "",
            "gics_sub_industry": cells[3] if len(cells) > 3 else "",
            "date_added": cells[5] if len(cells) > 5 else "",
        })
    df = pd.DataFrame(rows)
    df["yahoo"] = df["symbol"].map(to_yahoo)
    out = os.path.join(ROOT, "data", "sp500.csv")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    df.to_csv(out, index=False)
    print(f"{len(df)}종목 저장 → {out} (기준 {pd.Timestamp.today().date()})")


if __name__ == "__main__":
    main()
