from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from studio.models import (
    Assumption,
    Capability,
    CapabilityState,
    Customer,
    Decision,
    Deployment,
    Observation,
    ProductLine,
    Sequence,
    Site,
    SiteGrant,
    SourceRecord,
    SpecRevision,
    User,
    Variant,
)
from studio.services import add_default_options


PERSONAS = [
    ("linxiao", "林晓", User.Role.PRODUCT, "产品经理"),
    ("zhouheng", "周衡", User.Role.SYSTEMS, "系统工程师"),
    ("chenke", "陈可", User.Role.ENGINEER, "研发工程师"),
    ("zhaoning", "赵宁", User.Role.DELIVERY, "交付运营"),
    ("guqing", "顾清", User.Role.REVIEWER, "独立复核"),
    ("platform", "值守", User.Role.PLATFORM, "平台值守"),
]


class Command(BaseCommand):
    help = "Load the restricted demo tenant and labeled sample dossiers."

    def handle(self, *args, **options):
        line, _ = ProductLine.objects.get_or_create(
            code="commercial-clean",
            defaults={"name": "商业清洁产品线", "owner_name": "林晓"},
        )
        users = {}
        for username, display, role, title in PERSONAS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "display_name": display,
                    "role": role,
                    "title": title,
                    "product_line": line.code,
                },
            )
            if created or not user.has_usable_password():
                user.set_password("fieldline")
                user.display_name = display
                user.role = role
                user.title = title
                user.save()
            users[username] = user

        customer, _ = Customer.objects.get_or_create(
            code="demo-customer",
            defaults={"name": "演示客户（非真实客户）", "product_line": line},
        )
        site, _ = Site.objects.get_or_create(
            code="night-hub",
            defaults={
                "name": "演示夜班共享补给站",
                "customer": customer,
                "category": "共享站点",
                "notes": "演示样本。两台车共用一座站，数字来自设计演算。",
            },
        )
        for user in users.values():
            SiteGrant.objects.get_or_create(site=site, user=user, defaults={"active": True})

        Sequence.objects.update_or_create(name="DEC", defaults={"value": 16})
        Sequence.objects.update_or_create(name="WORK", defaults={"value": 30})

        decision, created = Decision.objects.get_or_create(
            code="DEC-017",
            defaults={
                "title": "双车夜班履约方案",
                "question": "两台机器人共用一个补给站，能否承诺四小时内完成并交班？",
                "customer_quote": "销售问：能否承诺四小时内完成？",
                "product_line": line,
                "site": site,
                "window_minutes": 240,
                "path": "queue",
                "demo_sample": True,
                "data_scope": "授权样本，用于首期办理，不得替代真实客户验收",
                "created_by": users["linxiao"],
                "status": Decision.Status.COMPARING,
            },
        )
        if created:
            Assumption.objects.bulk_create(
                [
                    Assumption(decision=decision, text="允许排队", value="是", source="estimate", note="设计假设"),
                    Assumption(decision=decision, text="占站时长", value="20", unit="分钟", source="estimate", note="尚未采集现场分布"),
                    Assumption(decision=decision, text="A 净作业", value="212", unit="分钟", source="estimate"),
                    Assumption(decision=decision, text="B 净作业", value="196", unit="分钟", source="estimate"),
                    Assumption(decision=decision, text="现有调度能否表达优先顺序", value="", source="unread", note="未读取调度配置"),
                ]
            )
            SourceRecord.objects.bulk_create(
                [
                    SourceRecord(decision=decision, system="调度配置", locator="fleet-policy/night-hub", read_status="未读取", missing_fields="优先顺序、实装版本", note="外链打不开时保留未读取"),
                    SourceRecord(decision=decision, system="现场记录", locator="shift-pack/demo", read_status="演示样本", note="不得替代业务验收"),
                ]
            )
            add_default_options(decision)
            Sequence.objects.update_or_create(name="DEC", defaults={"value": 17})

        cap, _ = Capability.objects.get_or_create(
            code="dock-queue",
            defaults={
                "name": "同站补给排队",
                "family": "自持运行 A05/A06",
                "summary": "比较承诺、设计、实装与实际行为。四列可以不一致。",
            },
        )
        SpecRevision.objects.get_or_create(
            capability=cap,
            revision="S0",
            defaults={
                "applies_to": "演示机型 50 系列盘刷 + 单站",
                "clause": "同一夜班两车共享一站时，必须能说明排队顺序和占站假设。",
                "signed_by": "",
            },
        )
        variant, _ = Variant.objects.get_or_create(
            capability=cap,
            code="50-disk-single-dock",
            defaults={"hardware": "50 系列盘刷 / 单站", "software": "主干调度候选", "notes": "营销型号不能代替适用条件"},
        )
        states = {
            "promised": ("未签认对外承诺", False, "产品档案"),
            "designed": ("主干可见调度代码", True, "代码快照"),
            "installed": ("实装未知", False, "无设备导出"),
            "observed": ("现场排队未采集", False, "无授权班次"),
        }
        for column, (value, known, source) in states.items():
            CapabilityState.objects.get_or_create(
                capability=cap,
                variant=variant,
                column=column,
                defaults={"value": value, "known": known, "source": source},
            )

        m6, _ = Capability.objects.get_or_create(
            code="m6-laser",
            defaults={
                "name": "M6 激光启动枚举",
                "family": "导航智能",
                "summary": "第二条路径：从硬件变化触发研发，沿用同一档案机制。",
            },
        )
        m6_variant, _ = Variant.objects.get_or_create(
            capability=m6,
            code="m6-adapter-laser",
            defaults={"hardware": "M6 转接板 + 激光", "software": "启动枚举", "notes": "移除转接板不等于允许失去激光数据"},
        )
        for column, value, known in [
            ("promised", "客户行为必须保持激光数据", True),
            ("designed", "配置矩阵待核对", False),
            ("installed", "生效批次未知", False),
            ("observed", "历史无数据记录未复核", False),
        ]:
            CapabilityState.objects.get_or_create(
                capability=m6,
                variant=m6_variant,
                column=column,
                defaults={"value": value, "known": known, "source": "演示调查入口"},
            )

        decision2, created2 = Decision.objects.get_or_create(
            code="DEC-018",
            defaults={
                "title": "M6 前部结构变化调查",
                "question": "转接板和激光启动枚举变化后，哪些承诺组合仍成立？",
                "customer_quote": "ROBOTPLAN-10691 与 TESTISSUE-132992 只作为调查入口。",
                "product_line": line,
                "site": site,
                "path": "m6",
                "demo_sample": True,
                "data_scope": "授权样本，用于首期办理，不得替代真实客户验收",
                "created_by": users["zhouheng"],
                "status": Decision.Status.COMPARING,
            },
        )
        if created2:
            add_default_options(decision2)
            SourceRecord.objects.create(
                decision=decision2,
                system="Jira",
                locator="TESTISSUE-132992",
                read_status="未读取",
                note="不能直接认定因果关系",
            )
            Sequence.objects.update_or_create(name="DEC", defaults={"value": 18})

        old, _ = Deployment.objects.get_or_create(
            site=site,
            batch="BATCH-OLD",
            defaults={
                "robot": "R-A",
                "station": "ST-1",
                "installed_from": date.today() - timedelta(days=80),
                "installed_to": date.today() - timedelta(days=10),
                "params": {"brush": "disk"},
                "identity_confirmed": True,
            },
        )
        current, _ = Deployment.objects.get_or_create(
            site=site,
            batch="BATCH-NEW",
            defaults={
                "robot": "R-B",
                "station": "ST-1",
                "installed_from": date.today() - timedelta(days=9),
                "params": {"brush": "disk"},
                "identity_confirmed": False,
            },
        )
        if not site.observations.exists():
            Observation.objects.create(
                site=site,
                deployment=old,
                decision=decision,
                metric="handover_delay",
                value="",
                unit="分钟",
                method="班次对照",
                event_time=timezone.now(),
                missing_reason="无地面抽检，清洁实效未知",
                source="演示现场包",
            )

        decision3, created3 = Decision.objects.get_or_create(
            code="DEC-019",
            defaults={
                "title": "夜班报告完成但仍需补扫",
                "question": "夜班报告显示完成，为什么现场还要补扫？",
                "customer_quote": "现场反馈：报告完成，但交接班仍安排了补扫。",
                "product_line": line,
                "site": site,
                "path": "night",
                "demo_sample": True,
                "data_scope": "授权样本，用于首期办理，不得替代真实客户验收",
                "created_by": users["zhaoning"],
                "status": Decision.Status.COMPARING,
            },
        )
        if created3:
            add_default_options(decision3)
            SourceRecord.objects.create(
                decision=decision3,
                system="现场班次包",
                locator="shift/night-019",
                read_status="未读取",
                missing_fields="地面抽检、事件身份",
                note="先区分漏清、洗净不足、报告失真和交接不信任",
            )
            Sequence.objects.update_or_create(name="DEC", defaults={"value": 19})

        from studio.models import EconomicsSheet, ImportedArtifact
        import hashlib
        import json

        if not decision2.imports.exists():
            payload = {
                "matrix": {"supported": [{"board": "M6-ADP-A", "laser": "L2", "enum": "laser_l2", "firmware": ">=3.4"}]},
                "candidate": {"board": "M6-ADP-A", "laser": "L2", "enum": "laser_l2", "firmware": "3.5"},
                "startup": {"source": "startup-list", "raw_frames": "ok"},
            }
            raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
            ImportedArtifact.objects.get_or_create(
                decision=decision2,
                filename="m6-support-matrix.json",
                defaults={
                    "kind": "m6",
                    "checksum": hashlib.sha256(raw.encode()).hexdigest(),
                    "payload": payload,
                    "imported_by": users["zhouheng"],
                    "site": site,
                },
            )
            night_payload = {
                "pending_before_dock": ["hall-a", "hall-b"],
                "finished_with_record": ["hall-a"],
                "authorized_exceptions": [],
                "claimed_complete": True,
                "region_identity_consistent": True,
                "window_closed": True,
                "records_complete": True,
                "ground_sample": "missing",
                "events": [
                    {"event_id": "E-1", "received_at": "02:10"},
                    {"event_id": "E-1", "received_at": "02:40"},
                ],
                "report_matches_events": False,
                "customer_resweep": True,
            }
            raw_night = json.dumps(night_payload, ensure_ascii=False, sort_keys=True)
            ImportedArtifact.objects.get_or_create(
                decision=decision3,
                filename="night-shift-019.json",
                defaults={
                    "kind": "night",
                    "checksum": hashlib.sha256(raw_night.encode()).hexdigest(),
                    "payload": night_payload,
                    "imported_by": users["zhaoning"],
                    "site": site,
                },
            )

        EconomicsSheet.objects.get_or_create(
            decision=decision,
            defaults={
                "customer_labor_saved": 1800,
                "customer_loss_avoided": 400,
                "customer_new_cost": 900,
                "company_margin": 600,
                "company_avoided_service": 200,
                "company_new_cost": 350,
                "fixed_investment": 12000,
                "payback_months": 12,
                "notes": "客户侧与公司侧分开核算。数字为授权样本口径。",
                "updated_by": users["linxiao"],
            },
        )

        from pathlib import Path
        from django.conf import settings
        from studio.connectors import ensure_connectors

        ensure_connectors(Path(settings.BASE_DIR))
        from studio.models import CapabilityPack

        packs = [
            ("deploy-a07", "智慧部署", "A07/A08/A09"),
            ("runtime-a05", "自持运行", "A02/A05/A06"),
            ("clean-m02", "清洁能力", "M02"),
            ("clean-ai-a04", "清洁智能", "A04"),
            ("nav-a03", "导航智能", "A03/M03"),
        ]
        for code, name, family in packs:
            CapabilityPack.objects.get_or_create(
                code=code,
                defaults={"name": name, "family": family, "manifest": {"inputs": ["授权样本"], "rules": "1.0"}},
            )
        self.stdout.write(self.style.SUCCESS("Workspace ready. Local accounts use password fieldline."))

