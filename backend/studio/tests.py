from datetime import date, timedelta

from django.test import TestCase
from rest_framework.test import APIClient

from studio.models import Decision, User, Work
from studio.queue import replay_queue
from studio.services import add_default_options, create_decision, open_work, record_decision


def make_user(username, role):
    user = User.objects.create_user(username=username, password="fieldline", display_name=username, role=role)
    return user


class QueueReplayTests(TestCase):
    def test_design_headlines(self):
        result = replay_queue()
        self.assertEqual(result["headline"]["a_first"], 236)
        self.assertEqual(result["headline"]["b_first"], 252)
        self.assertEqual(result["headline"]["dual"], 232)
        self.assertEqual(result["scenarios"]["single_a_first"]["a_finish"], 232)
        self.assertEqual(result["scenarios"]["single_a_first"]["b_finish"], 236)

    def test_occupy_plus_three(self):
        result = replay_queue(occupy=23)
        self.assertEqual(result["scenarios"]["single_a_first"]["b_finish"], 242)


class DecisionFlowTests(TestCase):
    def setUp(self):
        from studio.models import ProductLine

        ProductLine.objects.create(code="commercial-clean", name="商业清洁", owner_name="林晓")
        self.pm = make_user("pm", User.Role.PRODUCT)
        self.eng = make_user("eng", User.Role.ENGINEER)
        self.reviewer = make_user("rev", User.Role.REVIEWER)
        self.client = APIClient()

    def test_empty_workspace_creates_opportunity_without_ticket(self):
        self.client.force_login(self.pm)
        response = self.client.post(
            "/api/decisions",
            {
                "title": "新站点机会",
                "question": "能否承诺四小时交班？",
                "window_minutes": 240,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["code"].startswith("DEC-"))
        self.assertGreaterEqual(len(response.data["options"]), 3)
        self.assertFalse(response.data["approved_mark"])

    def test_no_dev_decision_and_follow_up(self):
        decision = create_decision(
            self.pm,
            {"title": "不研发出口", "question": "是否先勘察？", "demo_sample": True},
        )
        add_default_options(decision)
        option = decision.options.filter(kind="deploy").first()
        record = record_decision(
            self.pm,
            decision,
            {
                "revision": decision.revision,
                "option_id": option.id,
                "outcome": "no_dev",
                "rationale": "先核对排程和占站分布，不创建研发变更。",
                "review_on": date.today() + timedelta(days=7),
            },
        )
        decision.refresh_from_db()
        self.assertEqual(record.outcome, "no_dev")
        self.assertTrue(decision.approved_mark)
        self.assertTrue(decision.follow_ups.exists())

    def test_idempotent_open_work(self):
        decision = create_decision(self.pm, {"title": "委托", "question": "分析排队"})
        first = open_work(self.eng, {"decision_code": decision.code, "idempotency_key": "same-key"})
        second = open_work(self.eng, {"decision_code": decision.code, "idempotency_key": "same-key"})
        self.assertEqual(first.code, second.code)
        self.assertEqual(Work.objects.count(), 1)

    def test_reviewer_cannot_be_skipped_and_stub_fails(self):
        decision = create_decision(self.pm, {"title": "复核", "question": "排程"})
        add_default_options(decision)
        work = open_work(self.eng, {"decision_code": decision.code, "idempotency_key": "run-1", "mode": "engineering"})
        self.client.force_login(self.eng)
        run = self.client.post(f"/api/works/{work.code}/run", {}, format="json")
        self.assertEqual(run.status_code, 200)
        denied = self.client.post(f"/api/works/{work.code}/evaluate", {}, format="json")
        self.assertEqual(denied.status_code, 403)
        self.client.force_login(self.reviewer)
        judged = self.client.post(f"/api/works/{work.code}/evaluate", {}, format="json")
        self.assertEqual(judged.status_code, 200)
        results = {item["clause"]: item["result"] for item in judged.data["verdicts"]}
        reasons = {item["clause"]: item["reason"] for item in judged.data["verdicts"]}
        self.assertEqual(results["双车排程可重放且不作客户承诺"], "pass")
        self.assertEqual(reasons["双车排程可重放且不作客户承诺"], "确定性规则重放一致。")
        self.assertEqual(results["接口桩或空任务号不算实测"], "fail")
        self.assertEqual(results["无地面抽检时清洁实效未知"], "unknown")
        again = self.client.post(f"/api/works/{work.code}/evaluate", {}, format="json")
        self.assertEqual(again.status_code, 200)
        current = {item["clause"]: item for item in again.data["verdicts"]}
        self.assertEqual(len(again.data["verdicts"]), 3)
        self.assertEqual(current["接口桩或空任务号不算实测"]["result"], "fail")
        self.assertEqual(current["双车排程可重放且不作客户承诺"]["reason"], "确定性规则重放一致。")

    def test_forbidden_actions_are_rejected(self):
        self.client.force_login(self.eng)
        for action in ["writeback", "control_vehicle", "change_rule", "publish"]:
            response = self.client.post(f"/api/forbidden/{action}", {}, format="json")
            self.assertEqual(response.status_code, 403)
            self.assertFalse(response.data["allowed"])

    def test_revision_invalidates_old_confirmation(self):
        decision = create_decision(self.pm, {"title": "修订", "question": "改占站"})
        record_decision(
            self.pm,
            decision,
            {"revision": 1, "outcome": "defer", "rationale": "先观察", "review_on": date.today()},
        )
        self.client.force_login(self.pm)
        stale = self.client.post(
            f"/api/decisions/{decision.code}/record",
            {"revision": 1, "outcome": "adopt", "rationale": "旧页面"},
            format="json",
        )
        self.assertEqual(stale.status_code, 200)
        revised = self.client.post(
            f"/api/decisions/{decision.code}/revise",
            {"occupy": 23, "reason": "占站改为 23 分钟"},
            format="json",
        )
        self.assertEqual(revised.data["revision"], 2)
        self.assertFalse(revised.data["approved_mark"])
        conflict = self.client.post(
            f"/api/decisions/{decision.code}/record",
            {"revision": 1, "outcome": "adopt", "rationale": "旧确认"},
            format="json",
        )
        self.assertEqual(conflict.status_code, 409)

    def test_economics_and_paths(self):
        from studio.economics import evaluate_economics
        from studio.m6 import check_m6
        from studio.night import investigate_night

        econ = evaluate_economics(
            {
                "customer_labor_saved": 100,
                "company_margin": 0,
                "company_avoided_service": 0,
                "company_new_cost": 10,
                "fixed_investment": 1000,
                "payback_months": 12,
            }
        )
        self.assertIsNone(econ["company_payback_months"])
        missing = check_m6({"supported": []}, {"board": "X", "laser": "L2", "enum": "laser_l2"}, {"source": "startup-list"})
        self.assertTrue(missing["missing"])
        night = investigate_night(
            {
                "pending_before_dock": ["a", "b"],
                "finished_with_record": ["a"],
                "authorized_exceptions": [],
                "claimed_complete": True,
                "region_identity_consistent": True,
                "window_closed": True,
                "records_complete": True,
            }
        )
        self.assertEqual(night["disposition"], "fail")
        self.assertEqual(night["cleanliness"], "unknown")

    def test_import_and_m6_harness(self):
        decision = create_decision(self.pm, {"title": "M6", "question": "组合是否成立", "path": "m6"})
        self.client.force_login(self.eng)
        imported = self.client.post(
            f"/api/decisions/{decision.code}/import",
            {
                "filename": "m6.json",
                "kind": "m6",
                "payload": {
                    "matrix": {"supported": [{"board": "M6-ADP-A", "laser": "L2", "enum": "laser_l2", "firmware": ">=3.4"}]},
                    "candidate": {"board": "M6-ADP-A", "laser": "L2", "enum": "laser_l2", "firmware": "3.5"},
                    "startup": {"source": "startup-list", "raw_frames": "ok"},
                },
            },
            format="json",
        )
        self.assertEqual(imported.status_code, 201)
        work = open_work(self.eng, {"decision_code": decision.code, "idempotency_key": "m6-1"})
        ran = self.client.post(f"/api/works/{work.code}/run", {}, format="json")
        self.assertEqual(ran.status_code, 200)
        self.assertTrue(any(item["tool"] == "m6_check" for item in ran.data["attempts"]))
        self.client.force_login(self.reviewer)
        judged = self.client.post(f"/api/works/{work.code}/evaluate", {}, format="json")
        results = {item["clause"]: item["result"] for item in judged.data["verdicts"]}
        self.assertEqual(results["M6 组合检查已执行"], "pass")
        self.assertEqual(results["接口桩或空任务号不算实测"], "fail")

    def test_g1_runner(self):
        self.client.force_login(self.reviewer)
        response = self.client.post("/api/g1", {}, format="json")
        self.assertEqual(response.status_code, 200)
        results = {item["code"]: item["result"] for item in response.data}
        self.assertEqual(results["C3"], "pass")
        self.assertEqual(results["A10"], "pass")
        self.assertEqual(results["C1"], "pass")
        self.assertEqual(len(response.data), 35)
        failed = [item["code"] for item in response.data if item["result"] != "pass"]
        self.assertEqual(failed, [])

    def test_connector_worker_and_backup(self):
        from pathlib import Path
        from django.conf import settings
        from studio.connectors import ensure_connectors, read_connector
        from studio.models import Connector, OutboxEvent, SiteGrant
        from studio.backup import create_backup, restore_backup
        from studio.worker import process_outbox

        ensure_connectors(Path(settings.BASE_DIR))
        jira = Connector.objects.get(code="jira-export")
        read = read_connector(jira, self.pm)
        self.assertEqual(read.status, "已读取")
        jira.export_path = str(Path(settings.BASE_DIR) / "connectors" / "missing.json")
        jira.save()
        unread = read_connector(jira, self.pm)
        self.assertEqual(unread.status, "未读取")

        create_decision(self.pm, {"title": "队列", "question": "事件是否去重"})
        first = process_outbox()
        second = process_outbox()
        self.assertGreaterEqual(first["processed"], 1)
        self.assertEqual(second["processed"], 0)
        self.assertEqual(OutboxEvent.objects.filter(processed=False).count(), 0)

        snapshot = create_backup(self.reviewer)
        grant = SiteGrant.objects.first()
        if grant:
            grant.active = False
            grant.save()
        restored = restore_backup(snapshot, self.reviewer)
        self.assertGreaterEqual(restored["restored_decisions"], 1)
        if grant:
            grant.refresh_from_db()
            self.assertFalse(grant.active)
