from .models import (
    Assumption,
    Attempt,
    BusinessDecision,
    Capability,
    CapabilityState,
    Confirmation,
    Decision,
    Deployment,
    Evidence,
    FollowUp,
    Observation,
    Option,
    SourceRecord,
    Verdict,
    Work,
)
from .queue import replay_queue


def user_brief(user):
    if not user:
        return None
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.label(),
        "role": user.role,
        "role_label": user.get_role_display(),
        "title": user.title,
    }


def serialize_decision_list(decision: Decision) -> dict:
    latest = decision.records.filter(superseded=False).first()
    return {
        "code": decision.code,
        "title": decision.title,
        "question": decision.question,
        "status": decision.status,
        "status_label": decision.get_status_display(),
        "revision": decision.revision,
        "path": decision.path,
        "demo_sample": decision.demo_sample,
        "approved_mark": decision.approved_mark,
        "site": decision.site.name if decision.site else None,
        "site_code": decision.site.code if decision.site else None,
        "outcome": latest.outcome if latest else None,
        "review_on": latest.review_on.isoformat() if latest else None,
        "updated_at": decision.updated_at.isoformat(),
    }


def serialize_dossier(decision: Decision) -> dict:
    latest = decision.records.filter(superseded=False).select_related("chosen_option", "signed_by").first()
    occupy = 20
    for assumption in decision.assumptions.all():
        if "占站" in assumption.text and assumption.value:
            occupy = int(assumption.value)
    return {
        **serialize_decision_list(decision),
        "customer_quote": decision.customer_quote,
        "window_minutes": decision.window_minutes,
        "handover_minutes": decision.handover_minutes,
        "site_category": decision.site_category,
        "candidate_model": decision.candidate_model,
        "data_scope": decision.data_scope,
        "survey_plans": [
            {"items": item.items, "review_on": item.review_on.isoformat()}
            for item in decision.survey_plans.all()
        ],
        "created_by": user_brief(decision.created_by),
        "assumptions": [
            {
                "id": item.id,
                "text": item.text,
                "value": item.value,
                "unit": item.unit,
                "source": item.source,
                "source_label": item.get_source_display(),
                "note": item.note,
            }
            for item in decision.assumptions.all()
        ],
        "options": [
            {
                "id": item.id,
                "kind": item.kind,
                "kind_label": item.get_kind_display(),
                "title": item.title,
                "summary": item.summary,
                "finish_minutes": item.finish_minutes,
                "slack_minutes": item.slack_minutes,
                "customer_side": item.customer_side,
                "company_side": item.company_side,
                "unknowns": item.unknowns,
                "rejected": item.rejected,
                "reject_reason": item.reject_reason,
            }
            for item in decision.options.order_by("sort_order")
        ],
        "record": None
        if not latest
        else {
            "outcome": latest.outcome,
            "outcome_label": latest.get_outcome_display(),
            "rationale": latest.rationale,
            "cannot_promise": latest.cannot_promise,
            "next_information": latest.next_information,
            "owner_name": latest.owner_name,
            "review_on": latest.review_on.isoformat(),
            "signed_by": user_brief(latest.signed_by),
            "chosen_option_id": latest.chosen_option_id,
            "revision": latest.revision,
        },
        "works": [serialize_work(work) for work in decision.works.order_by("id")],
        "sources": [
            {
                "system": item.system,
                "locator": item.locator,
                "read_status": item.read_status,
                "missing_fields": item.missing_fields,
                "note": item.note,
            }
            for item in decision.sources.all()
        ],
        "evidence": [
            {
                "id": item.id,
                "title": item.title,
                "kind": item.kind,
                "simulated": item.simulated,
                "readable": item.readable,
                "body": item.body if item.readable else {"note": "授权已撤销，原件不可再读取"},
            }
            for item in decision.evidence.order_by("id")
        ],
        "follow_ups": [
            {
                "due_on": item.due_on.isoformat(),
                "question": item.question,
                "result": item.result,
                "overturned": item.overturned,
            }
            for item in decision.follow_ups.all()
        ],
        "confirmations": [
            {
                "capability": item.capability.name,
                "variant": item.variant.code,
                "spec_revision": item.spec_revision,
                "valid": item.valid,
                "scope_note": item.scope_note,
            }
            for item in decision.confirmations.select_related("capability", "variant")
        ],
        "queue": replay_queue(occupy=occupy, window=decision.window_minutes),
        "handoff": handoff_answers(decision, latest),
        "imports": [
            {
                "id": item.id,
                "filename": item.filename,
                "kind": item.kind,
                "checksum": item.checksum,
                "readable": item.readable,
                "imported_at": item.imported_at.isoformat(),
            }
            for item in decision.imports.order_by("-id")
        ],
        "investigations": [
            {
                "kind": item.kind,
                "hypothesis": item.hypothesis,
                "status": item.status,
                "finding": item.finding,
                "evidence": item.evidence,
            }
            for item in decision.investigations.all()
        ],
        "economics": _economics_payload(decision),
    }


def _economics_payload(decision: Decision):
    from .economics import evaluate_economics
    from .models import EconomicsSheet

    sheet = EconomicsSheet.objects.filter(decision=decision).first()
    if not sheet:
        return None
    raw = {
        "customer_labor_saved": float(sheet.customer_labor_saved),
        "customer_loss_avoided": float(sheet.customer_loss_avoided),
        "customer_new_cost": float(sheet.customer_new_cost),
        "company_margin": float(sheet.company_margin),
        "company_avoided_service": float(sheet.company_avoided_service),
        "company_new_cost": float(sheet.company_new_cost),
        "fixed_investment": float(sheet.fixed_investment),
        "payback_months": sheet.payback_months,
        "notes": sheet.notes,
    }
    raw["result"] = evaluate_economics(raw)
    return raw


def handoff_answers(decision: Decision, latest: BusinessDecision | None) -> dict:
    rejected = [item for item in decision.options.all() if item.rejected]
    return {
        "original_question": decision.question,
        "rejected": [
            {"title": item.title, "reason": item.reject_reason or "未被选中"}
            for item in rejected
        ],
        "next_information": latest.next_information if latest else "尚未决定下一笔钱买什么信息",
        "cannot_promise": latest.cannot_promise
        if latest
        else "资料不足，不能出现已批准标识，也不能对外承诺。",
        "reviewer": latest.owner_name if latest else "待指定",
        "review_on": latest.review_on.isoformat() if latest else None,
    }


def serialize_work(work: Work) -> dict:
    return {
        "code": work.code,
        "decision_code": work.decision.code,
        "title": work.title,
        "mode": work.mode,
        "mode_label": work.get_mode_display(),
        "purpose": work.purpose,
        "execution_status": work.execution_status,
        "execution_label": work.get_execution_status_display(),
        "eligibility": work.eligibility,
        "eligibility_label": work.get_eligibility_display(),
        "budget_steps": work.budget_steps,
        "owner": user_brief(work.owner),
        "reviewer": user_brief(work.reviewer),
        "attempts": [
            {
                "number": item.number,
                "tool": item.tool,
                "simulated": item.simulated,
                "terminal_state": item.terminal_state,
                "late_receipt": item.late_receipt,
                "output": item.output,
            }
            for item in work.attempts.order_by("number")
        ],
        "attempt_count": work.attempts.count(),
        "latest_attempts": [
            {
                "number": item.number,
                "tool": item.tool,
                "simulated": item.simulated,
                "terminal_state": item.terminal_state,
                "late_receipt": item.late_receipt,
                "output": item.output,
            }
            for item in work.attempts.order_by("number")[max(work.attempts.count() - 3, 0) :]
        ],
        "verdicts": [
            {
                "clause": item.clause,
                "result": item.result,
                "result_label": item.get_result_display(),
                "reason": item.reason,
                "counterexample": item.counterexample,
                "frozen_rule": item.frozen_rule,
                "superseded": item.superseded,
            }
            for item in work.verdicts.filter(superseded=False).order_by("id")
        ],
    }


def serialize_capability(capability: Capability) -> dict:
    columns = ["promised", "designed", "installed", "observed"]
    variants = []
    for variant in capability.variants.all():
        states = {item.column: item for item in capability.states.filter(variant=variant)}
        row = {"id": variant.id, "code": variant.code, "hardware": variant.hardware, "software": variant.software}
        mismatch = False
        values = []
        for column in columns:
            state = states.get(column)
            row[column] = {
                "value": state.value if state else "未知",
                "known": bool(state and state.known),
                "source": state.source if state else "",
            }
            values.append(row[column]["value"])
        mismatch = len(set(values)) > 1
        row["mismatch"] = mismatch
        variants.append(row)
    return {
        "code": capability.code,
        "name": capability.name,
        "family": capability.family,
        "summary": capability.summary,
        "specs": [
            {
                "revision": spec.revision,
                "applies_to": spec.applies_to,
                "clause": spec.clause,
                "signed_by": spec.signed_by,
            }
            for spec in capability.specs.all()
        ],
        "variants": variants,
    }
