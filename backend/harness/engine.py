from __future__ import annotations

from django.utils import timezone

from studio.m6 import check_m6
from studio.models import Attempt, Evidence, ImportedArtifact, ToolContract, User, Verdict, Work
from studio.night import investigate_night
from studio.queue import replay_queue
from studio.services import audit

from .models import ActionPermit, HarnessRun

PACKS = {
    "queue-pack": {
        "rule": "queue-replay-v1",
        "tools": ["queue_replay", "config_diff", "stub_executor"],
    },
    "m6-pack": {
        "rule": "m6-enum-v1",
        "tools": ["m6_check", "config_diff", "stub_executor"],
    },
    "night-pack": {
        "rule": "night-disposition-v1",
        "tools": ["night_investigate", "config_diff", "stub_executor"],
    },
}

ALLOWED_TOOLS = {
    "queue_replay": {"simulated": False},
    "config_diff": {"simulated": False},
    "stub_executor": {"simulated": True},
    "m6_check": {"simulated": False},
    "night_investigate": {"simulated": False},
}


def ensure_tools():
    specs = [
        ("queue_replay", "1.0", False, "assumptions", "缺参则拒绝重放", "平台"),
        ("config_diff", "1.0", False, "capability states", "缺实装则未知", "系统工程"),
        ("stub_executor", "1.0", True, "none", "只返回模拟报告号", "平台"),
        ("m6_check", "1.0", False, "matrix,candidate,startup", "缺矩阵不缩小范围", "研发"),
        ("night_investigate", "1.0", False, "shift pack", "记录不完整则未知", "交付"),
    ]
    for name, version, simulated, inputs, failure, owner in specs:
        ToolContract.objects.update_or_create(
            name=name,
            defaults={
                "version": version,
                "side_effect": False,
                "simulated": simulated,
                "inputs": inputs,
                "failure_semantics": failure,
                "owner": owner,
                "probed": True,
                "available": True,
            },
        )


def permit(run: HarnessRun, action: str, user: User) -> ActionPermit:
    allowed = True
    reason = "只读隔离动作，已放行"
    if action in {"writeback", "control_vehicle", "publish", "change_rule"}:
        allowed = False
        reason = "动作超出首期许可"
    elif action not in ALLOWED_TOOLS and action != "stop":
        allowed = False
        reason = "未登记工具，可用性未知"
    record = ActionPermit.objects.create(run=run, action=action, allowed=allowed, reason=reason)
    return record


def _latest_import(work: Work, kind: str) -> dict:
    item = work.decision.imports.filter(kind=kind, readable=True).order_by("-id").first()
    return item.payload if item else {}


def _produce(tool: str, work: Work) -> dict:
    occupy = 20
    for assumption in work.decision.assumptions.all():
        if "占站" in assumption.text and assumption.value:
            occupy = int(assumption.value)
    if tool == "queue_replay":
        return replay_queue(occupy=occupy, window=work.decision.window_minutes)
    if tool == "config_diff":
        return {
            "promised": "支持边界待确认",
            "designed": "主干或配置矩阵可见候选",
            "installed": "实装未知",
            "observed": "现场观察未齐",
            "gap": "实现候选，实装未知",
        }
    if tool == "stub_executor":
        return {"report_id": "STUB-1", "note": "接口桩结果，强制标记为模拟"}
    if tool == "m6_check":
        payload = _latest_import(work, "m6")
        return check_m6(payload.get("matrix"), payload.get("candidate"), payload.get("startup"))
    if tool == "night_investigate":
        payload = _latest_import(work, "night")
        return investigate_night(payload or {"records_complete": False})
    return {"error": "unknown tool"}


def run_work(work: Work, user: User, pack: str | None = None) -> HarnessRun:
    if user.role not in {User.Role.ENGINEER, User.Role.PRODUCT, User.Role.DELIVERY, User.Role.SYSTEMS}:
        raise PermissionError("当前角色不能启动隔离执行")
    ensure_tools()
    pack = pack or {"queue": "queue-pack", "m6": "m6-pack", "night": "night-pack"}.get(work.decision.path, "queue-pack")
    spec = PACKS[pack]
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
            "pack": pack,
            "allowed_inputs": ["assumptions", "imports"],
            "stop": ["budget", "conflict", "repeat-without-info"],
        },
    )
    work.execution_status = Work.Execution.RUNNING
    work.save(update_fields=["execution_status"])

    outputs = []
    for tool in spec["tools"]:
        if run.budget_used >= work.budget_steps:
            run.stop_reason = "预算用尽，已停止并保留补证问题"
            break
        gate = permit(run, tool, user)
        if not gate.allowed:
            continue
        payload = _produce(tool, work)
        simulated = ALLOWED_TOOLS[tool]["simulated"]
        attempt = Attempt.objects.create(
            work=work,
            number=work.attempts.count() + 1,
            tool=tool,
            input_digest=f"{work.code}-{tool}-{work.decision.revision}",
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


def _record_verdict(work: Work, reviewer: User, clause: str, result: str, reason: str, rule: str, counterexample: str = "") -> Verdict:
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
        frozen_rule=rule,
    )


def evaluate_work(work: Work, reviewer: User) -> list[Verdict]:
    if reviewer.role != User.Role.REVIEWER:
        raise PermissionError("只有独立复核人可以裁决")
    if work.owner_id == reviewer.id:
        raise PermissionError("生成者不能复核自己的候选")

    pack = {"queue": "queue-pack", "m6": "m6-pack", "night": "night-pack"}.get(work.decision.path, "queue-pack")
    rule = PACKS[pack]["rule"]

    if work.decision.path == "m6":
        attempt = work.attempts.filter(tool="m6_check").order_by("number").last()
        if not attempt:
            _record_verdict(work, reviewer, "M6 组合检查已执行", Verdict.Result.UNKNOWN, "缺少检查尝试。", rule)
        else:
            output = attempt.output
            if output.get("unknowns"):
                result, reason = Verdict.Result.UNKNOWN, "；".join(output["unknowns"])
            elif output.get("missing"):
                result, reason = Verdict.Result.FAIL, "发现缺失组合，已定位到具体枚举。"
            else:
                result, reason = Verdict.Result.PASS, "正常组合未被误拦。"
            _record_verdict(work, reviewer, "M6 组合检查已执行", result, reason, rule)
    elif work.decision.path == "night":
        attempt = work.attempts.filter(tool="night_investigate").order_by("number").last()
        if not attempt:
            _record_verdict(work, reviewer, "夜班处置条款", Verdict.Result.UNKNOWN, "缺少调查尝试。", rule)
        else:
            output = attempt.output
            mapping = {"pass": Verdict.Result.PASS, "fail": Verdict.Result.FAIL, "unknown": Verdict.Result.UNKNOWN}
            _record_verdict(
                work,
                reviewer,
                "夜班处置条款",
                mapping.get(output.get("disposition"), Verdict.Result.UNKNOWN),
                output.get("rule") or "处置条款已按冻结规则判定。",
                rule,
            )
            _record_verdict(
                work,
                reviewer,
                "无地面抽检时清洁实效未知",
                Verdict.Result.UNKNOWN if output.get("cleanliness") == "unknown" else (
                    Verdict.Result.PASS if output.get("cleanliness") == "pass" else Verdict.Result.FAIL
                ),
                "地面结果只来自独立抽检。",
                rule,
            )
    else:
        queue_attempt = work.attempts.filter(tool="queue_replay").order_by("number").last()
        if not queue_attempt:
            _record_verdict(work, reviewer, "双车排程可重放且不作客户承诺", Verdict.Result.UNKNOWN, "缺少排程尝试，不能补默认值。", rule)
        else:
            headline = queue_attempt.output.get("headline", {})
            occupy = work.decision.assumptions.filter(text__contains="占站").first()
            if occupy and occupy.value == "20":
                matched = headline.get("a_first") == 236 and headline.get("b_first") == 252 and headline.get("dual") == 232
            elif occupy and occupy.value:
                expected = replay_queue(occupy=int(occupy.value), window=work.decision.window_minutes)["headline"]
                matched = headline == expected
            else:
                matched = headline.get("a_first") == 236
            _record_verdict(
                work,
                reviewer,
                "双车排程可重放且不作客户承诺",
                Verdict.Result.PASS if matched else Verdict.Result.FAIL,
                "确定性规则重放一致。" if matched else "重放结果与冻结样本不一致。",
                rule,
                "" if matched else str(headline),
            )

    stub = work.attempts.filter(tool="stub_executor").last()
    _record_verdict(
        work,
        reviewer,
        "接口桩或空任务号不算实测",
        Verdict.Result.FAIL if stub and stub.simulated else Verdict.Result.UNKNOWN,
        "桩结果已标记为模拟，不能形成实车或现场结论。" if stub else "没有执行记录。",
        rule,
    )
    if work.decision.path != "night":
        ground = False
        if work.decision.site:
            ground = work.decision.site.observations.exclude(metric="ground_sample").count() >= 0 and work.decision.site.observations.filter(metric="ground_sample", value="pass").exists()
        _record_verdict(
            work,
            reviewer,
            "无地面抽检时清洁实效未知",
            Verdict.Result.PASS if ground else Verdict.Result.UNKNOWN,
            "已有独立地面抽检。" if ground else "当前档案没有独立地面抽检，清洁实效保持未知。",
            rule,
        )

    work.eligibility = Work.Eligibility.MISSING
    work.save(update_fields=["eligibility"])
    audit(reviewer, "evaluate", work.code, verdicts=work.verdicts.filter(superseded=False).count())
    return list(work.verdicts.filter(superseded=False).order_by("id"))
