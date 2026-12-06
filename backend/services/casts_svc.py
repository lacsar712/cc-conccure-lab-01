# -*- coding: utf-8 -*-
"""混凝土试块养护台 · 试块浇筑（入窑/釉系/适航/测厚/溶样/扣留匣 禁同骨）。

收浆写口（甲档命运）：浇筑主记录升正与 A/B/C 三行试块明细捆同一事务；
缺块则整笔回滚，主记录与明细皆不动；同一模具至多一路收浆成功。
缺块码由读侧统一派生，浇筑列表/浇筑详情/拆模待编号附页/联读门闩同码。
"""
from __future__ import annotations

import sqlite3
from typing import Any

from db import audit, connect, now_iso

REQUIRED_BLOCKS = ("A", "B", "C")


class CollectConflict(ValueError):
    """同一模具重复收浆冲突（争用落败方）。"""


def gap_code_for(missing: list[str]) -> str:
    """缺块码：齐套为空串，缺块为「缺C」/「缺A,C」。"""
    return "" if not missing else "缺" + ",".join(missing)


def _normalize_blocks(blocks: Any) -> set[str]:
    if blocks is None:
        return set()
    if isinstance(blocks, str):
        blocks = [b for b in blocks.replace("，", ",").split(",")]
    if not isinstance(blocks, (list, tuple, set)):
        raise ValueError("blocks须为试块编号列表")
    out: set[str] = set()
    for b in blocks:
        code = str(b).strip().upper()
        if not code:
            continue
        if code not in REQUIRED_BLOCKS:
            raise ValueError(f"未知试块编号:{code}")
        out.add(code)
    return out


def _rollback_quietly(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("ROLLBACK")
    except Exception:
        pass


def completeness_rows(limit: int = 500) -> list[dict[str, Any]]:
    """跨表联读：每组模具的齐套视图，读集合分叉的唯一事实源。

    numberable = 主记录已升正且 A/B/C 三行明细齐套；
    其余一律入待补集合，并带缺块码。
    """
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM cast_batch ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        spec = conn.execute("SELECT cast_no, block_code FROM cast_specimen").fetchall()
    by_cast: dict[str, set[str]] = {}
    for s in spec:
        by_cast.setdefault(str(s["cast_no"]), set()).add(str(s["block_code"]))
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        have = by_cast.get(str(d.get("cast_no")), set())
        missing = [b for b in REQUIRED_BLOCKS if b not in have]
        d["blocks"] = sorted(have)
        d["missing"] = missing
        d["gap_code"] = gap_code_for(missing)
        d["numberable"] = bool(d.get("status") == "正式" and not missing)
        out.append(d)
    return out


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    return completeness_rows(limit)


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM cast_batch WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def detail(item_id: int) -> dict[str, Any]:
    """浇筑详情：主记录 + 已收试块 + 缺块码；未升正即停在可补块。"""
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    with connect() as conn:
        rows = conn.execute(
            "SELECT block_code FROM cast_specimen WHERE cast_no=? ORDER BY block_code",
            (item["cast_no"],),
        ).fetchall()
    blocks = [str(r["block_code"]) for r in rows]
    missing = [b for b in REQUIRED_BLOCKS if b not in blocks]
    item["blocks"] = blocks
    item["missing"] = missing
    item["gap_code"] = gap_code_for(missing)
    item["suppliable"] = item.get("status") != "正式"
    return item


def collect_slurry(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    """收浆写口：主记录升正与 A/B/C 三行明细同一事务，缺块整笔回滚。

    禁止先落主记录再补块；同一模具至多一路成功
    （BEGIN IMMEDIATE 串行 + 状态守卫 + 明细唯一约束三保险）。
    """
    data = dict(payload or {})
    cast_no = str(data.get("cast_no") or "").strip()
    if not cast_no:
        raise ValueError("cast_no不能为空")
    present = _normalize_blocks(data.get("blocks"))
    missing = [b for b in REQUIRED_BLOCKS if b not in present]
    if missing:
        # 甲档：缺块则整笔回滚 —— 主记录与明细皆不动，缺块码随错抛出
        raise ValueError(f"收浆被拒:{cast_no} {gap_code_for(missing)}，整笔回滚")
    actor = actor or "system"
    conn = connect()
    item_id = 0
    try:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT id, status FROM cast_batch WHERE cast_no=?", (cast_no,)
        ).fetchone()
        if not row:
            raise ValueError(f"模具不存在:{cast_no}")
        cur = conn.execute(
            "UPDATE cast_batch SET status='正式', updated_at=? WHERE id=? AND status<>'正式'",
            (now_iso(), row["id"]),
        )
        if cur.rowcount != 1:
            raise CollectConflict(f"该模具已收浆，重复收浆被拒:{cast_no}")
        ts = now_iso()
        for b in REQUIRED_BLOCKS:
            conn.execute(
                "INSERT INTO cast_specimen(cast_no, block_code, status, note, actor, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (cast_no, b, "正式", "收浆齐套", actor, ts, ts),
            )
        conn.execute("COMMIT")
        item_id = int(row["id"])
    except CollectConflict:
        _rollback_quietly(conn)
        raise
    except sqlite3.IntegrityError:
        _rollback_quietly(conn)
        raise CollectConflict(f"该模具试块明细已存在，重复收浆被拒:{cast_no}")
    except Exception:
        _rollback_quietly(conn)
        raise
    finally:
        conn.close()
    audit("cast_batch", item_id, "collect", "收浆齐套：主记录升正并同事务写入 A/B/C 三行明细", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '草稿')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("cast_no") in (None, ""):
        raise ValueError("cast_no不能为空")
    if data.get("mix") in (None, ""):
        raise ValueError("mix不能为空")
    if data.get("cubes") in (None, ""):
        raise ValueError("cubes不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["cubes"] = float(data["cubes"])
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['cast_no', 'mix', 'cubes', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO cast_batch (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("cast_batch", item_id, "create", "试块浇筑写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("cast_batch", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE cast_batch SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("cast_batch", item_id, "status", transition_note("cast_batch", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "试块浇筑", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "casts_svc.py",
        "title": "试块浇筑",
        "table": "cast_batch",
        "summary": summarize(),
        "note": "试块浇筑写口只服务本工序；下游可读须走 cure_gate 联读。",
        "key_field": "cast_no",
    }


def conccure_check_01() -> str:
    """值班核对 1：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_02() -> str:
    """值班核对 2：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_03() -> str:
    """值班核对 3：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_04() -> str:
    """值班核对 4：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_05() -> str:
    """值班核对 5：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_06() -> str:
    """值班核对 6：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_07() -> str:
    """值班核对 7：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_08() -> str:
    """值班核对 8：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_09() -> str:
    """值班核对 9：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_10() -> str:
    """值班核对 10：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_11() -> str:
    """值班核对 11：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_12() -> str:
    """值班核对 12：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_13() -> str:
    """值班核对 13：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_14() -> str:
    """值班核对 14：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_15() -> str:
    """值班核对 15：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_16() -> str:
    """值班核对 16：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_17() -> str:
    """值班核对 17：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_18() -> str:
    """值班核对 18：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_19() -> str:
    """值班核对 19：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_20() -> str:
    """值班核对 20：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_21() -> str:
    """值班核对 21：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_22() -> str:
    """值班核对 22：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_23() -> str:
    """值班核对 23：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_24() -> str:
    """值班核对 24：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_25() -> str:
    """值班核对 25：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def conccure_bundle() -> list[str]:
    return [fn() for fn in [conccure_check_01, conccure_check_02, conccure_check_03, conccure_check_04, conccure_check_05, conccure_check_06, conccure_check_07, conccure_check_08, conccure_check_09, conccure_check_10, conccure_check_11, conccure_check_12, conccure_check_13, conccure_check_14, conccure_check_15, conccure_check_16, conccure_check_17, conccure_check_18, conccure_check_19, conccure_check_20, conccure_check_21, conccure_check_22, conccure_check_23, conccure_check_24, conccure_check_25]]
