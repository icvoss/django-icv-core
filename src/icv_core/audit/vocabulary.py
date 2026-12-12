"""
Extensible audit vocabulary (#11).

``AuditEntry.EventType`` and ``AuditEntry.Action`` are the built-in values.
Packages and consumers add their own with :func:`register_event_type` and
:func:`register_action`, normally from ``AppConfig.ready()``::

    from icv_core.audit.vocabulary import register_action, register_event_type

    class BillingConfig(AppConfig):
        def ready(self):
            register_event_type("BILLING", "Billing")
            register_action("billing.refund_issued", "Refund issued")

Registered values become field choices (so the admin and
``get_action_display()`` show their labels) without a migration: the
``event_type`` and ``action`` fields take their choices from
:func:`event_type_choices` and :func:`action_choices`, which Django calls
each time it needs them.

Unregistered values are still written, as they always were.
``ICV_CORE_AUDIT_STRICT_VOCABULARY = True`` makes
:func:`icv_core.audit.services.log_event` refuse them with ``ValueError``,
which catches a misspelt action at the call site instead of in a report.

Namespacing: a package registers dotted, lower-case actions prefixed with
its own name (``cms.page.publish``) so two packages cannot collide; the
built-ins are the un-prefixed upper-case values.
"""

from __future__ import annotations

from threading import RLock

#: Must match ``AuditEntry.event_type.max_length``.
EVENT_TYPE_MAX_LENGTH = 50
#: Must match ``AuditEntry.action.max_length``.
ACTION_MAX_LENGTH = 100

_lock = RLock()
_event_types: dict[str, str] = {}
_actions: dict[str, str] = {}
_builtins_loaded = False


def _ensure_builtins() -> None:
    """Seed the registries from the built-in TextChoices (once, lazily).

    Lazy because the enums live on ``AuditEntry`` and this module must be
    importable before the app registry is ready.
    """
    global _builtins_loaded
    if _builtins_loaded:
        return
    with _lock:
        if _builtins_loaded:
            return
        from icv_core.audit.models import AuditEntry

        for value, label in AuditEntry.EventType.choices:
            _event_types.setdefault(value, label)
        for value, label in AuditEntry.Action.choices:
            _actions.setdefault(value, label)
        _builtins_loaded = True


def _register(registry: dict[str, str], kind: str, max_length: int, value: str, label: str | None) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError(f"Audit {kind} must be a non-empty string without surrounding whitespace; got {value!r}.")
    if len(value) > max_length:
        raise ValueError(f"Audit {kind} {value!r} is longer than {max_length} characters.")
    _ensure_builtins()
    label = label if label is not None else value
    with _lock:
        existing = registry.get(value)
        if existing is not None and str(existing) != str(label):
            raise ValueError(f"Audit {kind} {value!r} is already registered with label {existing!r}.")
        registry[value] = label
    return value


def register_event_type(value: str, label: str | None = None) -> str:
    """Register an audit event type. Idempotent for the same label.

    Raises:
        ValueError: If ``value`` is blank, too long, or already registered
            with a different label.
    """
    return _register(_event_types, "event type", EVENT_TYPE_MAX_LENGTH, value, label)


def register_action(value: str, label: str | None = None) -> str:
    """Register an audit action. Idempotent for the same label.

    Raises:
        ValueError: If ``value`` is blank, too long, or already registered
            with a different label.
    """
    return _register(_actions, "action", ACTION_MAX_LENGTH, value, label)


def event_type_choices() -> list[tuple[str, str]]:
    """Every registered event type as ``(value, label)``; the field's choices."""
    _ensure_builtins()
    return list(_event_types.items())


def action_choices() -> list[tuple[str, str]]:
    """Every registered action as ``(value, label)``; the field's choices."""
    _ensure_builtins()
    return list(_actions.items())


def is_registered_event_type(value: str) -> bool:
    _ensure_builtins()
    return value in _event_types


def is_registered_action(value: str) -> bool:
    _ensure_builtins()
    return value in _actions


def validate(event_type: str, action: str) -> None:
    """Refuse unregistered values when ``ICV_CORE_AUDIT_STRICT_VOCABULARY`` is on.

    Raises:
        ValueError: Naming the unregistered value.
    """
    from icv_core.conf import get_setting

    if not get_setting("AUDIT_STRICT_VOCABULARY", False):
        return
    if not is_registered_event_type(event_type):
        raise ValueError(
            f"Unregistered audit event type {event_type!r}. "
            "Register it with icv_core.audit.vocabulary.register_event_type()."
        )
    if not is_registered_action(action):
        raise ValueError(
            f"Unregistered audit action {action!r}. Register it with icv_core.audit.vocabulary.register_action()."
        )


__all__ = [
    "ACTION_MAX_LENGTH",
    "EVENT_TYPE_MAX_LENGTH",
    "action_choices",
    "event_type_choices",
    "is_registered_action",
    "is_registered_event_type",
    "register_action",
    "register_event_type",
    "validate",
]
