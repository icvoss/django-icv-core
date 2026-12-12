"""
Tests for #11: extensible audit vocabulary, the optional scope key, and the
AuthoredModel mixin.
"""

import pytest
from core_testapp.models import ConcreteAuthoredModel, ConcreteComplianceModel
from django.contrib.auth import get_user_model

from icv_core.audit import vocabulary
from icv_core.audit.models import AuditEntry
from icv_core.audit.services import log_event, resolve_scope_ref
from icv_core.middleware import _current_user
from icv_core.models import AuthoredModel, BaseModel, ComplianceModel

User = get_user_model()


@pytest.fixture(autouse=True)
def isolated_registry():
    """Registrations made by a test do not leak into the next."""
    vocabulary._ensure_builtins()
    event_types = dict(vocabulary._event_types)
    actions = dict(vocabulary._actions)
    yield
    vocabulary._event_types.clear()
    vocabulary._event_types.update(event_types)
    vocabulary._actions.clear()
    vocabulary._actions.update(actions)


@pytest.fixture
def audit_on(settings):
    settings.ICV_CORE_AUDIT_ENABLED = True
    return settings


# ---------------------------------------------------------------------------
# Vocabulary registry
# ---------------------------------------------------------------------------


class TestRegistry:
    def test_builtins_are_registered(self):
        assert vocabulary.is_registered_event_type("SECURITY")
        assert vocabulary.is_registered_action("PERMISSION_DENIED")
        assert ("LOGIN", "Login") in [(v, str(lbl)) for v, lbl in vocabulary.action_choices()]

    def test_register_action_adds_choice_and_label(self, db, audit_on):
        vocabulary.register_action("cms.page.publish", "Page published")
        entry = log_event(event_type="DATA", action="cms.page.publish")
        entry.refresh_from_db()
        assert entry.get_action_display() == "Page published"

    def test_register_event_type_label_shown(self, db, audit_on):
        vocabulary.register_event_type("CONTENT", "Content")
        entry = log_event(event_type="CONTENT", action="CREATE")
        assert entry.get_event_type_display() == "Content"

    def test_field_choices_follow_registry_without_migration(self):
        vocabulary.register_action("billing.refund", "Refund")
        field = AuditEntry._meta.get_field("action")
        assert ("billing.refund", "Refund") in field.choices

    def test_reregistering_same_label_is_idempotent(self):
        vocabulary.register_action("x.y", "X")
        vocabulary.register_action("x.y", "X")
        assert vocabulary.is_registered_action("x.y")

    def test_conflicting_label_raises(self):
        vocabulary.register_action("x.y", "X")
        with pytest.raises(ValueError, match="already registered"):
            vocabulary.register_action("x.y", "Different")

    def test_builtin_relabel_refused(self):
        with pytest.raises(ValueError, match="already registered"):
            vocabulary.register_action("LOGIN", "Signed in")

    @pytest.mark.parametrize("value", ["", " padded ", None])
    def test_blank_or_padded_value_refused(self, value):
        with pytest.raises(ValueError):
            vocabulary.register_action(value)

    def test_too_long_values_refused(self):
        with pytest.raises(ValueError, match="longer than 100"):
            vocabulary.register_action("a" * 101)
        with pytest.raises(ValueError, match="longer than 50"):
            vocabulary.register_event_type("E" * 51)

    def test_max_lengths_match_fields(self):
        assert AuditEntry._meta.get_field("action").max_length == vocabulary.ACTION_MAX_LENGTH
        assert AuditEntry._meta.get_field("event_type").max_length == vocabulary.EVENT_TYPE_MAX_LENGTH

    def test_label_defaults_to_value(self):
        vocabulary.register_action("plain.action")
        assert ("plain.action", "plain.action") in vocabulary.action_choices()


class TestStrictVocabulary:
    def test_lenient_by_default_writes_unregistered(self, db, audit_on):
        entry = log_event(event_type="ANYTHING", action="whatever.happened")
        assert entry is not None and entry.action == "whatever.happened"

    def test_strict_refuses_unregistered_action(self, db, audit_on):
        audit_on.ICV_CORE_AUDIT_STRICT_VOCABULARY = True
        with pytest.raises(ValueError, match="Unregistered audit action 'typo.publsh'"):
            log_event(event_type="DATA", action="typo.publsh")
        assert not AuditEntry.objects.exists()

    def test_strict_refuses_unregistered_event_type(self, db, audit_on):
        audit_on.ICV_CORE_AUDIT_STRICT_VOCABULARY = True
        with pytest.raises(ValueError, match="Unregistered audit event type"):
            log_event(event_type="NOPE", action="CREATE")

    def test_strict_accepts_registered(self, db, audit_on):
        audit_on.ICV_CORE_AUDIT_STRICT_VOCABULARY = True
        vocabulary.register_action("cms.page.publish", "Page published")
        assert log_event(event_type="DATA", action="cms.page.publish") is not None

    def test_strict_is_inert_when_audit_disabled(self, db, settings):
        settings.ICV_CORE_AUDIT_ENABLED = False
        settings.ICV_CORE_AUDIT_STRICT_VOCABULARY = True
        assert log_event(event_type="NOPE", action="nope") is None


# ---------------------------------------------------------------------------
# Scope key
# ---------------------------------------------------------------------------


def site_resolver(request):
    return getattr(request, "site_id", None)


def broken_resolver(request):
    raise RuntimeError("boom")


class TestScope:
    def test_unscoped_by_default(self, db, audit_on):
        entry = log_event(event_type="DATA", action="CREATE")
        assert entry.scope_ref == ""
        assert AuditEntry.objects.unscoped().count() == 1

    def test_explicit_scope_is_stringified(self, db, audit_on):
        entry = log_event(event_type="DATA", action="CREATE", scope_ref=42)
        assert entry.scope_ref == "42"
        assert list(AuditEntry.objects.for_scope(42)) == [entry]
        assert not AuditEntry.objects.for_scope("43").exists()

    def test_resolver_supplies_scope(self, db, audit_on, rf):
        audit_on.ICV_CORE_AUDIT_SCOPE_RESOLVER = "test_audit_vocabulary.site_resolver"
        request = rf.get("/")
        request.site_id = "site-7"
        entry = log_event(event_type="DATA", action="CREATE", request=request)
        assert entry.scope_ref == "site-7"

    def test_explicit_scope_beats_resolver(self, db, audit_on, rf):
        audit_on.ICV_CORE_AUDIT_SCOPE_RESOLVER = site_resolver
        request = rf.get("/")
        request.site_id = "site-7"
        entry = log_event(event_type="DATA", action="CREATE", request=request, scope_ref="")
        assert entry.scope_ref == ""

    def test_resolver_returning_none_is_unscoped(self, audit_on):
        audit_on.ICV_CORE_AUDIT_SCOPE_RESOLVER = site_resolver
        assert resolve_scope_ref(None, None) == ""

    def test_failing_resolver_never_blocks_the_write(self, db, audit_on, caplog):
        audit_on.ICV_CORE_AUDIT_SCOPE_RESOLVER = broken_resolver
        entry = log_event(event_type="DATA", action="CREATE")
        assert entry is not None and entry.scope_ref == ""
        assert "ICV_CORE_AUDIT_SCOPE_RESOLVER failed" in caplog.text

    def test_async_mode_passes_resolved_scope(self, db, audit_on, monkeypatch):
        from icv_core.audit import tasks

        calls = []

        class FakeTask:
            @staticmethod
            def delay(**kwargs):
                calls.append(kwargs)

        monkeypatch.setattr(tasks, "log_event_async", FakeTask, raising=False)
        log_event(event_type="DATA", action="CREATE", scope_ref="s1", async_mode=True)
        assert calls[0]["scope_ref"] == "s1"

    def test_task_writes_scope_and_defaults_unscoped(self, db):
        from icv_core.audit.tasks import log_event_async

        fn = getattr(log_event_async, "run", log_event_async)
        fn(event_type="DATA", action="CREATE", user_id=None, description="", metadata={}, scope_ref="s2")
        fn(event_type="DATA", action="CREATE", user_id=None, description="", metadata={})
        assert sorted(AuditEntry.objects.values_list("scope_ref", flat=True)) == ["", "s2"]

    def test_login_handler_records_scope(self, db, audit_on, rf):
        from icv_core.audit.handlers import log_login

        audit_on.ICV_CORE_AUDIT_SCOPE_RESOLVER = site_resolver
        user = User.objects.create_user(username="u", password="p")
        request = rf.get("/")
        request.site_id = 9
        log_login(sender=User, request=request, user=user)
        assert AuditEntry.objects.get().scope_ref == "9"


# ---------------------------------------------------------------------------
# AuthoredModel
# ---------------------------------------------------------------------------


class TestAuthoredModel:
    @pytest.fixture(autouse=True)
    def clear_user(self):
        _current_user.set(None)
        yield
        _current_user.set(None)

    def test_is_a_pure_mixin(self):
        assert AuthoredModel._meta.abstract
        assert not issubclass(AuthoredModel, BaseModel)
        assert issubclass(ComplianceModel, AuthoredModel)
        assert issubclass(ComplianceModel, BaseModel)

    def test_composes_with_a_plain_model(self, db, settings):
        settings.ICV_CORE_TRACK_CREATED_BY = True
        user = User.objects.create_user(username="author", password="p")
        _current_user.set(user)
        obj = ConcreteAuthoredModel.objects.create(name="x")
        assert obj.created_by == user and obj.updated_by == user
        assert isinstance(obj.pk, int)

    def test_compliance_model_fields_unchanged(self):
        names = [f.name for f in ConcreteComplianceModel._meta.get_fields()]
        for name in ("id", "created_at", "updated_at", "created_by", "updated_by"):
            assert name in names
