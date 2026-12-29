"""Two authenticated company colleagues, a second tenant and offline model transports."""

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select
from test_tenant_integration import (
    context as context,  # noqa: PLC0414 -- shared rollback fixture
)
from test_tenant_integration import (
    provider_context as provider_context,  # noqa: PLC0414 -- shared provider fixture
)

from app.clients import provider_factory
from app.clients.provider_factory import ProviderFactory
from app.conf.config import settings
from app.core.provider_context import active_providers
from app.core.provider_keys import ProviderConfigurationError
from app.core.security import create_access_token
from app.core.task_execution import ExecutionContext, active_execution
from app.models import Sku, Task
from app.models.provider import Provider
from app.models.task_execution import TaskExecution
from app.services import workflow_checkpoint
from app.services.provider_runtime import load_snapshot, resolve_binding

BASE = "/api/v1/providers"
PRIVATE = BASE + "?scope=personal"


def auth(ctx: dict) -> dict[str, str]:
    token = create_access_token({"user_id": ctx["operator"], "tenant_id": ctx["tenant_a"]})
    return {"Authorization": "Bearer " + token}


def model(name: str = "personal-choice", service: str = "dashscope", kind: str = "llm") -> dict:
    return {
        "type": kind, "name": name, "is_default": 1, "api_key": "offline-private-key",
        "config": {"service": service, "credential_source": "stored", "model": name},
    }


async def test_personal_scope_is_private_even_from_company_admin(provider_context):
    ctx = provider_context
    client, db, member = ctx["client"], ctx["session"], auth(ctx)
    payload = model()
    response = await client.post(PRIVATE, json=payload, headers=member)
    assert response.status_code == 200
    ident = response.json()["data"]["id"]
    row = await db.get(Provider, ident)
    assert row.owner_id == ctx["operator"] and row.api_key_enc != payload["api_key"]
    assert (await client.post(PRIVATE, json=payload, headers=member)).status_code == 409
    assert (await client.post(PRIVATE, json={**payload, "api_key": "admin-private"})).status_code == 200
    landing = await client.get(PRIVATE, headers=member)
    assert "offline-private-key" not in landing.text and row.api_key_enc not in landing.text
    assert ctx["default"].id not in landing.text
    assert [p["id"] for p in landing.json()["data"]["items"]] == [ident]
    assert ident not in (await client.get(BASE)).text
    assert ident not in (await client.get(PRIVATE)).text
    for url in (BASE + "/" + ident, BASE + "/" + ident + "?scope=personal"):
        assert (await client.put(url, json={"is_default": 0})).status_code == 404
    assert (await client.delete(f"{BASE}/{ident}?scope=personal")).status_code == 404
    assert (await client.post(f"{BASE}/{ident}/test?scope=personal")).status_code == 404
    assert (await client.post(f"{BASE}/{ctx['default'].id}/test?scope=personal", headers=member)).status_code == 404
    assert (await client.put(f"{BASE}/{ctx['other'].id}?scope=personal", headers=member, json={"name": "x"})).status_code == 404
    assert (await client.post(PRIVATE, json={**payload, "owner_id": ctx["admin"]}, headers=member)).status_code == 422
    assert (await client.get(BASE, headers=member)).status_code == 403
    assert (await load_snapshot(db, ctx["tenant_a"])).get("llm").provider_id == ctx["default"].id
    assert (await load_snapshot(db, ctx["tenant_a"], user_id=ctx["admin"])).get("llm").api_key == "admin-private"
    assert (await load_snapshot(db, ctx["tenant_a"], user_id=ctx["operator"])).get("llm").provider_id == ident
    assert (await load_snapshot(db, ctx["tenant_b"], user_id=ctx["operator"])).get("llm").provider_id == ctx["other"].id


async def test_reuse_only_own_same_vendor_key_and_switch_back(provider_context, monkeypatch):
    ctx = provider_context
    client, db, member = ctx["client"], ctx["session"], auth(ctx)
    monkeypatch.setattr(settings, "ENV_PROVIDER_TENANT_ID", ctx["tenant_a"])
    payload = model()
    ident = (await client.post(PRIVATE, json=payload, headers=member)).json()["data"]["id"]
    row = await db.get(Provider, ident)
    override = f"{BASE}/{ident}?scope=personal"
    update = {"config": {"model": "forbidden", "credential_source": "environment"}}
    assert (await client.put(override, headers=member, json=update)).status_code == 503
    assert (await client.put(override, headers=member, json={"api_key": ""})).status_code == 503
    same = model("another")
    same.pop("api_key")
    same["key_from"] = ident
    assert (await client.post(PRIVATE, json=same)).status_code == 404
    assert (await client.post(PRIVATE, headers=member, json={**same, "key_from": ctx["default"].id})).status_code == 404
    other = {**same, "config": {**same["config"], "service": "openai"}}
    assert (await client.post(PRIVATE, headers=member, json=other)).status_code == 503
    copied = await client.post(PRIVATE, headers=member, json=same)
    assert copied.status_code == 200
    second = await db.get(Provider, copied.json()["data"]["id"])
    await db.refresh(row)
    assert row.is_default == 0 and row.api_key_enc != second.api_key_enc
    assert resolve_binding(second).api_key == payload["api_key"]
    assert (await client.delete(override, headers=member)).status_code == 200
    assert not row.api_key_enc and row.is_deleted
    second_url = f"{BASE}/{second.id}?scope=personal"
    assert (await client.put(second_url, headers=member, json={"is_default": 0})).status_code == 200
    summary = (await client.get(BASE + "/effective", headers=member)).json()["data"]["effective"]
    assert summary[0]["model"] == ctx["default"].config["model"] and summary[0]["source"] == "workspace"
    assert (await client.put(second_url, headers=member, json={"is_default": 1})).status_code == 200
    second.api_key_enc = "broken"
    await db.flush()
    with pytest.raises(ProviderConfigurationError):
        await load_snapshot(db, ctx["tenant_a"], user_id=ctx["operator"])


@pytest.mark.parametrize("service,host,embedding", [
    ("zhipu", "https://open.bigmodel.cn/api/paas/v4", "embedding-3"),
    ("openai", "https://api.openai.com/v1", "text-embedding-3-small"),
])
async def test_personal_vendor_test_and_product_extraction(provider_context, monkeypatch, service, host, embedding):
    ctx = provider_context
    client, member = ctx["client"], auth(ctx)
    http = AsyncMock()
    http.__aenter__.return_value = http
    monkeypatch.setattr(provider_factory.httpx, "AsyncClient", lambda **kw: http)
    payload = model("offline-model", service)
    ident = (await client.post(PRIVATE, json=payload, headers=member)).json()["data"]["id"]
    http.post.assert_not_awaited()
    completion = httpx.Response(200, json={"choices": [{"message": {"content": '{"color":"white"}'}}]})
    http.post.side_effect = [
        completion, httpx.Response(200, json={"data": [{"embedding": [0.2] * 1024}]}), completion,
        httpx.Response(403, json={"error": "offline-private-key"}),
    ]
    response = await client.post(f"{BASE}/{ident}/test?scope=personal", headers=member)
    assert response.status_code == 200
    assert response.json()["data"]["embedding_dimensions"] == 1024
    result = await client.post("/api/v1/skus/extract-specs", json={"description": "White mug"}, headers=member)
    assert result.status_code == 200
    requests = http.post.await_args_list
    assert [req.args[0] for req in requests] == [host + path for path in ("/chat/completions", "/embeddings", "/chat/completions")]
    assert all(req.kwargs["headers"]["Authorization"] == "Bearer offline-private-key" for req in requests)
    assert requests[1].kwargs["json"]["dimensions"] == 1024
    assert requests[1].kwargs["json"]["model"] == embedding
    denied = await client.post(f"{BASE}/{ident}/test?scope=personal", headers=member)
    assert denied.status_code >= 400 and payload["api_key"] not in denied.text
    assert active_providers.get() is None


async def test_incomplete_personal_workflow_is_rejected_before_spending(provider_context, monkeypatch):
    ctx = provider_context
    client, db = ctx["client"], ctx["session"]
    monkeypatch.setattr(settings, "ENV_PROVIDER_TENANT_ID", ctx["tenant_a"])
    monkeypatch.setattr(settings, "DASHSCOPE_API_KEY", "")
    monkeypatch.setattr(settings, "WANX_API_KEY", "")
    monkeypatch.setattr(settings, "ALLOW_MOCK_ASSETS", True)
    assert (await client.post(PRIVATE, json=model())).status_code == 200
    response = await client.post("/api/v1/tasks", json={"sku_id": ctx["sku_a"]})
    assert response.status_code == 503 and "图片、视频" in response.text
    assert await db.scalar(select(TaskExecution.id).where(TaskExecution.tenant_id == ctx["tenant_a"])) is None
    http = AsyncMock()
    http.__aenter__.return_value = http
    http.post.return_value = httpx.Response(403, json={"message": "sensitive"})
    monkeypatch.setattr(provider_factory.httpx, "AsyncClient", lambda **kw: http)
    with pytest.raises(provider_factory.EmbeddingAccessError):
        await provider_factory.QwenLLMClient("offline-key").get_embedding("white mug")


@pytest.mark.parametrize("action", ["new", "batch", "retry"])
async def test_enqueued_workflow_freezes_submitter_and_workspace_fallback(provider_context, monkeypatch, action):
    ctx = provider_context
    client, db, member = ctx["client"], ctx["session"], auth(ctx)
    sku = await db.get(Sku, ctx["sku_a"])
    sku.assignee_ids = [ctx["operator"]]
    await db.flush()
    for kind in ("image", "video"):
        payload = {**model("company-" + kind, kind=kind), "api_key": "offline-shared"}
        assert (await client.post(BASE, json=payload)).status_code == 200
    payload = model("my-choice", service="openai")
    ident = (await client.post(PRIVATE, json=payload, headers=member)).json()["data"]["id"]
    if action == "batch":
        result = await client.post("/api/v1/batches", headers=member,
                                   json={"name": "batch", "sku_ids": [sku.id], "config": {}})
        assert result.status_code == 200
        task = await db.scalar(select(Task).where(Task.batch_id == result.json()["data"]["batch_id"]))
    else:
        result = (await client.post("/api/v1/tasks", headers=member, json={"sku_id": sku.id, "config": {}})
                  if action == "new" else await client.post(f"/api/v1/tasks/{ctx['task']}/run", headers=member))
        assert result.status_code == 200
        task = await db.get(Task, result.json()["data"]["task_id"])
    execution = await db.get(TaskExecution, task.execution_id)
    assert execution.created_by == ctx["operator"]
    assert "offline-private-key" not in str(execution.provider_snapshot_enc)
    assert ident not in str(task.config)
    assert (await client.delete(f"{BASE}/{ident}?scope=personal", headers=member)).status_code == 200
    execution.status = "running"
    await db.flush()

    @asynccontextmanager
    async def session():
        yield db

    monkeypatch.setattr(workflow_checkpoint, "AsyncSessionLocal", session)
    token = active_execution.set(ExecutionContext(task.tenant_id, task.id, execution.id))
    try:
        async with workflow_checkpoint.workflow_providers(task.tenant_id, task.id):
            llm = ProviderFactory.get_llm_client()
            assert llm.service == "openai" and llm.api_key == payload["api_key"]
            assert ProviderFactory.get_image_client().api_key == "offline-shared"
            assert ProviderFactory.get_video_client().api_key == "offline-shared"
        async with workflow_checkpoint.frozen_provider_scope("llm"):
            assert ProviderFactory.get_llm_client().model == "my-choice"
        assert active_providers.get() is None
    finally:
        active_execution.reset(token)
