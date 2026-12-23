"""Night-shift completion investigation. Trajectory is not cleanliness."""

from __future__ import annotations


def investigate_night(payload: dict) -> dict:
    pending = set(payload.get("pending_before_dock") or [])
    finished = set(payload.get("finished_with_record") or [])
    exceptions = set(payload.get("authorized_exceptions") or [])
    claimed_complete = bool(payload.get("claimed_complete"))
    region_identity_consistent = bool(payload.get("region_identity_consistent"))
    window_closed = bool(payload.get("window_closed"))
    records_complete = bool(payload.get("records_complete"))
    ground_sample = payload.get("ground_sample")
    events = payload.get("events") or []

    unexplained = []
    disposition = "unknown"
    if region_identity_consistent and window_closed and records_complete:
        unexplained = sorted(pending - (finished | exceptions))
        if unexplained and claimed_complete:
            disposition = "fail"
        elif not unexplained:
            disposition = "pass"
        else:
            disposition = "unknown"
    else:
        disposition = "unknown"

    cleanliness = "unknown"
    if ground_sample in {"pass", "fail"}:
        cleanliness = ground_sample
    elif ground_sample in {None, "", "missing"}:
        cleanliness = "unknown"

    seen = {}
    duplicates = []
    for event in events:
        key = event.get("event_id")
        if not key:
            continue
        if key in seen:
            duplicates.append(key)
        seen[key] = event

    report_ok = payload.get("report_matches_events")
    trust_issue = bool(payload.get("customer_resweep")) and disposition == "pass" and cleanliness == "pass" and report_ok is True

    return {
        "disposition": disposition,
        "unexplained_regions": unexplained,
        "cleanliness": cleanliness,
        "duplicate_event_ids": sorted(set(duplicates)),
        "report_consistent": report_ok,
        "handover_trust_issue": trust_issue,
        "hypotheses": {
            "task_not_resumed": disposition == "fail",
            "ground_not_clean": cleanliness == "fail",
            "report_distorted": report_ok is False,
            "handover_distrust": trust_issue,
        },
        "rule": "无地面抽检时清洁实效未知。断网补传按事件身份去重，不能按接收顺序重建业务。",
    }
