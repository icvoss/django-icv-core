"""Concrete model implementations used in icv-core tests."""

from django.db import models

from icv_core.audit.mixins import AuditMixin
from icv_core.managers import ScopedManager
from icv_core.models import BaseModel, SoftDeleteModel
from icv_core.models.compliance import AuthoredModel, ComplianceModel


class ConcreteBaseModel(BaseModel):
    name = models.CharField(max_length=100)

    class Meta:
        app_label = "core_testapp"


class ConcreteSoftDeleteModel(SoftDeleteModel):
    title = models.CharField(max_length=100)

    class Meta:
        app_label = "core_testapp"


class ConcreteAuditModel(AuditMixin, BaseModel):
    """Minimal concrete model for testing AuditMixin behaviour."""

    label = models.CharField(max_length=100)

    class Meta:
        app_label = "core_testapp"


class ConcreteComplianceModel(ComplianceModel):
    """Minimal concrete model for testing ComplianceModel auto-population."""

    name = models.CharField(max_length=100)

    class Meta:
        app_label = "core_testapp"


class ConcreteScopedModel(BaseModel):
    """Concrete model exercising ScopedManager's consumer-facing contract."""

    scope = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    objects = ScopedManager()

    class Meta:
        app_label = "core_testapp"


class ConcreteScopedModelWithoutActive(BaseModel):
    """ScopedManager model whose active() fallback must remain unfiltered."""

    scope = models.CharField(max_length=100)

    objects = ScopedManager()

    class Meta:
        app_label = "core_testapp"


class ConcreteAuthoredModel(AuthoredModel, models.Model):
    """AuthoredModel on a plain Django model, no icv-core base (#11)."""

    name = models.CharField(max_length=100)

    class Meta:
        app_label = "core_testapp"

    def __str__(self) -> str:
        return self.name
