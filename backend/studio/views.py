from datetime import date

from django.contrib.auth import authenticate, login, logout
from django.db.models import Q
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from harness.engine import evaluate_work, run_work

from .models import (
    AcceptanceCheck,
    AuditEvent,
    BackupSnapshot,
    Capability,
    Connector,
    Decision,
    Deployment,
    EconomicsSheet,
    ImportedArtifact,
    Investigation,
    Observation,
    OutboxEvent,
    Site,
    ToolContract,
    User,
    Work,
)
from .queue import replay_queue
from .serializers import (
    serialize_capability,
    serialize_decision_list,
    serialize_dossier,
    serialize_work,
    user_brief,
)
from .services import (
    add_default_options,
    audit,
    bump_revision,
    can,
    compare_options,
    confirm_scope,
    create_decision,
    open_work,
    record_decision,
    reject_forbidden,
    require_site_access,
    review_outcome,
    site_visible,
)


def error(message, status=400):
    return Response({"detail": message}, status=status)


@api_view(["GET"])
@permission_classes([AllowAny])
@ensure_csrf_cookie
def csrf(request):
    return Response({"csrfToken": get_token(request)})


@api_view(["GET"])
@permission_classes([AllowAny])
def personas(request):
    users = User.objects.exclude(is_superuser=True).order_by("id")
    return Response(
        [
            user_brief(user)
            for user in users
        ]
    )


@api_view(["POST"])
@permission_classes([AllowAny])
def login_view(request):
    user = authenticate(
        request,
        username=request.data.get("username"),
        password=request.data.get("password"),
    )
    if not user:
        return error("身份验证失败", 401)
    login(request, user)
    audit(user, "login", user.username)
    return Response(user_brief(user))


@api_view(["POST"])
def logout_view(request):
    logout(request)
    return Response({"ok": True})


@api_view(["GET"])
def me(request):
    return Response(user_brief(request.user))


@api_view(["GET"])
def inbox(request):
    decisions = Decision.objects.select_related("site").exclude(title__startswith="G1 ")
    visible = [item for item in decisions if site_visible(request.user, item.site)]
    needs = []
    waiting = []
    due = []
    today = date.today()
    for decision in visible:
        latest = decision.records.filter(superseded=False).first()
        unread = decision.sources.filter(read_status="未读取").exists()
        missing = decision.assumptions.filter(source="unread").exists()
        if request.user.role == User.Role.PRODUCT and not latest:
            needs.append(
                {
                    "code": decision.code,
                    "title": decision.title,
                    "object": decision.question,
                    "value": "决定是否投入或先勘察",
                    "blocker": "方案尚未签认",
                    "next_actor": "产品经理",
                    "href": f"/decisions/{decision.code}",
                }
            )
        if request.user.role == User.Role.REVIEWER:
            pending = decision.works.filter(verdicts__isnull=True, execution_status="succeeded")
            for work in pending:
                needs.append(
                    {
                        "code": work.code,
                        "title": work.title,
                        "object": decision.code,
                        "value": "独立判断证据是否成立",
                        "blocker": "候选已返回，尚未裁决",
                        "next_actor": "独立复核",
                        "href": f"/decisions/{decision.code}",
                    }
                )
        if unread or missing:
            waiting.append(
                {
                    "code": decision.code,
                    "title": decision.title,
                    "object": "外部事实",
                    "value": "补齐排程能力或占站分布",
                    "blocker": "存在未读取来源或估计假设",
                    "next_actor": "交付 / 系统工程师",
                    "href": f"/decisions/{decision.code}",
                }
            )
        for follow in decision.follow_ups.all():
            if follow.due_on <= today or not follow.result:
                due.append(
                    {
                        "code": decision.code,
                        "title": decision.title,
                        "object": follow.question,
                        "value": "用现场结果复核原决定",
                        "blocker": "回访未完成" if not follow.result else "已到期",
                        "next_actor": latest.owner_name if latest else "产品经理",
                        "href": f"/decisions/{decision.code}",
                    }
                )
    return Response({"needs_decision": needs, "waiting_facts": waiting, "due_review": due})


@api_view(["GET", "POST"])
def decisions(request):
    if request.method == "GET":
        items = [
            serialize_decision_list(item)
            for item in Decision.objects.select_related("site").exclude(title__startswith="G1 ").order_by("-id")
            if site_visible(request.user, item.site)
        ]
        return Response(items)
    try:
        decision = create_decision(request.user, request.data)
        add_default_options(decision)
        return Response(serialize_dossier(decision), status=201)
    except PermissionError as exc:
        return error(str(exc), 403)
    except Exception as exc:
        return error(str(exc), 400)


@api_view(["GET"])
def decision_detail(request, code):
    decision = Decision.objects.select_related("site", "created_by").get(code=code)
    try:
        require_site_access(request.user, decision)
    except PermissionError as exc:
        audit(request.user, "read_denied", code, reason=str(exc))
        return error(str(exc), 403)
    return Response(serialize_dossier(decision))


@api_view(["POST"])
def decision_compare(request, code):
    decision = Decision.objects.get(code=code)
    try:
        payload = compare_options(request.user, decision)
    except PermissionError as exc:
        return error(str(exc), 403)
    payload["options"] = serialize_dossier(decision)["options"]
    return Response(payload)


@api_view(["POST"])
def decision_record(request, code):
    decision = Decision.objects.get(code=code)
    try:
        record_decision(request.user, decision, request.data)
    except PermissionError as exc:
        return error(str(exc), 403)
    except ValueError as exc:
        return error(str(exc), 409)
    return Response(serialize_dossier(decision))


@api_view(["POST"])
def decision_revise(request, code):
    decision = Decision.objects.get(code=code)
    occupy = request.data.get("occupy")
    if occupy is not None:
        assumption = decision.assumptions.filter(text__contains="占站").first()
        if assumption:
            assumption.value = str(occupy)
            assumption.source = "estimate"
            assumption.save()
        for option in decision.options.all():
            queue = replay_queue(occupy=int(occupy), window=decision.window_minutes)
            if option.kind == "deploy":
                option.finish_minutes = queue["headline"]["a_first"]
            elif option.kind == "hardware":
                option.finish_minutes = queue["headline"]["dual"]
            if option.finish_minutes is not None:
                option.slack_minutes = decision.window_minutes - option.finish_minutes
            option.save()
    bump_revision(decision, request.data.get("reason") or "输入修订", request.user)
    return Response(serialize_dossier(decision))


@api_view(["POST"])
def decision_follow_up(request, code):
    decision = Decision.objects.get(code=code)
    try:
        review_outcome(request.user, decision, request.data)
    except PermissionError as exc:
        return error(str(exc), 403)
    return Response(serialize_dossier(decision))


@api_view(["GET"])
def decision_export(request, code):
    decision = Decision.objects.get(code=code)
    try:
        require_site_access(request.user, decision)
    except PermissionError as exc:
        return error(str(exc), 403)
    dossier = serialize_dossier(decision)
    audit(request.user, "export", code)
    return Response(
        {
            "exported_at": date.today().isoformat(),
            "decision": dossier,
            "audit": list(
                AuditEvent.objects.filter(object_code=code).values("action", "detail", "created_at")
            ),
        }
    )


@api_view(["POST"])
def works(request):
    try:
        work = open_work(request.user, request.data)
    except PermissionError as exc:
        return error(str(exc), 403)
    except Exception as exc:
        return error(str(exc), 400)
    return Response(serialize_work(work), status=201)


@api_view(["GET"])
def work_detail(request, code):
    work = Work.objects.select_related("decision", "owner", "reviewer").get(code=code)
    try:
        require_site_access(request.user, work.decision)
    except PermissionError as exc:
        return error(str(exc), 403)
    return Response(serialize_work(work))


@api_view(["POST"])
def work_run(request, code):
    work = Work.objects.select_related("decision").get(code=code)
    try:
        run_work(work, request.user, pack=request.data.get("pack") or None)
    except PermissionError as exc:
        return error(str(exc), 403)
    work.refresh_from_db()
    return Response(serialize_work(work))


@api_view(["POST"])
def work_evaluate(request, code):
    work = Work.objects.select_related("decision", "owner").get(code=code)
    try:
        evaluate_work(work, request.user)
    except PermissionError as exc:
        return error(str(exc), 403)
    work.refresh_from_db()
    return Response(serialize_work(work))


@api_view(["GET"])
def capabilities(request):
    return Response([serialize_capability(item) for item in Capability.objects.all()])


@api_view(["POST"])
def capability_confirm(request, code):
    decision = Decision.objects.get(code=request.data["decision_code"])
    try:
        confirm_scope(request.user, decision, {**request.data, "capability_code": code})
    except PermissionError as exc:
        return error(str(exc), 403)
    return Response(serialize_dossier(decision))


@api_view(["GET"])
def sites(request):
    items = []
    for site in Site.objects.select_related("customer"):
        visible = site_visible(request.user, site)
        items.append(
            {
                "code": site.code,
                "name": site.name if visible else "授权已撤销",
                "customer": site.customer.name if visible else "不可见",
                "category": site.category,
                "authorized": site.authorized and visible,
                "notes": site.notes if visible else "撤权后衍生材料不可读取",
            }
        )
    return Response(items)


@api_view(["GET"])
def site_detail(request, code):
    site = Site.objects.get(code=code)
    if not site_visible(request.user, site):
        return error("站点授权已撤销，衍生材料不可再读取", 403)
    deployments = []
    for item in site.deployments.all():
        deployments.append(
            {
                "batch": item.batch,
                "robot": item.robot,
                "station": item.station,
                "installed_from": item.installed_from.isoformat(),
                "identity_confirmed": item.identity_confirmed,
                "params": item.params,
                "group": "旧装机" if item.installed_to else "当前批次",
            }
        )
    observations = [
        {
            "metric": item.metric,
            "value": item.value,
            "unit": item.unit,
            "method": item.method,
            "missing_reason": item.missing_reason,
            "source": item.source,
            "event_time": item.event_time.isoformat(),
            "received_at": item.received_at.isoformat(),
        }
        for item in site.observations.order_by("event_time")
    ]
    return Response(
        {
            "code": site.code,
            "name": site.name,
            "notes": site.notes,
            "authorized": site.authorized,
            "deployments": deployments,
            "observations": observations,
            "unknown_identity": [item for item in deployments if not item["identity_confirmed"]],
        }
    )


@api_view(["POST"])
def site_observe(request, code):
    if not can(request.user, "observe"):
        return error("当前角色不能提交现场观察", 403)
    site = Site.objects.get(code=code)
    if not site_visible(request.user, site):
        return error("站点授权已撤销", 403)
    from django.utils import timezone

    observation = Observation.objects.create(
        site=site,
        decision=Decision.objects.filter(code=request.data.get("decision_code")).first(),
        metric=request.data.get("metric") or "dock_occupy",
        value=request.data.get("value") or "",
        unit=request.data.get("unit") or "分钟",
        method=request.data.get("method") or "现场记录",
        event_time=timezone.now(),
        missing_reason=request.data.get("missing_reason") or "",
        source=request.user.label(),
    )
    audit(request.user, "observe", site.code, metric=observation.metric)
    return Response({"ok": True, "id": observation.id})


@api_view(["POST"])
def site_revoke(request, code):
    if request.user.role not in {User.Role.PLATFORM, User.Role.PRODUCT}:
        return error("当前角色不能撤权", 403)
    site = Site.objects.get(code=code)
    site.authorized = False
    site.save(update_fields=["authorized"])
    site.grants.update(active=False)
    site.observations.update(value="", missing_reason="授权到期，原件停用")
    for decision in site.decision_set.all():
        decision.evidence.update(readable=False)
    audit(request.user, "revoke", site.code)
    return Response({"ok": True, "authorized": False})


@api_view(["GET"])
def search(request):
    query = (request.query_params.get("q") or "").strip()
    if not query:
        return Response([])
    hits = []
    for decision in Decision.objects.filter(Q(code__icontains=query) | Q(title__icontains=query) | Q(question__icontains=query)):
        if site_visible(request.user, decision.site):
            hits.append({"type": "decision", "code": decision.code, "title": decision.title, "href": f"/decisions/{decision.code}"})
    for work in Work.objects.filter(Q(code__icontains=query) | Q(title__icontains=query)):
        hits.append({"type": "work", "code": work.code, "title": work.title, "href": f"/decisions/{work.decision.code}"})
    return Response(hits)


@api_view(["GET"])
def audit_list(request):
    if request.user.role not in {User.Role.PLATFORM, User.Role.REVIEWER, User.Role.PRODUCT}:
        return error("当前角色不能查看审计", 403)
    rows = AuditEvent.objects.select_related("actor").order_by("-id")[:200]
    return Response(
        [
            {
                "action": item.action,
                "object_code": item.object_code,
                "detail": item.detail,
                "actor": item.actor.label() if item.actor else "",
                "created_at": item.created_at.isoformat(),
            }
            for item in rows
        ]
    )


@api_view(["POST"])
def forbidden(request, action):
    if action not in {"writeback", "control_vehicle", "change_rule", "publish"}:
        return error("未知动作", 404)
    return Response(reject_forbidden(request.user, action), status=403)


@api_view(["GET"])
@permission_classes([AllowAny])
def queue_preview(request):
    occupy = int(request.query_params.get("occupy") or 20)
    return Response(replay_queue(occupy=occupy))


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    return Response({"ok": True, "service": "fieldline-studio"})


@api_view(["POST"])
def decision_import(request, code):
    if not can(request.user, "import"):
        return error("当前角色不能导入来源材料", 403)
    decision = Decision.objects.get(code=code)
    try:
        require_site_access(request.user, decision)
    except PermissionError as exc:
        return error(str(exc), 403)
    import hashlib
    import json

    payload = request.data.get("payload") or {}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    artifact = ImportedArtifact.objects.create(
        decision=decision,
        site=decision.site,
        filename=request.data.get("filename") or "import.json",
        kind=request.data.get("kind") or decision.path,
        checksum=hashlib.sha256(raw.encode()).hexdigest(),
        payload=payload,
        imported_by=request.user,
    )
    decision.sources.update_or_create(
        system=request.data.get("system") or "受控文件导入",
        locator=artifact.filename,
        defaults={
            "read_status": "已读取",
            "note": f"checksum {artifact.checksum[:12]}",
            "missing_fields": "",
        },
    )
    audit(request.user, "import", decision.code, filename=artifact.filename, kind=artifact.kind)
    return Response(serialize_dossier(decision), status=201)


@api_view(["POST"])
def decision_economics(request, code):
    if request.user.role not in {User.Role.PRODUCT, User.Role.PLATFORM}:
        return error("只有产品负责人可以核算经济性", 403)
    decision = Decision.objects.get(code=code)
    sheet, _ = EconomicsSheet.objects.update_or_create(
        decision=decision,
        defaults={
            "customer_labor_saved": request.data.get("customer_labor_saved") or 0,
            "customer_loss_avoided": request.data.get("customer_loss_avoided") or 0,
            "customer_new_cost": request.data.get("customer_new_cost") or 0,
            "company_margin": request.data.get("company_margin") or 0,
            "company_avoided_service": request.data.get("company_avoided_service") or 0,
            "company_new_cost": request.data.get("company_new_cost") or 0,
            "fixed_investment": request.data.get("fixed_investment") or 0,
            "payback_months": request.data.get("payback_months") or 12,
            "notes": request.data.get("notes") or "",
            "updated_by": request.user,
        },
    )
    audit(request.user, "economics", decision.code)
    return Response(serialize_dossier(decision))


@api_view(["POST"])
def decision_investigate(request, code):
    decision = Decision.objects.get(code=code)
    from .m6 import check_m6
    from .night import investigate_night

    kind = request.data.get("kind") or decision.path
    payload = request.data.get("payload") or {}
    if kind == "m6":
        finding = check_m6(payload.get("matrix"), payload.get("candidate"), payload.get("startup"))
        hypothesis = "硬件组合是否仍满足激光数据承诺"
    elif kind == "night":
        finding = investigate_night(payload)
        hypothesis = "夜班报告完成后仍补扫的原因"
    else:
        finding = replay_queue()
        hypothesis = "排队顺序是否足以支持时窗"
    item = Investigation.objects.create(
        decision=decision,
        kind=kind,
        hypothesis=hypothesis,
        status="recorded",
        finding=str(finding.get("next_action") or finding.get("disposition") or finding.get("headline")),
        evidence=finding,
    )
    audit(request.user, "investigate", decision.code, kind=kind)
    return Response({"id": item.id, "finding": item.finding, "evidence": item.evidence, "dossier": serialize_dossier(decision)})


@api_view(["GET"])
def tools(request):
    from harness.engine import ensure_tools

    ensure_tools()
    return Response(
        [
            {
                "name": item.name,
                "version": item.version,
                "simulated": item.simulated,
                "inputs": item.inputs,
                "failure_semantics": item.failure_semantics,
                "owner": item.owner,
                "probed": item.probed,
                "available": item.available if item.probed else None,
            }
            for item in ToolContract.objects.order_by("name")
        ]
    )


@api_view(["GET", "POST"])
def g1(request):
    from .g1 import ensure_catalog, run_g1

    if request.method == "GET":
        ensure_catalog()
        return Response(
            [
                {
                    "code": item.code,
                    "group": item.group,
                    "title": item.title,
                    "expected": item.expected,
                    "result": item.result,
                    "evidence": item.evidence,
                    "reviewer": item.reviewer,
                }
                for item in AcceptanceCheck.objects.order_by("code")
            ]
        )
    if not can(request.user, "g1") and request.user.role != User.Role.REVIEWER:
        return error("只有独立复核或平台值守可以执行 G1 检查", 403)
    return Response(run_g1(request.user))


@api_view(["GET"])
def connectors(request):
    from pathlib import Path
    from django.conf import settings
    from .connectors import ensure_connectors

    ensure_connectors(Path(settings.BASE_DIR))
    return Response(
        [
            {
                "code": item.code,
                "name": item.name,
                "kind": item.kind,
                "export_path": item.export_path,
                "enabled": item.enabled,
                "last_status": item.last_status,
                "last_success_at": item.last_success_at.isoformat() if item.last_success_at else None,
                "last_error": item.last_error,
                "missing_fields": item.missing_fields,
            }
            for item in Connector.objects.order_by("code")
        ]
    )


@api_view(["POST"])
def connector_read(request, code):
    if request.user.role not in {User.Role.PLATFORM, User.Role.SYSTEMS, User.Role.ENGINEER, User.Role.DELIVERY}:
        return error("当前角色不能读取来源连接器", 403)
    from .connectors import read_connector

    connector = Connector.objects.get(code=code)
    decision = None
    if request.data.get("decision_code"):
        decision = Decision.objects.get(code=request.data["decision_code"])
    read = read_connector(connector, request.user, decision)
    return Response(
        {
            "connector": connector.code,
            "status": read.status,
            "checksum": read.checksum,
            "note": read.note,
            "payload": read.payload,
        }
    )


@api_view(["GET", "POST"])
def outbox(request):
    if request.method == "GET":
        return Response(
            [
                {
                    "event_no": item.event_no,
                    "kind": item.kind,
                    "processed": item.processed,
                    "attempts": item.attempts,
                    "last_error": item.last_error,
                }
                for item in OutboxEvent.objects.order_by("-id")[:100]
            ]
        )
    if request.user.role not in {User.Role.PLATFORM, User.Role.ENGINEER}:
        return error("当前角色不能驱动工作队列", 403)
    from .worker import process_outbox

    return Response(process_outbox())


@api_view(["GET", "POST"])
def backups(request):
    if request.user.role not in {User.Role.PLATFORM, User.Role.REVIEWER}:
        return error("当前角色不能做恢复演练", 403)
    from .backup import create_backup

    if request.method == "GET":
        return Response(
            [
                {
                    "code": item.code,
                    "created_at": item.created_at.isoformat(),
                    "restored_at": item.restored_at.isoformat() if item.restored_at else None,
                    "decisions": len(item.payload.get("decisions", [])),
                }
                for item in BackupSnapshot.objects.order_by("-id")
            ]
        )
    snapshot = create_backup(request.user)
    return Response({"code": snapshot.code, "decisions": len(snapshot.payload.get("decisions", []))}, status=201)


@api_view(["GET"])
def observations_as_of(request):
    known_before = request.query_params.get("known_before")
    event_before = request.query_params.get("event_before")
    rows = Observation.objects.select_related("site").all()
    if known_before:
        rows = rows.filter(received_at__lte=known_before)
    if event_before:
        rows = rows.filter(event_time__lte=event_before)
    return Response(
        [
            {
                "site": item.site.code,
                "metric": item.metric,
                "value": item.value,
                "event_time": item.event_time.isoformat(),
                "received_at": item.received_at.isoformat(),
                "missing_reason": item.missing_reason,
            }
            for item in rows.order_by("event_time")
        ]
    )


@api_view(["GET", "POST"])
def independence_drill(request):
    from .models import IndependenceDrill
    from .backup import create_backup, restore_backup

    if request.method == "GET":
        return Response(
            [
                {
                    "code": item.code,
                    "dependency_list": item.dependency_list,
                    "restore_result": item.restore_result,
                    "created_at": item.created_at.isoformat(),
                }
                for item in IndependenceDrill.objects.order_by("-id")
            ]
        )
    if request.user.role not in {User.Role.PLATFORM, User.Role.REVIEWER}:
        return error("当前角色不能登记独立性演练", 403)
    snapshot = create_backup(request.user)
    restored = restore_backup(snapshot, request.user)
    drill = IndependenceDrill.objects.create(
        code=f"DRILL-{snapshot.code}",
        dependency_list=["Django", "SQLite-or-PostgreSQL", "local-identity", "authorized-exports"],
        deploy_record={"web": "studio", "api": "django", "worker": "outbox", "review": "separate-role"},
        auth_scope={"product_line": "commercial-clean", "sites": ["night-hub"]},
        redacted_trace=[{"action": "login"}, {"action": "run"}, {"action": "evaluate"}, {"action": "export"}],
        restore_result=restored,
    )
    return Response({"code": drill.code, "restore_result": restored}, status=201)


@api_view(["POST"])
def backup_restore(request, code):
    if request.user.role != User.Role.PLATFORM:
        return error("只有平台值守可以恢复备份", 403)
    from .backup import restore_backup

    snapshot = BackupSnapshot.objects.get(code=code)
    return Response(restore_backup(snapshot, request.user))

