# -*- coding: utf-8 -*-
"""争用失败测：桥北三联并发 —— 双会话抢同一模具收浆，至多一路成功。"""
from __future__ import annotations

import threading


def test_双会话抢同一模具_至多一路成功(缺C块偷收浆):
    fx = 缺C块偷收浆
    import auth
    import http_core
    from db import connect

    # 两名收浆工、两个会话，齐套 A/B/C 同时点收浆
    auth.ensure_users()
    with connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users(username, password, role) VALUES (?,?,?)",
            ("dispatcher2", "conccure", "dispatcher"),
        )
        conn.commit()
    tokens = [auth.login(u, "conccure") for u in ("dispatcher", "dispatcher2")]
    assert all(tokens)

    body = {"cast_no": fx["cast_no"], "blocks": fx["full_blocks"]}
    barrier = threading.Barrier(2)
    results: list[int] = []

    def hit(token: str) -> None:
        barrier.wait()
        st, _b, _ct, *_ = http_core.handle(
            "POST", "/api/casts/collect", body, {"conccure_session": token}, {}
        )
        results.append(st)

    threads = [threading.Thread(target=hit, args=(t,)) for t in tokens]
    for th in threads:
        th.start()
    for th in threads:
        th.join()

    # 至多一路成功（齐套请求必有一路成，另一路撞重复收浆）
    assert results.count(200) == 1
    assert all(s in (200, 409) for s in results)

    # 正式集合只进一笔，试块明细恰好三行、无残组无重行
    from services import casts_svc

    formal = [
        r
        for r in casts_svc.list_items()
        if r["cast_no"] == fx["cast_no"] and r["status"] == "正式"
    ]
    assert len(formal) == 1
    assert formal[0]["gap_code"] == ""
    with connect() as conn:
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM cast_specimen WHERE cast_no=?",
            (fx["cast_no"],),
        ).fetchone()["c"]
    assert n == 3
