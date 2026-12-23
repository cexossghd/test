from django.db import models
from django.utils import timezone


class HarnessRun(models.Model):
    work = models.ForeignKey("studio.Work", on_delete=models.CASCADE, related_name="harness_runs")
    pack = models.CharField(max_length=64)
    status = models.CharField(max_length=32, default="locked")
    budget_used = models.PositiveIntegerField(default=0)
    stop_reason = models.CharField(max_length=200, blank=True)
    context = models.JSONField(default=dict)
    created_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)


class ActionPermit(models.Model):
    run = models.ForeignKey(HarnessRun, on_delete=models.CASCADE, related_name="permits")
    action = models.CharField(max_length=64)
    allowed = models.BooleanField(default=False)
    reason = models.CharField(max_length=240)
    created_at = models.DateTimeField(default=timezone.now)
