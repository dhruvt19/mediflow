"""P0 regressions independent of database availability; no persisted fake state."""

from __future__ import annotations

import ast
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import IdempotencyKeyReusedError, PermissionDeniedError
from app.dependencies.rbac import require_admin
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.user import UserCreate
from app.services.auth_service import AuthService
from app.services.idempotency_service import IdempotencyService


def _routes() -> list[tuple[str, ast.Lambda]]:
    result = []
    root = Path(__file__).resolve().parents[1] / "app/api/v1/endpoints"
    for path in sorted(root.glob("*.py")):
        for handler in ast.parse(path.read_text()).body:
            if not isinstance(handler, ast.FunctionDef):
                continue
            for call in ast.walk(handler):
                if not (
                    isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Name)
                    and call.func.id == "run_idempotent"
                ):
                    continue
                checks = [item.value for item in call.keywords if item.arg == "authorize"]
                assert len(checks) == 1 and isinstance(checks[0], ast.Lambda), handler.name
                result.append((f"{path.stem}.{handler.name}", checks[0]))
    return result


@pytest.mark.parametrize(
    "route,expression",
    _routes(),
    ids=lambda item: item if isinstance(item, str) else "authorization",
)
def test_every_http_cache_path_runs_its_authorization_before_lookup(
    route: str, expression: ast.Lambda
) -> None:
    """Exercise each actual route callback against an unauthorized policy result.

    Resource policies are stubbed here; connected probes verify their actual
    ownership predicates. The cache contains protected data but must stay unread.
    """
    names = {item.id for item in ast.walk(expression) if isinstance(item, ast.Name)}
    environment = {name: Mock() for name in names}
    for name, value in environment.items():
        if name.endswith("_service"):
            method = next(
                item.attr
                for item in ast.walk(expression)
                if isinstance(item, ast.Attribute)
                and isinstance(item.value, ast.Name)
                and item.value.id == name
            )
            getattr(value, method).side_effect = PermissionDeniedError()
    environment.update(
        current_user=SimpleNamespace(role=UserRole.DOCTOR), require_admin=require_admin
    )
    authorize = eval(compile(ast.Expression(expression), route, "eval"), environment)
    service = IdempotencyService(Mock())
    service._repository = Mock()
    operation = Mock()
    with pytest.raises(PermissionDeniedError):
        service.run(
            idempotency_key="existing-key",
            endpoint=route,
            request_fingerprint="same",
            operation=operation,
            authorize=authorize,
        )
    service._repository.create_placeholder.assert_not_called()
    service._repository.get.assert_not_called()
    operation.assert_not_called()


def _cached_service() -> IdempotencyService:
    service = IdempotencyService(Mock())
    service._repository = Mock()
    service._repository.create_placeholder.side_effect = IntegrityError("", {}, Exception())
    service._repository.delete_expired_key.return_value = 0  # the reservation is current
    service._repository.get.return_value = SimpleNamespace(
        request_fingerprint="same",
        response_status_code=200,
        response_body={"content": "synthetic-protected-clinical-content"},
    )
    return service


def test_replay_reauthorizes_after_transaction_rollback() -> None:
    service = _cached_service()
    authorize = Mock(side_effect=[None, PermissionDeniedError()])
    with pytest.raises(PermissionDeniedError):
        service.run(
            idempotency_key="existing-key",
            endpoint="document",
            request_fingerprint="same",
            operation=Mock(),
            authorize=authorize,
        )
    assert authorize.call_count == 2
    service._session.rollback.assert_called_once()
    service._repository.get.assert_not_called()


def test_authorized_replay_keeps_response_and_does_not_repeat_mutation() -> None:
    service = _cached_service()
    operation, authorize = Mock(), Mock()
    result = service.run(
        idempotency_key="existing-key",
        endpoint="document",
        request_fingerprint="same",
        operation=operation,
        authorize=authorize,
    )
    assert result == (200, {"content": "synthetic-protected-clinical-content"})
    assert authorize.call_count == 2
    operation.assert_not_called()


def test_authorized_changed_payload_keeps_key_reused_contract() -> None:
    service = _cached_service()
    with pytest.raises(IdempotencyKeyReusedError):
        service.run(
            idempotency_key="existing-key",
            endpoint="document",
            request_fingerprint="changed",
            operation=Mock(),
            authorize=Mock(),
        )


@pytest.mark.parametrize("key", [None, "fresh"])
def test_failed_operation_never_commits_a_partial_response(key: str | None) -> None:
    service = IdempotencyService(Mock())
    service._repository = Mock()
    with pytest.raises(ValueError):
        service.run(
            idempotency_key=key,
            endpoint="document",
            request_fingerprint="same",
            operation=Mock(side_effect=ValueError("synthetic failure")),
            authorize=Mock(),
        )
    service._session.commit.assert_not_called()
    service._repository.store_response.assert_not_called()


def _payload(role: UserRole) -> UserCreate:
    return UserCreate(
        email="synthetic-p0@example.com",
        password="Synthetic-only-p0-password-12",
        full_name="Synthetic",
        role=role,
    )


def _caller(role: UserRole) -> User:
    return User(
        id=uuid.uuid4(),
        email=f"synthetic-p0-{role.value}@example.com",
        password_hash="unused",
        full_name="Synthetic caller",
        role=role,
        is_active=True,
    )


@pytest.mark.parametrize("role", [UserRole.ADMIN, UserRole.DOCTOR])
def test_non_admin_account_creation_never_reaches_user_persistence(role: UserRole) -> None:
    # AUD-006: there is no self-service registration; only administrators create accounts.
    service = AuthService(Mock())
    service._users = Mock()
    with pytest.raises(PermissionDeniedError):
        service.create_user(_payload(role), created_by=_caller(UserRole.DOCTOR))
    service._users.create.assert_not_called()
    service._session.commit.assert_not_called()


@pytest.mark.parametrize("role", [UserRole.DOCTOR, UserRole.ADMIN])
def test_administrator_assigns_the_requested_role_on_the_server(role: UserRole) -> None:
    service = AuthService(Mock())
    service._users = Mock()
    service.create_user(_payload(role), created_by=_caller(UserRole.ADMIN))
    assert service._users.create.call_args.kwargs["role"] is role


def test_trusted_provisioning_assigns_admin_independently_of_payload_role() -> None:
    service = AuthService(Mock())
    service._users = Mock()
    service.provision_admin(_payload(UserRole.DOCTOR))
    assert service._users.create.call_args.kwargs["role"] is UserRole.ADMIN
