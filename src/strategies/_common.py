# -*- coding: utf-8 -*-
"""전략 공통 헬퍼."""
import pandas as pd


def monthly_due(ctx, asof):
    """이번 달 첫 거래일 판단이 아직 안 끝났으면 True.

    달이 바뀌면 그 달 첫 거래일에 판단한다. 실행이 하루 밀려도(크론 지연·휴장)
    그 달 안에서 한 번만 판단하도록 '마지막 리밸런싱 달'을 기준으로 삼는다.
    """
    return ctx.get("last_rebal_month") != pd.Timestamp(asof).strftime("%Y-%m")
