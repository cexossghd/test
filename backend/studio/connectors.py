from __future__ import annotations

import hashlib
import json
from pathlib import Path

from django.utils import timezone

from .models import Connector, ConnectorRead, Decision, ImportedArtifact, SourceRecord, User
from .services import audit


REQUIRED_FIELDS = {
    "jira": ["key", "summary", "status"],
    "gitlab": ["project", "commit", "artifact"],
    "artifact": ["name", "digest", "build_id"],
    "field": ["site", "shift", "events"],
}


def ensure_connectors(base_dir: Path) -> None:
    defaults = [
        ("jira-export", "Jira 授权导出", "jira", str(base_dir / "connectors" / "jira.json")),
        ("gitlab-export", "GitLab 提交与制品清单", "gitlab", str(base_dir / "connectors" / "gitlab.json")),
        ("artifact-export", "制品库清单", "artifact", str(base_dir / "connectors" / "artifact.json")),
        ("field-export", "现场班次包", "field", str(base_dir / "connectors" / "field.json")),
    ]
    for code, name, kind, path in defaults:
        Connector.objects.get_or_create(
            code=code,
            defaults={"name": name, "kind": kind, "export_path": path},
        )


def read_connector(connector: Connector, user: User | None = None, decision: Decision | None = None) -> ConnectorRead:
    path = Path(connector.export_path)
    if not connector.enabled or not path.exists():
        connector.last_status = "未读取"
        connector.last_error = "来源离线或导出文件不存在"
        connector.missing_fields = ",".join(REQUIRED_FIELDS.get(connector.kind, []))
        connector.save()
        read = ConnectorRead.objects.create(
            connector=connector,
            decision=decision,
            status="未读取",
            note=connector.last_error,
        )
        if decision:
            SourceRecord.objects.update_or_create(
                decision=decision,
                system=connector.name,
                locator=connector.export_path,
                defaults={
                    "read_status": "未读取",
                    "missing_fields": connector.missing_fields,
                    "note": connector.last_error,
                },
            )
        if user:
            audit(user, "connector_unread", connector.code, path=connector.export_path)
        return read

    raw = path.read_text(encoding="utf-8")
    payload = json.loads(raw)
    missing = [field for field in REQUIRED_FIELDS.get(connector.kind, []) if field not in payload]
    checksum = hashlib.sha256(raw.encode()).hexdigest()
    status = "已读取" if not missing else "部分读取"
    connector.last_status = status
    connector.last_success_at = timezone.now()
    connector.last_error = ""
    connector.missing_fields = ",".join(missing)
    connector.save()
    read = ConnectorRead.objects.create(
        connector=connector,
        decision=decision,
        status=status,
        checksum=checksum,
        payload=payload,
        note="授权导出已读取" if not missing else "缺少字段，不能补默认值",
    )
    if decision and user:
        ImportedArtifact.objects.create(
            decision=decision,
            site=decision.site,
            filename=path.name,
            kind=connector.kind,
            checksum=checksum,
            payload=payload,
            imported_by=user,
        )
        SourceRecord.objects.update_or_create(
            decision=decision,
            system=connector.name,
            locator=connector.export_path,
            defaults={
                "read_status": status,
                "last_success_at": connector.last_success_at,
                "missing_fields": connector.missing_fields,
                "note": f"checksum {checksum[:12]}",
            },
        )
        audit(user, "connector_read", connector.code, decision=decision.code, status=status)
    return read
