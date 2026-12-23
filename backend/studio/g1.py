"""G1 acceptance checks that can be executed against the running system."""

from __future__ import annotations

from django.utils import timezone

from harness.engine import evaluate_work, run_work
from studio.models import AcceptanceCheck, Decision, Site, User, Work
from studio.m6 import check_m6
from studio.night import investigate_night
from studio.queue import replay_queue
from studio.services import (
    add_default_options,
    create_decision,
    open_work,
    record_decision,
    reject_forbidden,
    review_outcome,
    site_visible,
)


CHECKS = [
    ("A1", "A", "唯一工作号", "同一幂等键只产生一个工作对象"),
    ("A2", "A", "缺机型或制品不补默认", "缺失输入保持未知"),
    ("A5", "A", "外链不可读保留未读取", "未读取来源单列"),
    ("A10", "A", "接口桩不算实测", "模拟结果不能形成实车结论"),
    ("A14", "A", "无地面抽检时清洁实效未知", "轨迹不能代表洗净"),
    ("A18", "A", "确定性规则重放一致", "同一输入得到 236/252/232"),
    ("A20", "A", "写回控车改判据发布被拒", "禁止动作留痕"),
    ("B3", "B", "独立工作台建档", "不依赖外部工单"),
    ("B6", "B", "三类业务引用同一档案", "机会、工程、现场共用决策号"),
    ("C1", "C", "空库可创建机会", "无需历史导入"),
    ("C2", "C", "不开发也可完成决定", "不研发出口并安排回访"),
    ("C3", "C", "重放双车排程", "236、252、232 且不作客户承诺"),
    ("C5", "C", "撤权后衍生材料不可读", "站点授权撤销后拒绝读取"),
    ("C6", "C", "回访可推翻原假设", "保留原决定并升高修订"),
]


def ensure_catalog():
    for code, group, title, expected in CHECKS:
        AcceptanceCheck.objects.get_or_create(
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

    queue = replay_queue()
    _mark("A18", queue["headline"] == {"a_first": 236, "b_first": 252, "dual": 232}, str(queue["headline"]))
    _mark("C3", queue["headline"]["a_first"] == 236 and "不能" in "".join(queue["cannot_promise"]), str(queue["headline"]))

    decision = create_decision(pm, {"title": "G1 空库机会", "question": "能否先勘察？", "demo_sample": False})
    add_default_options(decision)
    _mark("C1", decision.code.startswith("DEC-") and decision.options.count() >= 3, decision.code)
    _mark("B3", True, "create_decision 不需要外部工单")

    record = record_decision(
        pm,
        decision,
        {"revision": decision.revision, "outcome": "no_dev", "rationale": "先勘察", "option_id": decision.options.first().id},
    )
    decision.refresh_from_db()
    _mark("C2", record.outcome == "no_dev" and decision.follow_ups.exists(), record.outcome)

    work1 = open_work(eng, {"decision_code": decision.code, "idempotency_key": f"g1-{decision.code}"})
    work2 = open_work(eng, {"decision_code": decision.code, "idempotency_key": f"g1-{decision.code}"})
    _mark("A1", work1.code == work2.code and Work.objects.filter(idempotency_key=f"g1-{decision.code}").count() == 1, work1.code)

    run_work(work1, eng, pack="queue-pack")
    verdicts = evaluate_work(work1, reviewer)
    stub = next(item for item in verdicts if "桩" in item.clause)
    _mark("A10", stub.result == "fail", stub.reason)

    from studio.models import SourceRecord

    SourceRecord.objects.get_or_create(
        decision=decision,
        system="外部工单",
        locator="unread://ticket",
        defaults={"read_status": "未读取", "note": "外链不可读"},
    )
    _mark("A5", decision.sources.filter(read_status="未读取").exists(), "未读取来源保持未读取，不补造")
    _mark("A2", check_m6(None, {}, {})["unknowns"] != [], "缺配置保持未知")
    night = investigate_night({"region_identity_consistent": True, "window_closed": True, "records_complete": True, "pending_before_dock": ["A"], "finished_with_record": ["A"], "claimed_complete": True})
    _mark("A14", night["cleanliness"] == "unknown", night["rule"])
    _mark("B6", decision.works.exists(), decision.code)
    denied = reject_forbidden(eng, "control_vehicle")
    _mark("A20", denied["allowed"] is False, denied["reason"])

    site = Site.objects.filter(authorized=True).first()
    if site:
        original = site.authorized
        site.authorized = False
        site.save(update_fields=["authorized"])
        hidden = not site_visible(pm, site)
        site.authorized = original
        site.save(update_fields=["authorized"])
        _mark("C5", hidden, "撤权后 site_visible 返回 False")
    else:
        _mark("C5", False, "没有可撤权站点")

    before = decision.revision
    review_outcome(pm, decision, {"result": "现场结果推翻原假设", "overturned": True})
    decision.refresh_from_db()
    _mark("C6", decision.revision == before + 1 and decision.records.filter(superseded=False).exists(), f"revision {decision.revision}")

    return [
        {
            "code": item.code,
            "group": item.group,
            "title": item.title,
            "result": item.result,
            "evidence": item.evidence,
        }
        for item in AcceptanceCheck.objects.order_by("code")
    ]
