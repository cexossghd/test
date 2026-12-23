from __future__ import annotations

from django.utils import timezone

from .models import (
    BackupSnapshot,
    BusinessDecision,
    Decision,
    Evidence,
    FollowUp,
    SiteGrant,
    User,
    Work,
)
from .services import audit, next_code


def create_backup(user: User | None = None) -> BackupSnapshot:
    payload = {
        "decisions": [
            {
                "code": item.code,
                "title": item.title,
                "question": item.question,
                "revision": item.revision,
                "status": item.status,
                "path": item.path,
                "approved_mark": item.approved_mark,
            }
            for item in Decision.objects.all()
        ],
        "records": [
            {
                "decision": item.decision.code,
                "revision": item.revision,
                "outcome": item.outcome,
                "rationale": item.rationale,
                "superseded": item.superseded,
            }
            for item in BusinessDecision.objects.select_related("decision")
        ],
        "evidence": [
            {
                "decision": item.decision.code,
                "title": item.title,
                "kind": item.kind,
                "simulated": item.simulated,
                "readable": item.readable,
            }
            for item in Evidence.objects.select_related("decision")
        ],
        "works": [
            {
                "code": item.code,
                "decision": item.decision.code,
                "execution_status": item.execution_status,
                "eligibility": item.eligibility,
            }
            for item in Work.objects.select_related("decision")
        ],
        "follow_ups": [
            {
                "decision": item.decision.code,
                "question": item.question,
                "result": item.result,
                "overturned": item.overturned,
            }
            for item in FollowUp.objects.select_related("decision")
        ],
        "grants": [
            {
                "site": item.site.code,
                "user": item.user.username,
                "active": item.active,
            }
            for item in SiteGrant.objects.select_related("site", "user")
        ],
    }
    snapshot = BackupSnapshot.objects.create(
        code=next_code("BAK", 1),
        payload=payload,
        created_by=user,
    )
    if user:
        audit(user, "backup", snapshot.code, decisions=len(payload["decisions"]))
    return snapshot


def restore_backup(snapshot: BackupSnapshot, user: User | None = None) -> dict:
    restored_decisions = 0
    restored_works = 0
    restored_evidence = 0
    for item in snapshot.payload.get("decisions", []):
        decision = Decision.objects.filter(code=item["code"]).first()
        if not decision:
            continue
        decision.title = item["title"]
        decision.question = item["question"]
        decision.revision = item["revision"]
        decision.status = item["status"]
        decision.path = item.get("path") or decision.path
        decision.approved_mark = item["approved_mark"]
        decision.save()
        restored_decisions += 1

    for item in snapshot.payload.get("works", []):
        work = Work.objects.filter(code=item["code"]).first()
        if not work:
            continue
        work.execution_status = item["execution_status"]
        work.eligibility = item["eligibility"]
        work.save(update_fields=["execution_status", "eligibility"])
        restored_works += 1

    for item in snapshot.payload.get("evidence", []):
        evidence = Evidence.objects.filter(decision__code=item["decision"], title=item["title"], kind=item["kind"]).first()
        if not evidence:
            continue
        evidence.readable = item["readable"]
        evidence.simulated = item["simulated"]
        evidence.save(update_fields=["readable", "simulated"])
        restored_evidence += 1

    # Revoked grants stay revoked. Restore never reactivates an inactive grant.
    skipped_grants = 0
    for item in snapshot.payload.get("grants", []):
        grant = SiteGrant.objects.filter(site__code=item["site"], user__username=item["user"]).first()
        if grant and not grant.active:
            skipped_grants += 1

    snapshot.restored_at = timezone.now()
    snapshot.save(update_fields=["restored_at"])
    if user:
        audit(user, "restore", snapshot.code, decisions=restored_decisions, skipped_grants=skipped_grants)
    return {
        "code": snapshot.code,
        "restored_decisions": restored_decisions,
        "skipped_revoked_grants": skipped_grants,
        "pending_works": restored_works,
        "evidence_refs": restored_evidence,
    }
