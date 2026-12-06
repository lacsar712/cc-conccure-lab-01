# -*- coding: utf-8 -*-
"""共用夹具：缺C块偷收浆 —— 桥北三联模具只交 A/B 两块就点收浆。"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

# 会话级默认数据目录：保证 db 模块无论被谁先导入，落点都可写且与用例隔离
os.environ.setdefault("CONCCURE_DATA", tempfile.mkdtemp(prefix="conccure-it-"))

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


@pytest.fixture
def 缺C块偷收浆(tmp_path, monkeypatch):
    """桥北三联模 CAST-QB3L-01 草稿在册；收浆工只交 A/B（缺 C）就点收浆。

    命运择定（甲档）：缺块则整笔回滚，主记录与明细皆不动；
    读侧（浇筑列表/浇筑详情/拆模待编号附页/联读门闩）须同码露出「缺C」。
    """
    import db

    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "conccure.sqlite3")
    db.ensure_db()

    from services import casts_svc

    cast = casts_svc.create_item(
        {
            "cast_no": "CAST-QB3L-01",
            "mix": "MIX-QB-C50",
            "cubes": 3,
            "status": "草稿",
            "note": "桥北三联模台账",
        },
        "收浆工甲",
    )
    return {
        "cast": cast,
        "cast_no": "CAST-QB3L-01",
        "blocks": ["A", "B"],
        "full_blocks": ["A", "B", "C"],
        "missing": ["C"],
        # 提交口径：本次只交 A/B，所缺为 C —— 随拒绝错误抛出
        "gap_code": "缺C",
        # 状态口径：整笔回滚后台账零明细，读侧按「应集−已录」派生 —— 页面三处同码
        "state_gap_code": "缺A,B,C",
        "state_missing": ["A", "B", "C"],
        "actor": "收浆工甲",
    }
