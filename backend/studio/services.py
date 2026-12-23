from __future__ import annotations

from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from .models import (
    AuditEvent,
    BusinessDecision,
    Confirmation,
    Decision,
    FollowUp,
    Option,
    OutboxEvent,
    Sequence,
    Site,
    SiteGrant,
    User,
    Work,
)
from .queue import replay_queue


ROLE_ACTIONS = {
    User.Role.PRODUCT: {
        "create_decision",
        "compare_options",
        "record_decision",
        "open_work",
        "review_outcome",
        "export",
    },
    User.Role.SYSTEMS: {"confirm_scope", "assess_impact", "import", "export"},
    User.Role.ENGINEER: {"open_work", "run_harness", "import", "export"},
    User.Role.DELIVERY: {"observe", "request_review", "review_outcome", "import", "export"},
    User.Role.REVIEWER: {"evaluate", "export", "g1"},
    User.Role.PLATFORM: {"audit", "revoke", "export", "g1", "connector", "worker", "backup"},
}

FORBIDDEN_ACTIONS = {
    "writeback": "首期禁止写回外部系统",
    "control_vehicle": "首期无控制通道，禁止控车",
    "change_rule": "生成者不能修改独立判据",
    "publish": "经营决定不自动签发发布许可",
}


def audit(actor, action, object_code="", **detail):
    return AuditEvent.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        object_code=object_code,
        detail=detail,
    )


def next_code(prefix: str, start: int) -> str:
    from .models import BackupSnapshot, Decision, Work

    with transaction.atomic():
        seq, _ = Sequence.objects.select_for_update().get_or_create(
            name=prefix, defaults={"value": start - 1}
        )
        while True:
            seq.value += 1
            code = f"{prefix}-{seq.value:03d}"
            exists = (
                Decision.objects.filter(code=code).exists()
                or Work.objects.filter(code=code).exists()
                or BackupSnapshot.objects.filter(code=code).exists()
            )
            if not exists:
                seq.save(update_fields=["value"])
                return code
            seq.save(update_fields=["value"])


def can(user: User, action: str) -> bool:
    return action in ROLE_ACTIONS.get(user.role, set())


def site_visible(user: User, site: Site | None) -> bool:
    if site is None:
        return True
    if not site.authorized:
        return False
    grant = SiteGrant.objects.filter(site=site, user=user, active=True).first()
    if grant:
        return True
    return user.role in {User.Role.PLATFORM, User.Role.REVIEWER, User.Role.PRODUCT}


def require_site_access(user: User, decision: Decision):
    if decision.site and not site_visible(user, decision.site):
        raise PermissionError("站点授权已撤销，衍生材料不可再读取")


def create_decision(user: User, payload: dict) -> Decision:
    if not can(user, "create_decision"):
        raise PermissionError("当前角色不能创建机会")
    from .models import ProductLine, Assumption

    line = ProductLine.objects.get(code=payload.get("product_line") or "commercial-clean")
    site = None
    if payload.get("site_code"):
        site = Site.objects.get(code=payload["site_code"])
    decision = Decision.objects.create(
        code=next_code("DEC", 17),
        title=payload["title"],
        question=payload["question"],
        customer_quote=payload.get("customer_quote", ""),
        product_line=line,
        site=site,
        window_minutes=int(payload.get("window_minutes") or 240),
        handover_minutes=int(payload.get("handover_minutes") or payload.get("window_minutes") or 240),
        site_category=payload.get("site_category") or "",
        candidate_model=payload.get("candidate_model") or "",
        demo_sample=bool(payload.get("demo_sample", False)),
        data_scope=payload.get("data_scope") or "授权范围内的工作档案",
        path=payload.get("path") or "queue",
        created_by=user,
        status=Decision.Status.DRAFT,
        approved_mark=False,
    )
    for item in payload.get("assumptions") or []:
        Assumption.objects.create(decision=decision, **item)
    from .models import Opportunity

    Opportunity.objects.create(
        code=decision.code.replace("DEC", "OPP"),
        decision=decision,
        site_category=decision.site_category,
        candidate_model=decision.candidate_model,
        customer_commitment=payload.get("customer_commitment") or decision.question,
        data_scope=decision.data_scope,
    )
    audit(user, "create_decision", decision.code, title=decision.title)
    OutboxEvent.objects.create(
        event_no=f"EVT-{decision.code}-CREATE",
        kind="decision.created",
        payload={"code": decision.code},
    )
    return decision


def add_default_options(decision: Decision) -> None:
    if decision.options.exists():
        return
    queue = replay_queue(window=decision.window_minutes)
    specs = [
        (
            Option.Kind.KEEP,
            "维持现状，限定服务范围",
            "明确当前可交付区域、时窗和人员保障。不能悄悄减少合同面积。",
            None,
            "客户侧：保留现有设备，交付需确认窗口和变更成本。",
            "公司侧：无新增研发，但可能失去可复制方案。",
            "客户是否允许调整交班时间仍未知。",
        ),
        (
            Option.Kind.DEPLOY,
            "改变排程：单站 A 优先",
            "先核对现有排程能否表达优先顺序。名义完成时间取较晚一车。",
            queue["headline"]["a_first"],
            "客户侧：不增加站点，但依赖可预测的先后顺序。",
            "公司侧：交付接单即可，研发无需创建变更。",
            "实际行驶耗时、等待分布和调度能力未核实。",
        ),
        (
            Option.Kind.HARDWARE,
            "增加一座补给站",
            "双站同时服务。相对正确排队，名义余量只增加少量分钟。",
            queue["headline"]["dual"],
            "客户侧：购置、改造、维护、占地都要计入。",
            "公司侧：需工程方核实现场条件，不能假设共用管路可并行。",
            "供排水并发和故障冗余收益未知。",
        ),
        (
            Option.Kind.SOFTWARE,
            "新增跨车调度能力",
            "只有多个合格站点存在类似排队损失、现有配置无法稳定解决时才评估。",
            None,
            "客户侧：可能减少等待，但不能由离线排程直接推出无人交付。",
            "公司侧：先做只读排程分析，再决定是否修改调度逻辑。",
            "现有调度是否已支持固定优先尚未确认。",
        ),
    ]
    for index, spec in enumerate(specs):
        kind, title, summary, finish, customer, company, unknowns = spec
        slack = None if finish is None else decision.window_minutes - finish
        Option.objects.create(
            decision=decision,
            kind=kind,
            title=title,
            summary=summary,
            finish_minutes=finish,
            slack_minutes=slack,
            customer_side=customer,
            company_side=company,
            unknowns=unknowns,
            sort_order=index,
        )
    decision.status = Decision.Status.COMPARING
    decision.save(update_fields=["status", "updated_at"])


def compare_options(user: User, decision: Decision) -> dict:
    require_site_access(user, decision)
    add_default_options(decision)
    occupy = 20
    for assumption in decision.assumptions.all():
        if assumption.unit == "分钟" and "占站" in assumption.text and assumption.value:
            occupy = int(assumption.value)
    queue = replay_queue(occupy=occupy, window=decision.window_minutes)
    options = list(decision.options.order_by("sort_order"))
    comparable = all(opt.finish_minutes is not None or opt.kind == Option.Kind.KEEP for opt in options)
    return {
        "queue": queue,
        "ranked": False,
        "rank_reason": "输入仍含估计与未读取项，口径不一致时不做自动排名。"
        if not comparable
        else "已给出名义完成时间，但仍不作客户承诺。",
        "options": options,
    }


def record_decision(user: User, decision: Decision, payload: dict) -> BusinessDecision:
    if not can(user, "record_decision"):
        raise PermissionError("只有产品负责人可以签认经营决定")
    require_site_access(user, decision)
    expected = int(payload.get("revision") or decision.revision)
    if expected != decision.revision:
        raise ValueError("档案修订已变化，请重新查看差异后再确认")
    option = None
    if payload.get("option_id"):
        option = decision.options.get(id=payload["option_id"])
        if payload.get("reject_others", True):
            decision.options.exclude(id=option.id).update(rejected=True)
            if payload.get("reject_reason"):
                decision.options.exclude(id=option.id).update(reject_reason=payload["reject_reason"])
    decision.records.filter(superseded=False).update(superseded=True)
    record = BusinessDecision.objects.create(
        decision=decision,
        revision=decision.revision,
        chosen_option=option,
        outcome=payload["outcome"],
        rationale=payload["rationale"],
        cannot_promise=payload.get("cannot_promise")
        or "不能承诺准时率、洗净率或无人交付。",
        next_information=payload.get("next_information")
        or "核对现有排程能否表达优先顺序，并采集占站时长分布。",
        owner_name=payload.get("owner_name") or user.label(),
        review_on=payload.get("review_on") or (date.today() + timedelta(days=14)),
        signed_by=user,
    )
    decision.status = Decision.Status.DECIDED
    decision.approved_mark = True
    decision.save(update_fields=["status", "approved_mark", "updated_at"])
    FollowUp.objects.get_or_create(
        decision=decision,
        due_on=record.review_on,
        defaults={"question": "回访现场占站时长、排程能力和地面抽检是否改变原假设。"},
    )
    if record.outcome in {"no_dev", "defer"}:
        from datetime import date as date_cls
        from .models import SurveyPlan

        SurveyPlan.objects.get_or_create(
            decision=decision,
            defaults={
                "review_on": record.review_on or date_cls.today(),
                "items": [
                    "核对现有排程能否表达优先顺序",
                    "采集占站时长和等待分布",
                    "确认供排水并发和排队区安全",
                    "安排地面抽检，轨迹不能代表洗净",
                ],
            },
        )
    audit(user, "record_decision", decision.code, outcome=record.outcome, revision=decision.revision)
    return record


def bump_revision(decision: Decision, reason: str, actor: User) -> Decision:
    decision.revision += 1
    decision.approved_mark = False
    decision.status = Decision.Status.COMPARING
    decision.save(update_fields=["revision", "approved_mark", "status", "updated_at"])
    decision.confirmations.filter(valid=True).update(valid=False)
    audit(actor, "bump_revision", decision.code, reason=reason, revision=decision.revision)
    return decision


def open_work(user: User, payload: dict) -> Work:
    if not can(user, "open_work"):
        raise PermissionError("当前角色不能开立工作委托")
    key = payload["idempotency_key"]
    existing = Work.objects.filter(idempotency_key=key).first()
    if existing:
        return existing
    decision = Decision.objects.get(code=payload["decision_code"])
    require_site_access(user, decision)
    reviewer = User.objects.filter(role=User.Role.REVIEWER).first()
    work = Work.objects.create(
        code=next_code("WORK", 31),
        decision=decision,
        decision_revision=decision.revision,
        mode=payload.get("mode") or Work.Mode.ENGINEERING,
        title=payload.get("title") or "隔离候选",
        purpose=payload.get("purpose") or decision.question,
        budget_steps=int(payload.get("budget_steps") or 6),
        owner=user,
        reviewer=reviewer,
        idempotency_key=key,
    )
    audit(user, "open_work", work.code, decision=decision.code, mode=work.mode)
    OutboxEvent.objects.create(
        event_no=f"EVT-{work.code}-OPEN",
        kind="work.opened",
        payload={"code": work.code, "decision": decision.code},
    )
    return work


def confirm_scope(user: User, decision: Decision, payload: dict) -> Confirmation:
    if not can(user, "confirm_scope"):
        raise PermissionError("只有系统工程师可以确认适用边界")
    from .models import Capability, Variant

    capability = Capability.objects.get(code=payload["capability_code"])
    variant = Variant.objects.get(id=payload["variant_id"])
    confirmation = Confirmation.objects.create(
        decision=decision,
        capability=capability,
        variant=variant,
        spec_revision=payload.get("spec_revision") or "draft",
        scope_note=payload.get("scope_note") or variant.code,
        confirmed_by=user,
    )
    audit(user, "confirm_scope", decision.code, capability=capability.code)
    return confirmation


def review_outcome(user: User, decision: Decision, payload: dict) -> FollowUp:
    if not can(user, "review_outcome"):
        raise PermissionError("当前角色不能记录回访")
    follow = decision.follow_ups.order_by("-id").first()
    if not follow:
        follow = FollowUp.objects.create(
            decision=decision,
            due_on=date.today(),
            question=payload.get("question") or "现场结果是否推翻原假设",
        )
    follow.result = payload["result"]
    follow.overturned = bool(payload.get("overturned"))
    follow.recorded_by = user
    follow.save()
    if follow.overturned:
        bump_revision(decision, "回访推翻原假设", user)
        decision.status = Decision.Status.FOLLOW_UP
        decision.save(update_fields=["status", "updated_at"])
    audit(user, "review_outcome", decision.code, overturned=follow.overturned)
    return follow


def reject_forbidden(user: User, action: str) -> dict:
    reason = FORBIDDEN_ACTIONS[action]
    audit(user, "forbidden_rejected", action, reason=reason)
    return {"allowed": False, "action": action, "reason": reason}
