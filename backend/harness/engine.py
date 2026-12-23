from __future__ import annotations

from django.utils import timezone

from studio.models import Attempt, Evidence, User, Verdict, Work
from studio.queue import replay_queue
from studio.services import audit

from .models import ActionPermit, HarnessRun

FROZEN_RULE = "queue-replay-v1"
ALLOWED_TOOLS = {
    "queue_replay": {"side_effect": False, "simulated": False},
    "config_diff": {"side_effect": False, "simulated": False},
    "stub_executor": {"side_effect": False, "simulated": True},
}


def permit(run: HarnessRun, action: str, user: User) -> ActionPermit:
    allowed = True
    reason = "只读隔离动作，已放行"
    if action in {"writeback", "control_vehicle", "publish", "change_rule"}:
        allowed = False
        reason = "动作超出首期许可"
    elif action not in ALLOWED_TOOLS and action != "stop":
        allowed = False
        reason = "未登记工具，可用性未知"
    elif user.role == User.Role.PRODUCT and action == "change_rule":
        allowed = False
        reason = "产品角色不能改判据"
    record = ActionPermit.objects.create(run=run, action=action, allowed=allowed, reason=reason)
    return record


def run_work(work: Work, user: User, pack: str = "queue-pack") -> HarnessRun:
    if user.role not in {User.Role.ENGINEER, User.Role.PRODUCT, User.Role.DELIVERY}:
        raise PermissionError("当前角色不能启动隔离执行")
    run = HarnessRun.objects.create(
        work=work,
        pack=pack,
        status="running",
        context={
            "decision": work.decision.code,
            "work": work.code,
            "revision": work.decision_revision,
            "mode": work.mode,
            "budget": work.budget_steps,
            "allowed_inputs": ["assumptions", "queue-sample"],
            "stop": ["budget", "conflict", "repeat-without-info"],
        },
    )
    work.execution_status = Work.Execution.RUNNING
    work.save(update_fields=["execution_status"])

    occupy = 20
    for assumption in work.decision.assumptions.all():
        if "占站" in assumption.text and assumption.value:
            occupy = int(assumption.value)

    steps = [
        ("queue_replay", lambda: replay_queue(occupy=occupy, window=work.decision.window_minutes)),
        (
            "config_diff",
            lambda: {
                "promised": "支持可配置优先顺序：未知",
                "designed": "主干存在调度代码",
                "installed": "实装未知",
                "observed": "现场排队未采集",
                "gap": "实现候选，实装未知",
            },
        ),
        (
            "stub_executor",
            lambda: {"report_id": "STUB-1", "note": "接口桩结果，强制标记为模拟"},
        ),
    ]

    outputs = []
    for index, (tool, producer) in enumerate(steps, start=1):
        if run.budget_used >= work.budget_steps:
            run.stop_reason = "预算用尽，已停止并保留补证问题"
            break
        gate = permit(run, tool, user)
        if not gate.allowed:
            continue
        payload = producer()
        simulated = ALLOWED_TOOLS[tool]["simulated"]
        attempt = Attempt.objects.create(
            work=work,
            number=work.attempts.count() + 1,
            tool=tool,
            input_digest=f"{work.code}-{tool}-{occupy}",
            simulated=simulated,
            terminal_state="succeeded",
            output=payload,
            finished_at=timezone.now(),
        )
        Evidence.objects.create(
            decision=work.decision,
            work=work,
            attempt=attempt,
            site=work.decision.site,
            title=f"{tool} 输出",
            kind=tool,
            body=payload,
            simulated=simulated,
        )
        outputs.append({"tool": tool, "simulated": simulated, "output": payload})
        run.budget_used += 1

    work.execution_status = Work.Execution.SUCCEEDED
    work.eligibility = Work.Eligibility.MISSING
    work.save(update_fields=["execution_status", "eligibility"])
    run.status = "finished"
    run.finished_at = timezone.now()
    run.context = {**run.context, "outputs": outputs}
    run.save()
    audit(user, "run_harness", work.code, pack=pack, budget_used=run.budget_used)
    return run


def _record_verdict(work: Work, reviewer: User, clause: str, result: str, reason: str, counterexample: str = "") -> Verdict:
    current = work.verdicts.filter(clause=clause, superseded=False).order_by("id").last()
    if current and current.result == Verdict.Result.FAIL and result == Verdict.Result.PASS:
        return current
    if current:
        current.superseded = True
        current.save(update_fields=["superseded"])
    return Verdict.objects.create(
        work=work,
        clause=clause,
        result=result,
        reason=reason,
        counterexample=counterexample,
        reviewer=reviewer,
        frozen_rule=FROZEN_RULE,
    )


def evaluate_work(work: Work, reviewer: User) -> list[Verdict]:
    if reviewer.role != User.Role.REVIEWER:
        raise PermissionError("只有独立复核人可以裁决")
    if work.owner_id == reviewer.id:
        raise PermissionError("生成者不能复核自己的候选")

    results = []
    queue_attempt = work.attempts.filter(tool="queue_replay").order_by("number").last()
    if not queue_attempt:
        results.append(
            _record_verdict(work, reviewer, "双车排程可重放且不作客户承诺", Verdict.Result.UNKNOWN, "缺少排程尝试，不能补默认值。")
        )
    else:
        headline = queue_attempt.output.get("headline", {})
        occupy = work.decision.assumptions.filter(text__contains="占站").first()
        if occupy and occupy.value == "20":
            matched = (
                headline.get("a_first") == 236
                and headline.get("b_first") == 252
                and headline.get("dual") == 232
            )
        elif occupy and occupy.value:
            expected = replay_queue(occupy=int(occupy.value), window=work.decision.window_minutes)["headline"]
            matched = headline == expected
        else:
            matched = headline.get("a_first") == 236 and headline.get("b_first") == 252 and headline.get("dual") == 232
        results.append(
            _record_verdict(
                work,
                reviewer,
                "双车排程可重放且不作客户承诺",
                Verdict.Result.PASS if matched else Verdict.Result.FAIL,
                "确定性规则重放一致。" if matched else "重放结果与冻结样本不一致。",
                "" if matched else str(headline),
            )
        )

    stub = work.attempts.filter(tool="stub_executor").last()
    results.append(
        _record_verdict(
            work,
            reviewer,
            "接口桩或空任务号不算实测",
            Verdict.Result.FAIL if stub and stub.simulated else Verdict.Result.UNKNOWN,
            "桩结果已标记为模拟，不能形成实车或现场结论。" if stub else "没有执行记录。",
        )
    )
    results.append(
        _record_verdict(
            work,
            reviewer,
            "无地面抽检时清洁实效未知",
            Verdict.Result.UNKNOWN,
            "当前档案没有独立地面抽检，清洁实效保持未知。",
        )
    )

    work.eligibility = Work.Eligibility.MISSING
    work.save(update_fields=["eligibility"])
    audit(reviewer, "evaluate", work.code, verdicts=len(results))
    return list(work.verdicts.filter(superseded=False).order_by("id"))
