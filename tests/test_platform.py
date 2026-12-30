"""Platform administration uses real API dependencies and a rollback-only test database."""
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from test_tenant_integration import (
    context as context,  # noqa: PLC0414
)

from app.clients.provider_factory import ProviderDiagnosticError, ProviderFactory
from app.conf.config import settings
from app.core.deps import authenticate_token
from app.core.security import create_access_token
from app.models import ComplianceReport, Task, TaskExecution, User
from app.models.base import utc_now
from app.models.tenant import PLATFORM_ID, PLATFORM_ROLE
from app.scripts.platform_admin import provision, require_local
from app.services.sku_service import SkuService

PLATFORM = "/api/v1/platform"
COMPANIES = PLATFORM + "/companies"
ME = "/api/v1/auth/me"
LOGIN = "/api/v1/auth/login"


async def managed(context: dict) -> tuple[dict, dict]:
    db, client = context["session"], context["client"]
    auth = {"email": uuid4().hex + "@example.test", "password": uuid4().hex}
    await provision(db, mode="create", **auth)
    response = await client.post(LOGIN, json=auth)
    headers = {"Authorization": "Bearer " + response.json()["data"]["access_token"]}
    data = (await client.get(COMPANIES, params={"q": context["tenant_a"]}, headers=headers)).json()["data"]
    assert data["total"] == 1
    return headers, data["items"][0]


async def test_platform_and_tenant_permissions_are_disjoint(context: dict) -> None:
    client, db = context["client"], context["session"]
    headers, item = await managed(context)
    assert item["member_count"] == 2 and not item["busy"]
    assert set(item) == {"id", "name", "created_at", "updated_at", "status", "member_count", "busy"}
    me = (await client.get(ME, headers=headers)).json()["data"]
    assert me["role"] == PLATFORM_ROLE and me["tenant_id"] == PLATFORM_ID
    assert (await client.post("/api/v1/auth/refresh", headers=headers)).status_code == 200
    for path in ("skus", "tasks", "workspace/members", "system/status", "providers", "assets"):
        assert (await client.get("/api/v1/" + path, headers=headers)).status_code == 403
    with pytest.raises(HTTPException) as err:
        await authenticate_token(headers["Authorization"].split()[1], db)
    assert err.value.status_code == 403
    forged = {"Authorization": "Bearer " + create_access_token({
        "user_id": context["admin"], "tenant_id": context["tenant_a"], "role": PLATFORM_ROLE,
    })}
    assert (await client.get(COMPANIES, headers=forged)).status_code == 403
    assert (await client.get(PLATFORM + "/logs")).status_code == 403
    assert (await client.get(COMPANIES, headers=headers, params={"q": PLATFORM_ID})).json()["data"]["total"] == 0
    assert (await client.get(COMPANIES, headers=headers, params={"q": "%"})).json()["data"]["total"] == 0
    body = {"action": "suspend", "reason": "申请暂停", "expected_updated_at": item["updated_at"]}
    assert (await client.patch(COMPANIES + "/" + item["id"], json=body)).status_code == 403
    assert (await client.patch(COMPANIES + "/" + PLATFORM_ID, headers=headers, json=body)).status_code == 404


async def test_suspend_and_resume_invalidate_sessions_and_invites_and_audit(context: dict) -> None:
    client = context["client"]
    headers, item = await managed(context)
    email = uuid4().hex + "@example.test"
    invite = (await client.post("/api/v1/workspace/members", json={"name": "Guest", "email": email})).json()
    path = COMPANIES + "/" + item["id"]
    body = {"action": "suspend", "reason": " 暂停测试 ", "expected_updated_at": item["updated_at"]}
    for extra in ({"reason": "  "}, {"reason": "A" * 201}, {"action": "delete"}, {"status": "active"}):
        assert (await client.patch(path, json={**body, **extra}, headers=headers)).status_code == 422
    assert (await client.patch(path, json=body, headers=headers)).status_code == 200
    assert (await client.get(ME)).status_code == 401
    auth = {"email": context["admin"] + "@example.test", "password": "offline-test-password"}
    assert (await client.post(LOGIN, json=auth)).status_code == 400
    assert (await client.patch(path, json=body, headers=headers)).status_code == 409
    params = {"q": item["id"], "status": "disabled"}
    row = (await client.get(COMPANIES, headers=headers, params=params)).json()["data"]["items"][0]
    resume = {"action": "resume", "reason": "恢复测试", "expected_updated_at": row["updated_at"]}
    assert (await client.patch(path, json=resume, headers=headers)).status_code == 200
    assert (await client.get(ME)).status_code == 401
    assert (await client.post(LOGIN, json=auth)).status_code == 200
    assert (await client.patch(path, json=body, headers=headers)).status_code == 409
    assert (await client.post("/api/v1/workspace/activate", json={
        "code": invite["data"]["code"], "email": email, "password": uuid4().hex,
    })).status_code == 400
    entries = (await client.get(PLATFORM + "/logs", headers=headers)).json()["data"]["items"]
    assert [row["reason"] for row in entries if row["company_id"] == item["id"]] == ["恢复测试", "暂停测试"]


async def test_busy_company_and_product_protected(context: dict) -> None:
    client, db = context["client"], context["session"]
    headers, item = await managed(context)
    path = COMPANIES + "/" + item["id"]
    body = {"action": "suspend", "reason": "确认暂停", "expected_updated_at": item["updated_at"]}
    task = await db.get(Task, context["task"])
    task.status = "pending"
    await db.flush()
    for state in ("pending", "reviewing"):
        if state == "reviewing":
            task.status = "completed"
            report = ComplianceReport(tenant_id=task.tenant_id, task_id=task.id, sku_id=task.sku_id, status=state)
            db.add(report)
            await db.flush()
        row = (await client.get(COMPANIES, headers=headers, params={"q": item["id"]})).json()["data"]["items"][0]
        assert row["busy"] is True
        assert (await client.patch(path, json=body, headers=headers)).status_code == 409
        assert (await client.delete("/api/v1/skus/" + context["sku_a"])).status_code == 409
    report.create_time = utc_now() - timedelta(hours=1)
    attempt = TaskExecution(tenant_id=task.tenant_id, task_id=task.id, status="running")
    db.add(attempt)
    await db.flush()
    assert (await client.patch(path, json=body, headers=headers)).status_code == 409
    attempt.status = "completed"
    await db.flush()
    assert (await client.patch(path, json=body, headers=headers)).status_code == 200


async def test_setup_is_once_only_and_existing_members_cannot_be_promoted(context: dict, monkeypatch) -> None:
    db, client = context["session"], context["client"]
    email = uuid4().hex + "@example.test"
    auth = {"email": email, "password": uuid4().hex}
    monkeypatch.setattr("app.scripts.platform_admin.require_local", lambda: None)
    with pytest.raises(ValueError):
        await provision(db, context["admin"] + "@example.test", "create", uuid4().hex)
    await provision(db, email, "prepare")
    assert (await client.post(LOGIN, json=auth)).status_code == 400
    assert (await client.post("/api/v1/workspace/activate", json={**auth, "code": "invalid"})).status_code == 400
    with pytest.raises(ValueError):
        await provision(db, email, "finish", "short")
    await provision(db, mode="finish", **auth)
    with pytest.raises(ValueError):
        await provision(db, email, "finish", uuid4().hex)
    assert (await client.post(LOGIN, json=auth)).status_code == 200


def test_local_setup_rejects_other_targets(monkeypatch) -> None:
    monkeypatch.setattr(settings, "POSTGRES_DB", "agentic_commerce")
    monkeypatch.setattr(settings, "POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "APP_ENV", "prod")
    with pytest.raises(ValueError):
        require_local()
    monkeypatch.setattr(settings, "APP_ENV", "dev")
    monkeypatch.setattr(settings, "POSTGRES_HOST", "remote.example.test")
    with pytest.raises(ValueError):
        require_local()


async def test_expired_invite_does_not_reserve_email_forever(context: dict) -> None:
    db, client = context["session"], context["client"]
    email = uuid4().hex + "@example.test"
    member = User(tenant_id=context["tenant_b"], status="invited", role="operator",
                  email=email, name="Old", password="", invite_expires_at=utc_now() - timedelta(minutes=1))
    db.add(member)
    await db.flush()
    url = "/api/v1/workspace/members"
    assert (await client.post(url, json={"name": "New", "email": email.upper()})).status_code == 200
    assert (await client.post(url, json={"name": "Again", "email": email})).status_code == 409
    remaining = (await db.scalars(select(User).where(User.email == email, User.is_deleted == 0))).one()
    assert remaining.tenant_id == context["tenant_a"]
    for bad in ("a..b@example.com", "a@-example.com", ".x@example.test", "ab@example-.test"):
        assert (await client.post(url, json={"name": "Invalid", "email": bad})).status_code == 422


async def test_sku_input_and_extraction_reject_invalid_values(context: dict, monkeypatch, caplog) -> None:
    client = context["client"]
    for bad in ({"code": " "}, {"name": "A" * 257}, {"category": " "}, {"description": "X" * 1025}):
        assert (await client.post("/api/v1/skus", json={
            "code": "VALID", "name": "Test", "category": "Test", **bad,
        })).status_code == 422
    llm = AsyncMock()
    llm.chat_completion.return_value = {"content": "private-invalid-model-output"}
    monkeypatch.setattr(ProviderFactory, "get_llm_client", lambda: llm)
    with pytest.raises(ProviderDiagnosticError):
        await SkuService(context["session"]).extract_specs("Test")
    assert "private-invalid-model-output" not in caplog.text
