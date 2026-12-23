from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from datetime import timedelta

from .models import AuditEvent, OutboxEvent, WorkerLease


def acquire_lease(name: str, holder: str, seconds: int = 30) -> bool:
    now = timezone.now()
    lease, created = WorkerLease.objects.get_or_create(
        name=name,
        defaults={"holder": holder, "expires_at": now + timedelta(seconds=seconds), "heartbeat_at": now},
    )
    if not created and lease.expires_at > now and lease.holder != holder:
        return False
    lease.holder = holder
    lease.expires_at = now + timedelta(seconds=seconds)
    lease.heartbeat_at = now
    lease.save()
    return True


def process_outbox(limit: int = 50) -> dict:
    processed = 0
    skipped = 0
    failed = 0
    events = list(OutboxEvent.objects.filter(processed=False).order_by("id")[:limit])
    for event in events:
        with transaction.atomic():
            locked = OutboxEvent.objects.select_for_update().get(id=event.id)
            if locked.processed:
                skipped += 1
                continue
            locked.attempts += 1
            try:
                AuditEvent.objects.create(
                    action="outbox_processed",
                    object_code=locked.event_no,
                    detail={"kind": locked.kind, "payload": locked.payload},
                )
                locked.processed = True
                locked.processed_at = timezone.now()
                locked.last_error = ""
                locked.save()
                processed += 1
            except Exception as exc:  # pragma: no cover - defensive
                locked.last_error = str(exc)[:240]
                locked.save(update_fields=["attempts", "last_error"])
                failed += 1
    return {
        "processed": processed,
        "skipped": skipped,
        "failed": failed,
        "pending": OutboxEvent.objects.filter(processed=False).count(),
    }
