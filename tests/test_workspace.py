"""Company onboarding, shared ownership and cost reporting against disposable PostgreSQL."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select
from test_tenant_integration import (
    context as context,  # noqa: PLC0414 -- shared rollback fixture
)

from app.conf.config import settings
from app.core.security import create_access_token
from app.models import (
    Asset,
    ComplianceReport,
    Copy,
    OperationLog,
    Task,
    TaskNodeRun,
    User,
)
from app.models.base import utc_now
from app.services.delivery_content import DELIVERY_MEDIA


def as_member(ctx: dict) -> dict:
    return {"Authorization": "Bearer " + create_access_token({
        "tenant_id": ctx["tenant_a"], "user_id": ctx["operator"], "role": "admin",
    })}


async def test_company_registration_and_separate_workspace(context, monkeypatch):
    client = context["client"]
    email = uuid4().hex + "@example.test"
    body = {"company": "Team B", "name": "Boss", "email": email.upper(), "password": uuid4().hex}
    path = "/api/v1/workspace/register"
    monkeypatch.setattr(settings, "ALLOW_WORKSPACE_REGISTRATION", False)
    assert (await client.post(path, json=body)).status_code == 403
    monkeypatch.setattr(settings, "ALLOW_WORKSPACE_REGISTRATION", True)
    assert (await client.post(path, json={**body, "tenant_id": context["tenant_a"]})).status_code == 422
    assert (await client.post(path, json=body)).status_code == 200
    assert (await client.post(path, json={**body, "email": email})).status_code == 409
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": body["password"]})
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    me = (await client.get("/api/v1/auth/me", headers=headers)).json()["data"]
    assert me["role"] == "admin" and me["tenant_name"] == "Team B" and not me["environment_credentials"]
    assert me["tenant_id"] != context["tenant_a"]
    assert (await client.get("/api/v1/skus", headers=headers)).json()["data"]["total"] == 0
    assert (await client.post("/api/v1/skus/extract-specs", headers=headers,
                              json={"description": "Blue mug"})).status_code == 503
    assert (await client.get("/api/v1/tasks/" + context["task"], headers=headers)).status_code == 404
    created = await client.post("/api/v1/skus", headers=headers,
                                json={"code": "TEST-A", "name": "Same code", "category": "Test"})
    assert created.status_code == 200
    assert (await client.post("/api/v1/tasks", json={"sku_id": created.json()["data"]["id"]},
                              headers=headers)).status_code == 503
    assert (await client.get("/api/v1/tasks", headers=headers)).json()["data"]["total"] == 0
    assert (await client.post("/api/v1/providers", headers=headers, json={
        "name": "server", "type": "image", "config": {"credential_source": "environment", "model": "image"},
    })).status_code == 503


async def test_invite_reissue_accept_transfer_and_revoke_old_login(context):
    db, client = context["session"], context["client"]
    email = uuid4().hex + "@example.test"
    payload = {"email": email, "name": "Lucy"}
    members = "/api/v1/workspace/members"
    assert (await client.post(members, json=payload, headers=as_member(context))).status_code == 403
    first = (await client.post(members, json=payload)).json()["data"]["code"]
    result = await client.get(members)
    assert first not in result.text and "invite_digest" not in result.text and "password" not in result.text
    member = next(row for row in result.json()["data"]["items"] if row["name"] == "Lucy")
    url = members + "/" + member["id"]
    password = uuid4().hex
    activate = "/api/v1/workspace/activate"
    auth = {"email": email, "password": password}
    fresh = (await client.patch(url, json={"action": "renew"})).json()["data"]["code"]
    assert (await client.post(activate, json={**auth, "code": first})).status_code == 400
    assert (await client.post(activate, json={**auth, "code": fresh})).status_code == 200
    assert (await client.post(activate, json={**auth, "code": fresh})).status_code == 400
    token = (await client.post("/api/v1/auth/login", json=auth)).json()["data"]["access_token"]
    headers = {"Authorization": "Bearer " + token}
    response = await client.post("/api/v1/skus", json={"code": "AAA", "name": "A", "category": "C"}, headers=headers)
    sku_id = response.json()["data"]["id"]
    rows = (await client.get("/api/v1/skus?mine=true", headers=headers)).json()["data"]
    assert rows["total"] == 1 and rows["items"][0]["assignee_ids"] == [member["id"]]
    assert (await client.patch(url, json={"action": "disable"})).status_code == 409
    assert (await client.patch(url, json={"action": "disable", "successor_id": context["sku_b"]})).status_code == 422
    result = await client.patch(url, json={"action": "disable", "successor_id": context["operator"]})
    assert result.json()["data"]["transferred"] == 1
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 401
    assert (await client.patch(url, json={"action": "enable"})).status_code == 200
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 401
    assert (await client.get("/api/v1/skus/" + sku_id)).json()["data"]["assignee_ids"] == [context["operator"]]
    assert (await client.patch(members + "/" + context["admin"], json={"action": "disable"})).status_code == 403
    assert await db.scalar(select(OperationLog.id).where(OperationLog.target_id == sku_id))
    assert fresh not in (await client.get("/api/v1/audit/logs")).text


async def test_invitation_expiry_cancellation_and_cross_company_ids(context):
    db, client = context["session"], context["client"]
    email = uuid4().hex + "@example.test"
    member_url = "/api/v1/workspace/members"
    invitation = (await client.post(member_url, json={"name": "New", "email": email})).json()["data"]
    user = await db.scalar(select(User).where(User.email == email))
    user.invite_expires_at = utc_now() - timedelta(minutes=5)
    other = User(id=uuid4().hex, tenant_id=context["tenant_b"], email=uuid4().hex + "@example.test",
                 password="", name="Other")
    db.add(other)
    await db.flush()
    assert (await client.post("/api/v1/workspace/activate", json={
        "email": email, "password": uuid4().hex, "code": invitation["code"],
    })).status_code == 400
    response = await client.get(member_url, headers=as_member(context))
    assert email not in response.text and "email" not in response.text
    assert other.id not in (await client.get(member_url)).text
    assert (await client.patch(member_url + "/" + other.id, json={"action": "disable"})).status_code == 404
    assert (await client.patch(member_url + "/" + user.id, json={"action": "revoke"})).status_code == 200
    assert (await client.post(member_url, json={"name": "New", "email": email})).status_code == 200
    url = "/api/v1/skus/" + context["sku_a"] + "/assignees"
    result = await client.put(url, json={"assignee_ids": [other.id], "previous_ids": []})
    assert result.status_code == 422


async def test_shared_owners_complete_the_workflow_and_cannot_change_colleagues_products(context, monkeypatch):
    client, db = context["client"], context["session"]
    company, sku, task = context["tenant_a"], context["sku_a"], context["task"]
    from app.core.provider_keys import new_encryption_key

    monkeypatch.setattr(settings, "ENV_PROVIDER_TENANT_ID", company)
    monkeypatch.setattr(settings, "DASHSCOPE_API_KEY", "offline-company-key")
    monkeypatch.setattr(settings, "WANX_API_KEY", "")
    monkeypatch.setattr(settings, "PROVIDER_ENCRYPTION_KEY", new_encryption_key())
    headers = as_member(context)
    common = {"tenant_id": company, "sku_id": sku, "task_id": task, "execution_id": uuid4().hex}
    (await db.get(Task, task)).execution_id = common["execution_id"]
    report, copy = ComplianceReport(**common, passed=1, status="passed"), Copy(**common, title="Mug")
    media = [Asset(**common, type=kind, sub_type=sub, status="completed", url="https://example.test/file")
             for kind, sub in DELIVERY_MEDIA]
    db.add_all([report, copy, *media])
    await db.flush()
    manage = f"/api/v1/skus/{sku}/assignees"
    body = {"assignee_ids": [context["operator"], context["admin"]], "previous_ids": []}
    approve = f"/api/v1/compliance/tasks/{task}/human-review"
    approval = {"report_id": report.id, "decision": "approved"}
    for method, path, payload in [
        ("PUT", manage, body), ("PUT", f"/api/v1/skus/{sku}", {"name": "X"}),
        ("DELETE", f"/api/v1/skus/{sku}", None), ("POST", "/api/v1/tasks", {"sku_id": sku}),
        ("POST", f"/api/v1/tasks/{task}/run", None),
        ("POST", f"/api/v1/tasks/{task}/cancel", {"execution_id": common["execution_id"]}),
        ("PUT", "/api/v1/copies/" + copy.id, {"title": "X"}), ("POST", approve, approval),
        ("DELETE", "/api/v1/assets/" + media[0].id, None),
        ("POST", "/api/v1/batches", {"name": "foreign", "sku_ids": [sku]}),
    ]:
        assert (await client.request(method, path, json=payload, headers=headers)).status_code == 403, path
    assert (await client.get("/api/v1/tasks?mine=true", headers=headers)).json()["data"]["total"] == 0
    assert (await client.put(manage, json=body)).status_code == 200
    assert (await client.put(manage, json=body)).status_code == 409
    assert (await client.get("/api/v1/tasks?mine=true", headers=headers)).json()["data"]["total"] == 1
    result = await client.get("/api/v1/skus?mine=true", headers=headers)
    assert result.json()["data"]["items"][0]["latest_task"]["id"] == task
    assert (await client.put("/api/v1/skus/" + sku, json={"name": "Cup"}, headers=headers)).status_code == 200
    response = await client.post(approve, json=approval, headers=headers)
    assert response.json()["data"]["human_review"]["reviewer_id"] == context["operator"]
    assert (await client.post("/api/v1/packages/export", json={"task_id": task}, headers=headers)).status_code == 200
    assert (await client.post("/api/v1/tasks", json={"sku_id": sku}, headers=headers)).status_code == 200
    assert (await client.post("/api/v1/batches", json={"name": "A", "sku_ids": [sku]}, headers=headers)).status_code == 200
    assert (await client.put(manage, json={"previous_ids": body["assignee_ids"],
                                           "assignee_ids": [context["admin"]]})).status_code == 200
    assert (await client.post(approve, json=approval, headers=headers)).status_code == 403


async def test_period_results_exclude_other_workspaces_and_superseded_reviews(context):
    client, db = context["client"], context["session"]
    tenant, sku, task = context["tenant_a"], context["sku_a"], context["task"]
    approved = Task(id=uuid4().hex, sku_id=sku, tenant_id=tenant, status="completed")
    old = Task(id=uuid4().hex, sku_id=sku, tenant_id=tenant, status="failed", create_time=utc_now()-timedelta(days=31))
    common = {"tenant_id": tenant, "sku_id": sku, "passed": 1, "status": "passed"}
    db.add_all([
        approved, old, Task(tenant_id=tenant, sku_id=sku, status="failed"),
        Task(tenant_id=context["tenant_b"], sku_id=context["sku_b"], status="failed"),
        ComplianceReport(**common, task_id=task, human_decision="approved", create_time=utc_now()-timedelta(days=1)),
        ComplianceReport(**common, task_id=task), ComplianceReport(**common, task_id=approved.id, human_decision="approved"),
        TaskNodeRun(tenant_id=tenant, task_id=task, cost=0.01, node_name="a"),
        TaskNodeRun(tenant_id=tenant, task_id=task, cost=0.25, node_name="b"),
        TaskNodeRun(tenant_id=tenant, task_id=old.id, cost=100, node_name="b"),
        TaskNodeRun(tenant_id=context["tenant_b"], task_id=task, cost=100, node_name="c"),
    ])
    await db.flush()
    metrics = (await client.get("/api/v1/audit/results")).json()["data"]
    assert (metrics["tasks"], metrics["approved"], metrics["waiting"], metrics["failed"]) == (3, 1, 1, 1)
    assert metrics["cost"] == 0.26 and metrics["approved_products"] == 1
    assert len(metrics["products"]) == 1 and metrics["products"][0]["cost"] == 0.26
    for outcome, expected in [("waiting", task), ("approved", approved.id)]:
        matches = (await client.get(f"/api/v1/tasks?days=30&outcome={outcome}")).json()["data"]
        assert matches["total"] == 1 and matches["items"][0]["id"] == expected
