# -*- coding: utf-8 -*-
"""전략 레지스트리."""
from . import gem, gtaa, trend200, lowvol20

STRATEGIES = [gem, gtaa, trend200, lowvol20]
BY_NAME = {s.NAME: s for s in STRATEGIES}


def all_symbols():
    """정액 전략들이 필요로 하는 종목(저변동성 유니버스 제외)."""
    out = []
    for s in STRATEGIES:
        if s.NAME == "lowvol20":
            continue
        for c in s.SYMBOLS:
            if c not in out:
                out.append(c)
    return out
