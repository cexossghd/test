"""M6 laser enumeration checker. Offline only; does not change production start logic."""

from __future__ import annotations


DEFAULT_MATRIX = {
    "supported": [
        {"board": "M6-ADP-A", "laser": "L2", "enum": "laser_l2", "firmware": ">=3.4"},
        {"board": "M6-ADP-B", "laser": "L3", "enum": "laser_l3", "firmware": ">=3.6"},
    ]
}


def check_m6(matrix: dict | None, candidate: dict | None, startup: dict | None) -> dict:
    matrix = matrix or DEFAULT_MATRIX
    candidate = candidate or {}
    startup = startup or {}
    supported = matrix.get("supported") or []
    missing = []
    unknowns = []

    if not candidate:
        unknowns.append("候选配置缺失，不能补默认值")
    if not startup:
        unknowns.append("启动清单未读取")
    if startup.get("source") == "trunk-merge-only":
        unknowns.append("只有主干合入记录，制品状态未知")

    board = candidate.get("board")
    laser = candidate.get("laser")
    enum = candidate.get("enum")
    firmware = candidate.get("firmware")
    matched = [
        row
        for row in supported
        if row.get("board") == board and row.get("laser") == laser and row.get("enum") == enum
    ]
    if candidate and not matched:
        missing.append(
            {
                "board": board,
                "laser": laser,
                "enum": enum,
                "reason": "支持矩阵中没有该组合",
            }
        )
    if candidate and matched and firmware and matched[0].get("firmware") and firmware < matched[0]["firmware"].replace(">=", ""):
        missing.append({"firmware": firmware, "reason": "固件低于支持下限"})

    frames = startup.get("raw_frames")
    next_action = "保持观察"
    if missing:
        next_action = "定位缺失组合，不缩小影响范围"
    elif candidate and matched and frames == "interrupted":
        next_action = "配置齐备但原始帧中断，转供电、线束或器件调查"
    elif unknowns:
        next_action = "补齐未读取来源后再判断"

    false_block = bool(candidate and matched and not missing and startup.get("source") != "trunk-merge-only" and frames != "interrupted")
    return {
        "matched": bool(matched),
        "missing": missing,
        "unknowns": unknowns,
        "false_block": False if missing or unknowns else not false_block,
        "normal_combo_allowed": bool(matched) and not missing,
        "next_action": next_action,
        "removed_adapter_keeps_laser": candidate.get("adapter_removed") is True and candidate.get("laser_required", True),
    }
