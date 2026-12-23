"""Deterministic dual-robot dock queue calculator.

Design sample, not a customer measurement:
night window 0-240 min, both robots start together.
A needs 212 min net work, B needs 196 min.
Both must dock at minute 110 and occupy the station for `occupy` minutes.
Waiting does not consume battery. No travel, fault, or handover time.
"""

from __future__ import annotations


def _finish_single(first_work: int, second_work: int, dock_at: int, occupy: int) -> tuple[int, int]:
    first_remaining = first_work - dock_at
    second_remaining = second_work - dock_at
    first_finish = dock_at + occupy + first_remaining
    second_dock_start = dock_at + occupy
    second_finish = second_dock_start + occupy + second_remaining
    return first_finish, second_finish


def replay_queue(
    a_work: int = 212,
    b_work: int = 196,
    dock_at: int = 110,
    occupy: int = 20,
    window: int = 240,
    handover: int | None = None,
) -> dict:
    window = handover or window
    a_first_a, a_first_b = _finish_single(a_work, b_work, dock_at, occupy)
    b_first_b, b_first_a = _finish_single(b_work, a_work, dock_at, occupy)
    dual_a = dock_at + occupy + (a_work - dock_at)
    dual_b = dock_at + occupy + (b_work - dock_at)

    scenarios = {
        "single_a_first": {
            "label": "单站 · A 先",
            "a_finish": a_first_a,
            "b_finish": a_first_b,
            "makespan": max(a_first_a, a_first_b),
        },
        "single_b_first": {
            "label": "单站 · B 先",
            "a_finish": b_first_a,
            "b_finish": b_first_b,
            "makespan": max(b_first_a, b_first_b),
        },
        "dual_station": {
            "label": "双站 · 同时",
            "a_finish": dual_a,
            "b_finish": dual_b,
            "makespan": max(dual_a, dual_b),
        },
    }
    for item in scenarios.values():
        item["slack"] = window - item["makespan"]
        item["within_window"] = item["makespan"] <= window

    return {
        "assumptions": {
            "a_work": a_work,
            "b_work": b_work,
            "dock_at": dock_at,
            "occupy": occupy,
            "window": window,
            "waiting_allowed": True,
            "travel_fault_handover": 0,
        },
        "scenarios": scenarios,
        "headline": {
            "a_first": scenarios["single_a_first"]["makespan"],
            "b_first": scenarios["single_b_first"]["makespan"],
            "dual": scenarios["dual_station"]["makespan"],
        },
        "cannot_promise": [
            "单条理想时间线不能支持准时率、洗净率或无人化承诺",
            "尚未计入实际调度能力、排队区安全、供排水容量、远程干预和地面抽检",
        ],
        "disclaimer": "演算假设，不代表任何客户、机型实测或报价。",
    }
