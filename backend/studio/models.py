from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    class Role(models.TextChoices):
        PRODUCT = "product_manager", "产品经理"
        SYSTEMS = "systems_engineer", "系统工程师"
        ENGINEER = "engineer", "研发"
        DELIVERY = "delivery", "交付"
        REVIEWER = "reviewer", "独立复核"
        PLATFORM = "platform", "平台值守"

    display_name = models.CharField(max_length=64)
    role = models.CharField(max_length=32, choices=Role.choices)
    title = models.CharField(max_length=64, blank=True)
    product_line = models.CharField(max_length=64, default="commercial-clean")

    def label(self) -> str:
        return self.display_name or self.username


class ProductLine(models.Model):
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=128)
    owner_name = models.CharField(max_length=64)


class Customer(models.Model):
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=128)
    product_line = models.ForeignKey(ProductLine, on_delete=models.CASCADE)


class Site(models.Model):
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=128)
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)
    category = models.CharField(max_length=64)
    authorized = models.BooleanField(default=True)
    notes = models.TextField(blank=True)


class SiteGrant(models.Model):
    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="grants")
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    active = models.BooleanField(default=True)
    revoked_at = models.DateTimeField(null=True, blank=True)


class Sequence(models.Model):
    name = models.CharField(max_length=32, unique=True)
    value = models.PositiveIntegerField(default=0)


class Decision(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "草案"
        COMPARING = "comparing", "比较中"
        DECIDED = "decided", "已决定"
        FOLLOW_UP = "follow_up", "待回访"

    code = models.CharField(max_length=16, unique=True)
    title = models.CharField(max_length=200)
    question = models.TextField()
    customer_quote = models.TextField(blank=True)
    product_line = models.ForeignKey(ProductLine, on_delete=models.PROTECT)
    site = models.ForeignKey(Site, null=True, blank=True, on_delete=models.SET_NULL)
    window_minutes = models.PositiveIntegerField(default=240)
    handover_minutes = models.PositiveIntegerField(default=240)
    site_category = models.CharField(max_length=64, blank=True)
    candidate_model = models.CharField(max_length=64, blank=True)
    path = models.CharField(max_length=16, default="queue")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    revision = models.PositiveIntegerField(default=1)
    demo_sample = models.BooleanField(default=False)
    data_scope = models.CharField(max_length=200, default="授权范围内的工作档案")
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="created_decisions")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    approved_mark = models.BooleanField(default=False)


class Assumption(models.Model):
    class Source(models.TextChoices):
        FIELD = "field", "现场"
        ESTIMATE = "estimate", "估计"
        UNREAD = "unread", "未读取"

    decision = models.ForeignKey(Decision, on_delete=models.CASCADE, related_name="assumptions")
    text = models.CharField(max_length=240)
    value = models.CharField(max_length=64, blank=True)
    unit = models.CharField(max_length=32, blank=True)
    source = models.CharField(max_length=16, choices=Source.choices)
    note = models.CharField(max_length=240, blank=True)


class Option(models.Model):
    class Kind(models.TextChoices):
        KEEP = "keep", "维持现状"
        DEPLOY = "deploy", "改变部署或排程"
        HARDWARE = "hardware", "增加硬件"
        SOFTWARE = "software", "新增软件能力"

    decision = models.ForeignKey(Decision, on_delete=models.CASCADE, related_name="options")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    title = models.CharField(max_length=160)
    summary = models.TextField()
    finish_minutes = models.IntegerField(null=True, blank=True)
    slack_minutes = models.IntegerField(null=True, blank=True)
    customer_side = models.TextField(blank=True)
    company_side = models.TextField(blank=True)
    unknowns = models.TextField(blank=True)
    rejected = models.BooleanField(default=False)
    reject_reason = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)


class BusinessDecision(models.Model):
    class Outcome(models.TextChoices):
        DEFER = "defer", "暂缓"
        PILOT = "pilot", "限定试点"
        ADOPT = "adopt", "采用"
        REJECT = "reject", "拒绝"
        WITHDRAW = "withdraw", "撤回"
        NO_DEV = "no_dev", "不研发"

    decision = models.ForeignKey(Decision, on_delete=models.CASCADE, related_name="records")
    revision = models.PositiveIntegerField()
    chosen_option = models.ForeignKey(Option, null=True, blank=True, on_delete=models.SET_NULL)
    outcome = models.CharField(max_length=16, choices=Outcome.choices)
    rationale = models.TextField()
    cannot_promise = models.TextField()
    next_information = models.TextField()
    owner_name = models.CharField(max_length=64)
    review_on = models.DateField()
    signed_by = models.ForeignKey(User, on_delete=models.PROTECT)
    signed_at = models.DateTimeField(default=timezone.now)
    superseded = models.BooleanField(default=False)


class Capability(models.Model):
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=128)
    family = models.CharField(max_length=64)
    summary = models.TextField()


class SpecRevision(models.Model):
    capability = models.ForeignKey(Capability, on_delete=models.CASCADE, related_name="specs")
    revision = models.CharField(max_length=32)
    applies_to = models.CharField(max_length=200)
    clause = models.TextField()
    signed_by = models.CharField(max_length=64, blank=True)
    effective_from = models.DateField(null=True, blank=True)


class Variant(models.Model):
    capability = models.ForeignKey(Capability, on_delete=models.CASCADE, related_name="variants")
    code = models.CharField(max_length=64)
    hardware = models.CharField(max_length=128)
    software = models.CharField(max_length=128)
    notes = models.TextField(blank=True)


class CapabilityState(models.Model):
    class Column(models.TextChoices):
        PROMISED = "promised", "已承诺"
        DESIGNED = "designed", "设计中"
        INSTALLED = "installed", "已实装"
        OBSERVED = "observed", "已观察"

    capability = models.ForeignKey(Capability, on_delete=models.CASCADE, related_name="states")
    variant = models.ForeignKey(Variant, on_delete=models.CASCADE)
    column = models.CharField(max_length=16, choices=Column.choices)
    value = models.CharField(max_length=200)
    known = models.BooleanField(default=True)
    source = models.CharField(max_length=120, blank=True)


class Confirmation(models.Model):
    decision = models.ForeignKey(Decision, on_delete=models.CASCADE, related_name="confirmations")
    capability = models.ForeignKey(Capability, on_delete=models.CASCADE)
    variant = models.ForeignKey(Variant, on_delete=models.CASCADE)
    spec_revision = models.CharField(max_length=32)
    scope_note = models.CharField(max_length=200)
    confirmed_by = models.ForeignKey(User, on_delete=models.PROTECT)
    confirmed_at = models.DateTimeField(default=timezone.now)
    valid = models.BooleanField(default=True)


class Work(models.Model):
    class Mode(models.TextChoices):
        EXPLORE = "explore", "探索"
        ENGINEERING = "engineering", "工程"
        DELIVERY = "delivery", "交付"

    class Execution(models.TextChoices):
        QUEUED = "queued", "待执行"
        RUNNING = "running", "执行中"
        SUCCEEDED = "succeeded", "执行结束"
        FAILED = "failed", "执行失败"
        SKIPPED = "skipped", "已跳过"
        UNKNOWN = "unknown", "终态未知"

    class Eligibility(models.TextChoices):
        APPLICABLE = "applicable", "适用"
        PENDING = "pending", "待确认"
        MISSING = "missing", "缺证"
        NA = "na", "不适用"

    code = models.CharField(max_length=16, unique=True)
    decision = models.ForeignKey(Decision, on_delete=models.CASCADE, related_name="works")
    decision_revision = models.PositiveIntegerField()
    mode = models.CharField(max_length=16, choices=Mode.choices)
    title = models.CharField(max_length=200)
    purpose = models.TextField()
    budget_steps = models.PositiveIntegerField(default=6)
    owner = models.ForeignKey(User, on_delete=models.PROTECT, related_name="owned_works")
    reviewer = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="review_works")
    idempotency_key = models.CharField(max_length=80, unique=True)
    execution_status = models.CharField(max_length=16, choices=Execution.choices, default=Execution.QUEUED)
    eligibility = models.CharField(max_length=16, choices=Eligibility.choices, default=Eligibility.PENDING)
    created_at = models.DateTimeField(default=timezone.now)


class Attempt(models.Model):
    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="attempts")
    number = models.PositiveIntegerField()
    tool = models.CharField(max_length=64)
    input_digest = models.CharField(max_length=64)
    simulated = models.BooleanField(default=False)
    terminal_state = models.CharField(max_length=32, default="unknown")
    output = models.JSONField(default=dict)
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    late_receipt = models.BooleanField(default=False)

    class Meta:
        unique_together = ("work", "number")


class Evidence(models.Model):
    decision = models.ForeignKey(Decision, on_delete=models.CASCADE, related_name="evidence")
    work = models.ForeignKey(Work, null=True, blank=True, on_delete=models.SET_NULL)
    attempt = models.ForeignKey(Attempt, null=True, blank=True, on_delete=models.SET_NULL)
    site = models.ForeignKey(Site, null=True, blank=True, on_delete=models.SET_NULL)
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=32)
    body = models.JSONField(default=dict)
    simulated = models.BooleanField(default=False)
    readable = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)


class Verdict(models.Model):
    class Result(models.TextChoices):
        PASS = "pass", "通过"
        FAIL = "fail", "失败"
        UNKNOWN = "unknown", "未知"
        SKIP = "skip", "不参与"

    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="verdicts")
    clause = models.CharField(max_length=200)
    result = models.CharField(max_length=16, choices=Result.choices)
    reason = models.TextField()
    counterexample = models.TextField(blank=True)
    reviewer = models.ForeignKey(User, on_delete=models.PROTECT)
    frozen_rule = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)
    superseded = models.BooleanField(default=False)


class Deployment(models.Model):
    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="deployments")
    batch = models.CharField(max_length=64)
    robot = models.CharField(max_length=64)
    station = models.CharField(max_length=64)
    installed_from = models.DateField()
    installed_to = models.DateField(null=True, blank=True)
    params = models.JSONField(default=dict)
    identity_confirmed = models.BooleanField(default=True)


class Observation(models.Model):
    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="observations")
    deployment = models.ForeignKey(Deployment, null=True, blank=True, on_delete=models.SET_NULL)
    decision = models.ForeignKey(Decision, null=True, blank=True, on_delete=models.SET_NULL)
    metric = models.CharField(max_length=64)
    value = models.CharField(max_length=64, blank=True)
    unit = models.CharField(max_length=32, blank=True)
    method = models.CharField(max_length=120)
    event_time = models.DateTimeField()
    received_at = models.DateTimeField(default=timezone.now)
    missing_reason = models.CharField(max_length=200, blank=True)
    source = models.CharField(max_length=120)


class FollowUp(models.Model):
    decision = models.ForeignKey(Decision, on_delete=models.CASCADE, related_name="follow_ups")
    due_on = models.DateField()
    question = models.TextField()
    result = models.TextField(blank=True)
    overturned = models.BooleanField(default=False)
    recorded_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)


class SourceRecord(models.Model):
    decision = models.ForeignKey(Decision, on_delete=models.CASCADE, related_name="sources")
    system = models.CharField(max_length=64)
    locator = models.CharField(max_length=200)
    read_status = models.CharField(max_length=32)
    last_success_at = models.DateTimeField(null=True, blank=True)
    missing_fields = models.CharField(max_length=200, blank=True)
    note = models.CharField(max_length=240, blank=True)


class OutboxEvent(models.Model):
    event_no = models.CharField(max_length=32, unique=True)
    kind = models.CharField(max_length=64)
    payload = models.JSONField(default=dict)
    processed = models.BooleanField(default=False)
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=240, blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)


class AuditEvent(models.Model):
    actor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=64)
    object_code = models.CharField(max_length=64, blank=True)
    detail = models.JSONField(default=dict)
    created_at = models.DateTimeField(default=timezone.now)


class ImportedArtifact(models.Model):
    decision = models.ForeignKey(Decision, on_delete=models.CASCADE, related_name="imports")
    site = models.ForeignKey(Site, null=True, blank=True, on_delete=models.SET_NULL)
    filename = models.CharField(max_length=200)
    kind = models.CharField(max_length=32)
    checksum = models.CharField(max_length=64)
    payload = models.JSONField(default=dict)
    imported_by = models.ForeignKey(User, on_delete=models.PROTECT)
    imported_at = models.DateTimeField(default=timezone.now)
    readable = models.BooleanField(default=True)


class EconomicsSheet(models.Model):
    decision = models.OneToOneField(Decision, on_delete=models.CASCADE, related_name="economics")
    customer_labor_saved = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    customer_loss_avoided = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    customer_new_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    company_margin = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    company_avoided_service = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    company_new_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    fixed_investment = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payback_months = models.PositiveIntegerField(default=12)
    notes = models.TextField(blank=True)
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)


class Investigation(models.Model):
    decision = models.ForeignKey(Decision, on_delete=models.CASCADE, related_name="investigations")
    kind = models.CharField(max_length=32)
    hypothesis = models.CharField(max_length=200)
    status = models.CharField(max_length=32, default="open")
    finding = models.TextField(blank=True)
    evidence = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)


class ToolContract(models.Model):
    name = models.CharField(max_length=64, unique=True)
    version = models.CharField(max_length=32)
    side_effect = models.BooleanField(default=False)
    simulated = models.BooleanField(default=False)
    inputs = models.CharField(max_length=200)
    failure_semantics = models.CharField(max_length=200)
    owner = models.CharField(max_length=64)
    probed = models.BooleanField(default=False)
    available = models.BooleanField(default=False)


class AcceptanceCheck(models.Model):
    code = models.CharField(max_length=8, unique=True)
    group = models.CharField(max_length=8)
    title = models.CharField(max_length=200)
    expected = models.TextField()
    result = models.CharField(max_length=16, default="unverified")
    evidence = models.TextField(blank=True)
    reviewer = models.CharField(max_length=64, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)


class Connector(models.Model):
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=128)
    kind = models.CharField(max_length=32)
    export_path = models.CharField(max_length=300)
    enabled = models.BooleanField(default=True)
    last_status = models.CharField(max_length=32, default="未读取")
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=240, blank=True)
    missing_fields = models.CharField(max_length=200, blank=True)


class ConnectorRead(models.Model):
    connector = models.ForeignKey(Connector, on_delete=models.CASCADE, related_name="reads")
    decision = models.ForeignKey(Decision, null=True, blank=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=32)
    checksum = models.CharField(max_length=64, blank=True)
    payload = models.JSONField(default=dict)
    note = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(default=timezone.now)


class BackupSnapshot(models.Model):
    code = models.CharField(max_length=32, unique=True)
    payload = models.JSONField(default=dict)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(default=timezone.now)
    restored_at = models.DateTimeField(null=True, blank=True)


class Opportunity(models.Model):
    code = models.CharField(max_length=16, unique=True)
    decision = models.OneToOneField(Decision, on_delete=models.CASCADE, related_name="opportunity")
    site_category = models.CharField(max_length=64, blank=True)
    candidate_model = models.CharField(max_length=64, blank=True)
    customer_commitment = models.TextField(blank=True)
    data_scope = models.CharField(max_length=200, blank=True)


class ConfigSnapshot(models.Model):
    code = models.CharField(max_length=32, unique=True)
    variant = models.ForeignKey(Variant, on_delete=models.CASCADE)
    site = models.ForeignKey(Site, null=True, blank=True, on_delete=models.SET_NULL)
    captured_at = models.DateTimeField(default=timezone.now)
    known_at = models.DateTimeField(default=timezone.now)
    payload = models.JSONField(default=dict)
    source = models.CharField(max_length=120, blank=True)


class BuildRecord(models.Model):
    code = models.CharField(max_length=32, unique=True)
    repository = models.CharField(max_length=200)
    commit = models.CharField(max_length=64)
    firmware = models.CharField(max_length=64, blank=True)
    model_weight = models.CharField(max_length=64, blank=True)
    material = models.CharField(max_length=64, blank=True)
    artifact = models.CharField(max_length=120, blank=True)
    merged_to_trunk = models.BooleanField(default=False)


class ImpactLink(models.Model):
    source_decision = models.ForeignKey(Decision, on_delete=models.CASCADE, related_name="impact_sources")
    target_decision = models.ForeignKey(Decision, on_delete=models.CASCADE, related_name="impact_targets")
    reason = models.CharField(max_length=200)
    created_at = models.DateTimeField(default=timezone.now)


class SurveyPlan(models.Model):
    decision = models.ForeignKey(Decision, on_delete=models.CASCADE, related_name="survey_plans")
    items = models.JSONField(default=list)
    review_on = models.DateField()
    created_at = models.DateTimeField(default=timezone.now)


class CapabilityPack(models.Model):
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=128)
    family = models.CharField(max_length=64)
    manifest = models.JSONField(default=dict)
    rules_version = models.CharField(max_length=32, default="1.0")


class WorkerLease(models.Model):
    name = models.CharField(max_length=64, unique=True)
    holder = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    heartbeat_at = models.DateTimeField(default=timezone.now)


class IndependenceDrill(models.Model):
    code = models.CharField(max_length=32, unique=True)
    dependency_list = models.JSONField(default=list)
    deploy_record = models.JSONField(default=dict)
    auth_scope = models.JSONField(default=dict)
    redacted_trace = models.JSONField(default=list)
    restore_result = models.JSONField(default=dict)
    created_at = models.DateTimeField(default=timezone.now)
