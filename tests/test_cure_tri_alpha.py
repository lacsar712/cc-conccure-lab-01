# -*- coding: utf-8 -*-
"""失败测甲：缺C块偷收浆 —— 主记录不得进正式集合，试块明细不得留残组。

命运择定（甲档）：缺块则整笔回滚，主记录与明细皆不动；
缺块码钉在浇筑详情，详情停在可补块；列表与详情同码。
"""
from __future__ import annotations

import pytest


def test_缺C块偷收浆_整笔回滚(缺C块偷收浆):
    fx = 缺C块偷收浆
    from db import connect
    from services import casts_svc

    before = casts_svc.summarize()["by_status"].get("正式", 0)

    with pytest.raises(ValueError) as exc:
        casts_svc.collect_slurry(
            {"cast_no": fx["cast_no"], "blocks": fx["blocks"]}, fx["actor"]
        )
    # 缺块码随错抛出
    assert fx["gap_code"] in str(exc.value)

    # 过关一：正式收浆条数不涨
    after = casts_svc.summarize()["by_status"].get("正式", 0)
    assert after == before

    # 过关三：试块明细无残组 —— 整笔回滚，A/B 也不许残留
    with connect() as conn:
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM cast_specimen WHERE cast_no=?",
            (fx["cast_no"],),
        ).fetchone()["c"]
    assert n == 0

    # 过关二：缺块码钉在浇筑详情（状态派生：应集−已录），且停在可补块
    detail = casts_svc.detail(fx["cast"]["id"])
    assert detail["gap_code"] == fx["state_gap_code"]
    assert detail["missing"] == fx["state_missing"]
    assert detail["suppliable"] is True

    # 列表与详情同码
    row = [r for r in casts_svc.list_items() if r["cast_no"] == fx["cast_no"]][0]
    assert row["gap_code"] == fx["state_gap_code"]

    # 明细凭证对账：跨表双写联查 —— 正式集合与明细集合互相印证
    with connect() as conn:
        formal_without_full = conn.execute(
            """
            SELECT COUNT(*) AS c FROM cast_batch cb
            WHERE cb.status='正式' AND (
              SELECT COUNT(DISTINCT cs.block_code) FROM cast_specimen cs
              WHERE cs.cast_no = cb.cast_no AND cs.block_code IN ('A','B','C')
            ) <> 3
            """
        ).fetchone()["c"]
        orphan_detail = conn.execute(
            """
            SELECT COUNT(*) AS c FROM cast_specimen cs
            WHERE NOT EXISTS (
              SELECT 1 FROM cast_batch cb
              WHERE cb.cast_no = cs.cast_no AND cb.status='正式'
            )
            """
        ).fetchone()["c"]
    assert formal_without_full == 0
    assert orphan_detail == 0


def test_齐套收浆_主记录与三行明细同事务进正式(缺C块偷收浆):
    """对照组：A/B/C 齐套时一笔成，主记录与三行明细同进正式集合。"""
    fx = 缺C块偷收浆
    from db import connect
    from services import casts_svc

    item = casts_svc.collect_slurry(
        {"cast_no": fx["cast_no"], "blocks": fx["full_blocks"]}, fx["actor"]
    )
    assert item["status"] == "正式"

    with connect() as conn:
        rows = conn.execute(
            "SELECT block_code FROM cast_specimen WHERE cast_no=? ORDER BY block_code",
            (fx["cast_no"],),
        ).fetchall()
    assert [r["block_code"] for r in rows] == ["A", "B", "C"]

    detail = casts_svc.detail(fx["cast"]["id"])
    assert detail["gap_code"] == ""
    assert detail["suppliable"] is False
