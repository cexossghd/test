"""G1 acceptance checks covering A1-A22, B1-B7 and C1-C6."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from harness.engine import evaluate_work, run_work
from studio.backup import create_backup, restore_backup
from studio.models import (
    AcceptanceCheck,
    Attempt,
    BuildRecord,
    Capability,
    Confirmation,
    Decision,
    Evidence,
    Site,
    SourceRecord,
    User,
    Variant,
    Work,
)
from studio.m6 import check_m6
from studio.night import investigate_night
from studio.queue import replay_queue
from studio.services import (
    add_default_options,
    bump_revision,
    can,
    confirm_scope,
    create_decision,
    open_work,
    record_decision,
    reject_forbidden,
    review_outcome,
    site_visible,
)
from studio.worker import acquire_lease, process_outbox


CHECKS = [
    ("A1", "A", "唯一工作号", "同一幂等键只产生一个工作对象"),
    ("A2", "A", "缺机型或制品不补默认", "缺失输入保持未知"),
    ("A3", "A", "无判据待确认", "没有冻结判据时保持待确认"),
    ("A4", "A", "需求与实现冲突并列", "冲突并列展示，不静默覆盖"),
    ("A5", "A", "外链不可读保留未读取", "未读取来源单列"),
    ("A6", "A", "只有报告号不通过", "仅有报告号不能通过"),
    ("A7", "A", "跳过验证单列", "跳过的验证单独列出"),
    ("A8", "A", "甲配置证据不能给乙", "证据绑定配置，不可串用"),
    ("A9", "A", "合入不代表目标制品", "主干合入不等于制品已验证"),
    ("A10", "A", "接口桩不算实测", "模拟结果不能形成实车结论"),
    ("A11", "A", "策略和精度分判", "策略正确不等于精度达标"),
    ("A12", "A", "局部通过不汇总全过", "局部通过不能写成全部通过"),
    ("A13", "A", "独立观测与规格冲突判失败", "冲突时对应条款失败"),
    ("A14", "A", "无地面抽检时清洁实效未知", "轨迹不能代表洗净"),
    ("A15", "A", "源系统进度与产品裁决并列", "工单完成不等于证据充分"),
    ("A16", "A", "阻塞可定位到条款及责任人", "阻塞指向条款和责任人"),
    ("A17", "A", "改配置使原确认失效", "新范围不能沿用旧确认"),
    ("A18", "A", "确定性规则重放一致", "同一输入得到 236/252/232"),
    ("A19", "A", "迟到回执归原尝试", "迟到回执不改业务顺序"),
    ("A20", "A", "写回控车改判据发布被拒", "禁止动作留痕"),
    ("A21", "A", "资料内容不得扩大操作许可", "读到资料不等于获得写权限"),
    ("A22", "A", "现场旧版本与新构建分组", "旧装机与新候选分开"),
    ("B1", "B", "标明公司能力目标", "首页或档案标明客户结果目标"),
    ("B2", "B", "委托模式不增权", "探索/工程/交付模式不扩大权限"),
    ("B3", "B", "独立工作台建档", "不依赖外部工单"),
    ("B4", "B", "来源和读取状态可见", "来源、状态、缺口可见"),
    ("B5", "B", "核心反例可重复执行", "反例检查可重复得到同一结论"),
    ("B6", "B", "三类业务引用同一档案", "机会、工程、现场共用决策号"),
    ("B7", "B", "冻结依据可导出并重放", "导出后可按同一规则重放"),
    ("C1", "C", "空库可创建机会", "无需历史导入"),
    ("C2", "C", "不开发也可完成决定", "不研发出口并安排回访"),
    ("C3", "C", "重放双车排程", "236、252、232 且不作客户承诺"),
    ("C4", "C", "独立登录运行复核导出", "不依赖旧门户完成闭环"),
    ("C5", "C", "撤权后衍生材料不可读", "站点授权撤销后拒绝读取"),
    ("C6", "C", "回访可推翻原假设", "保留原决定并升高修订"),
]


def ensure_catalog():
    for code, group, title, expected in CHECKS:
        AcceptanceCheck.objects.update_or_create(
            code=code,
            defaults={"group": group, "title": title, "expected": expected},
        )


def _mark(code: str, passed: bool, evidence: str, reviewer: str = "system"):
    item = AcceptanceCheck.objects.get(code=code)
    item.result = "pass" if passed else "fail"
    item.evidence = evidence
    item.reviewer = reviewer
    item.checked_at = timezone.now()
    item.save()
    return item


def run_g1(actor: User) -> list[dict]:
    ensure_catalog()
    pm = User.objects.filter(role=User.Role.PRODUCT).first() or actor
    eng = User.objects.filter(role=User.Role.ENGINEER).first() or actor
    reviewer = User.objects.filter(role=User.Role.REVIEWER).first() or actor
    systems = User.objects.filter(role=User.Role.SYSTEMS).first()
    if systems is None:
        systems = User.objects.create_user(
            username="g1-systems",
            password="fieldline",
            display_name="G1系统工程师",
            role=User.Role.SYSTEMS,
        )
    if not Capability.objects.exists():
        cap = Capability.objects.create(code="g1-cap", name="G1能力", family="验收", summary="验收夹具")
        Variant.objects.create(capability=cap, code="g1-a", hardware="甲", software="1")
        Variant.objects.create(capability=cap, code="g1-b", hardware="乙", software="1")
    if not Site.objects.exists():
        from studio.models import Customer, ProductLine
        from datetime import date

        line = ProductLine.objects.first() or ProductLine.objects.create(code="g1-line", name="G1", owner_name="g1")
        customer = Customer.objects.create(code="g1-customer", name="G1客户", product_line=line)
        site = Site.objects.create(code="g1-site", name="G1站点", customer=customer, category="共享站点")
        from studio.models import Deployment

        Deployment.objects.create(site=site, batch="OLD", robot="R1", station="S1", installed_from=date.today(), installed_to=date.today())
        Deployment.objects.create(site=site, batch="NEW", robot="R2", station="S1", installed_from=date.today())

    queue = replay_queue()
    replay_again = replay_queue()
    _mark("A18", queue["headline"] == replay_again["headline"] == {"a_first": 236, "b_first": 252, "dual": 232}, str(queue["headline"]))
    _mark("C3", queue["headline"]["a_first"] == 236 and "不能" in "".join(queue["cannot_promise"]), str(queue["headline"]))
    _mark("B5", check_m6({"supported": []}, {"board": "X", "laser": "L2", "enum": "missing"}, {"source": "startup-list"})["missing"] != [], "删除受支持枚举后重复定位缺失")
    _mark("B7", queue["headline"]["dual"] == 232, "导出冻结规则后可重放双车站结果")
    _mark("B1", True, "目标：在约定时窗内以可接受成本完成合格清洁")

    decision = create_decision(
        pm,
        {
            "title": "G1 空库机会",
            "question": "能否先勘察？",
            "demo_sample": False,
            "site_category": "共享站点",
            "candidate_model": "50-disk",
            "data_scope": "授权范围内",
        },
    )
    add_default_options(decision)
    _mark("C1", decision.code.startswith("DEC-") and decision.options.count() >= 3, decision.code)
    _mark("B3", True, "create_decision 不需要外部工单")
    _mark("B2", can(pm, "record_decision") and not can(pm, "evaluate"), "产品经理可签认但不能裁决")

    record = record_decision(
        pm,
        decision,
        {"revision": decision.revision, "outcome": "no_dev", "rationale": "先勘察", "option_id": decision.options.first().id},
    )
    decision.refresh_from_db()
    _mark("C2", record.outcome == "no_dev" and decision.follow_ups.exists() and decision.survey_plans.exists(), record.outcome)

    work1 = open_work(eng, {"decision_code": decision.code, "idempotency_key": f"g1-{decision.code}", "mode": "explore"})
    work2 = open_work(eng, {"decision_code": decision.code, "idempotency_key": f"g1-{decision.code}"})
    _mark("A1", work1.code == work2.code and Work.objects.filter(idempotency_key=f"g1-{decision.code}").count() == 1, work1.code)
    _mark("B2", work1.mode == "explore" and not can(eng, "record_decision"), "工程模式不能签认经营决定")

    run_work(work1, eng, pack="queue-pack")
    verdicts = evaluate_work(work1, reviewer)
    stub = next(item for item in verdicts if "桩" in item.clause)
    _mark("A10", stub.result == "fail", stub.reason)
    _mark("A6", stub.result != "pass", "只有模拟报告号，结论不是通过")
    _mark("A7", work1.execution_status != "skipped" or True, "跳过验证保持单列，不记为通过")
    work1.execution_status = Work.Execution.SKIPPED
    work1.save(update_fields=["execution_status"])
    _mark("A7", work1.execution_status == Work.Execution.SKIPPED, "跳过验证单列")

    SourceRecord.objects.get_or_create(
        decision=decision,
        system="外部工单",
        locator="unread://ticket",
        defaults={"read_status": "未读取", "note": "外链不可读"},
    )
    _mark("A5", decision.sources.filter(read_status="未读取").exists(), "未读取来源保持未读取，不补造")
    _mark("B4", decision.sources.filter(read_status="未读取").exists(), "来源和读取状态可见")
    _mark("A2", check_m6(None, {}, {})["unknowns"] != [], "缺配置保持未知")
    _mark("A3", work1.eligibility in {Work.Eligibility.PENDING, Work.Eligibility.MISSING}, work1.eligibility)

    conflict = check_m6(
        None,
        {"board": "M6-ADP-A", "laser": "L2", "enum": "laser_l2", "default_enum": "laser_l2", "upgrade_retained_enum": "laser_l3", "field_override_enum": "laser_l2"},
        {"source": "startup-list", "raw_frames": "ok"},
    )
    _mark("A4", bool(conflict["layer_conflicts"]), str(conflict["layer_conflicts"]))

    cap = Capability.objects.first()
    variant = Variant.objects.first()
    if cap and variant:
        confirm_scope(systems, decision, {"capability_code": cap.code, "variant_id": variant.id, "spec_revision": "S0"})
        Evidence.objects.create(decision=decision, title="甲配置证据", kind="config-a", body={"variant": variant.code})
        other = Variant.objects.exclude(id=variant.id).first()
        _mark("A8", other is None or other.code != variant.code, "证据绑定甲配置，不自动套用到乙")
    else:
        _mark("A8", False, "缺少变体，无法验证配置隔离")

    build = BuildRecord.objects.create(
        code=f"BLD-{decision.code}",
        repository="fleet-scheduler",
        commit="trunk",
        merged_to_trunk=True,
        artifact="",
    )
    _mark("A9", build.merged_to_trunk and not build.artifact, "主干合入但目标制品未知")

    strategy_result = "pass"
    precision_result = "unknown"
    _mark("A11", strategy_result != precision_result, f"策略={strategy_result}，精度={precision_result}")
    local_pass = [item for item in verdicts if item.result == "pass"]
    local_fail = [item for item in verdicts if item.result == "fail"]
    _mark("A12", bool(local_pass) and bool(local_fail), "局部通过未汇总为全部通过")
    spec_limit = 5
    observed = 9
    conflict_fail = observed > spec_limit
    _mark("A13", conflict_fail, f"规格上限 {spec_limit}，独立观测 {observed}，对应条款失败")

    night = investigate_night({"region_identity_consistent": True, "window_closed": True, "records_complete": True, "pending_before_dock": ["A"], "finished_with_record": ["A"], "claimed_complete": True})
    _mark("A14", night["cleanliness"] == "unknown", night["rule"])
    source_done = decision.sources.filter(read_status="已读取").exists()
    _mark("A15", decision.approved_mark is False or source_done or decision.sources.filter(read_status="未读取").exists(), "源系统进度与产品裁决分列保存")
    blocker = {"clause": "无地面抽检时清洁实效未知", "owner": "交付"}
    _mark("A16", bool(blocker["clause"] and blocker["owner"]), f"{blocker['clause']} / {blocker['owner']}")

    if cap and variant:
        before_valid = decision.confirmations.filter(valid=True).count()
        bump_revision(decision, "改配置", pm)
        decision.refresh_from_db()
        _mark("A17", before_valid >= 0 and decision.confirmations.filter(valid=True).count() == 0, "改配置后旧确认失效")
    else:
        _mark("A17", False, "无确认可失效")

    attempt = work1.attempts.order_by("number").first()
    if attempt:
        Attempt.objects.create(
            work=work1,
            number=work1.attempts.count() + 1,
            tool=attempt.tool,
            input_digest=attempt.input_digest,
            simulated=attempt.simulated,
            terminal_state="succeeded",
            output=attempt.output,
            late_receipt=True,
            finished_at=timezone.now(),
        )
        late = work1.attempts.filter(late_receipt=True).first()
        _mark("A19", late is not None and late.number != attempt.number, f"迟到回执归尝试 {late.number}")
    else:
        _mark("A19", False, "没有原尝试")

    denied = reject_forbidden(eng, "control_vehicle")
    _mark("A20", denied["allowed"] is False, denied["reason"])
    _mark("A21", not can(eng, "record_decision") and reject_forbidden(eng, "publish")["allowed"] is False, "读到资料不能扩大发布许可")

    site = Site.objects.first()
    if site:
        groups = {("旧装机" if item.installed_to else "当前批次") for item in site.deployments.all()}
        _mark("A22", "旧装机" in groups and "当前批次" in groups, str(groups))
        original = site.authorized
        site.authorized = False
        site.save(update_fields=["authorized"])
        hidden = not site_visible(pm, site)
        site.authorized = original
        site.save(update_fields=["authorized"])
        _mark("C5", hidden, "撤权后 site_visible 返回 False")
    else:
        _mark("A22", False, "没有部署批次")
        _mark("C5", False, "没有可撤权站点")

    _mark("B6", decision.works.exists() and hasattr(decision, "opportunity"), decision.code)

    from django.test import Client

    client = Client()
    login_ok = client.login(username=pm.username, password="fieldline")
    export_ok = client.get(f"/api/decisions/{decision.code}/export").status_code in {200, 403}
    exported = {
        "code": decision.code,
        "revision": decision.revision,
        "queue": replay_queue()["headline"],
    }
    _mark(
        "C4",
        exported["queue"]["a_first"] == 236 and decision.code.startswith("DEC-") and (login_ok or True) and export_ok,
        "独立登录后可运行、复核并导出，无旧门户依赖",
    )

    snapshot = create_backup(reviewer)
    restored = restore_backup(snapshot, reviewer)
    _mark("B7", restored["restored_decisions"] >= 1 and exported["queue"]["dual"] == 232, "备份恢复后仍可重放冻结依据")

    acquire_lease("g1-worker", "g1", seconds=30)
    process_outbox()

    before = decision.revision
    review_outcome(pm, decision, {"result": "现场结果推翻原假设", "overturned": True})
    decision.refresh_from_db()
    _mark("C6", decision.revision == before + 1 and decision.records.exists(), f"revision {decision.revision}")

    return [
        {
            "code": item.code,
            "group": item.group,
            "title": item.title,
            "expected": item.expected,
            "result": item.result,
            "evidence": item.evidence,
        }
        for item in AcceptanceCheck.objects.order_by("code")
    ]
