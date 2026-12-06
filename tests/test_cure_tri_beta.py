# -*- coding: utf-8 -*-
"""失败测乙：缺块凭证不得被 cure_gate 当成可编号绿。

读集合分叉：齐套组 → 拆模可编号；缺块组 → 待补集合（同码露出）。
"""
from __future__ import annotations

import pytest


def test_缺块凭证不得当可编号绿(缺C块偷收浆):
    fx = 缺C块偷收浆
    from services import casts_svc, cure_gate, demolds_svc

    # 偷收浆先被甲档拒掉（整笔回滚，正式集合零改动）
    with pytest.raises(ValueError):
        casts_svc.collect_slurry(
            {"cast_no": fx["cast_no"], "blocks": fx["blocks"]}, fx["actor"]
        )

    # 联读门闩：缺块凭证不得放绿，缺块码同码露出（状态派生口径）
    snap = cure_gate.snapshot(fx["cast_no"])
    checks = {c["title"]: c for c in snap["readiness"]["checks"]}
    gate = checks["收浆齐套"]
    assert gate["ok"] is False
    assert fx["state_gap_code"] in gate["detail"]

    # 拆模待编号附页：该组读不到可编号；待补集合与浇筑页同码
    appendix = demolds_svc.pending_marks()
    assert fx["cast_no"] not in [r["cast_no"] for r in appendix["numberable"]]
    pending = [r for r in appendix["pending"] if r["cast_no"] == fx["cast_no"]]
    assert pending and pending[0]["gap_code"] == fx["state_gap_code"]


def test_升正后拆模改读齐套组(缺C块偷收浆):
    """升正（齐套收浆）后：附页改读齐套组，门闩对该组放绿。"""
    fx = 缺C块偷收浆
    from services import casts_svc, cure_gate, demolds_svc

    casts_svc.collect_slurry(
        {"cast_no": fx["cast_no"], "blocks": fx["full_blocks"]}, fx["actor"]
    )

    appendix = demolds_svc.pending_marks()
    num = [r for r in appendix["numberable"] if r["cast_no"] == fx["cast_no"]]
    assert num and num[0]["gap_code"] == ""
    assert fx["cast_no"] not in [r["cast_no"] for r in appendix["pending"]]

    snap = cure_gate.snapshot(fx["cast_no"])
    checks = {c["title"]: c for c in snap["readiness"]["checks"]}
    assert checks["收浆齐套"]["ok"] is True


def test_五页巡_联读链路不断(缺C块偷收浆):
    """五页巡：试块浇筑→拆模编号→标养入池→同条件养护→抗压破型 摘要皆可读。"""
    import auth
    import http_core

    auth.ensure_users()
    token = auth.login("dispatcher", "conccure")
    assert token
    for slug in ["casts", "demolds", "pools", "fields", "breaks"]:
        st, body, _ct, *_ = http_core.handle(
            "GET", f"/api/{slug}/summary", None, {"conccure_session": token}, {}
        )
        assert st == 200, (slug, st, body)
