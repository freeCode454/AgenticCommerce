"""Offline version management tests using real PostgreSQL transactions and API routes."""

from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest_asyncio
from sqlalchemy import select
from test_task_queue import queue_db as queue_db
from test_task_revision import COPY, source as source

from app.core.deps import get_current_user_and_tenant, get_db
from app.models import Asset, ComplianceReport, Copy, OperationLog, Sku, Task, TaskExecution
from app.services.compliance_service import ComplianceService
from app.services.task_service import TaskService


@pytest_asyncio.fixture
async def versions(source):
    from main import app

    ctx = source
    ctx.actor = {"user_id": ctx.user_id, "tenant_id": ctx.a, "role": "operator", "name": "QA"}
    ctx.base = f"/api/v1/skus/{ctx.sku_a}/versions"
    ctx.live = ctx.base + "/t_" + ctx.tid
    ctx.params = {"task_id": ctx.tid}
    async with ctx.sessions() as db:
        task = await db.get(Task, ctx.tid)
        ctx.copy = await db.scalar(select(Copy.id).where(Copy.task_id == ctx.tid))
        ctx.asset = await db.scalar(select(Asset.id).where(Asset.task_id == ctx.tid))
        sku = await db.get(Sku, ctx.sku_a)
        sku.assignee_ids = [ctx.user_id]
        ctx.report = uuid4().hex
        db.add(
            ComplianceReport(
                id=ctx.report,
                task_id=ctx.tid,
                sku_id=ctx.sku_a,
                tenant_id=ctx.a,
                execution_id=task.execution_id,
                status="passed",
                passed=1,
                human_decision="approved",
            )
        )
        await db.commit()

    async def database():
        async with ctx.sessions() as db:
            yield db

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user_and_tenant] = lambda: ctx.actor
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost"
        ) as client:
            ctx.client = client
            yield ctx
        ctx.llm.chat_completion.assert_not_awaited()
        ctx.image.generate_images.assert_not_awaited()
        ctx.video.submit_video.assert_not_awaited()
    finally:
        app.dependency_overrides.pop(get_db)
        app.dependency_overrides.pop(get_current_user_and_tenant)


async def get(ctx, url, **params):
    response = await ctx.client.get(url, params=params)
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def test_approved_selection_protects_the_team_and_handles_stale_changes(versions):
    ctx = versions
    client = ctx.client
    result = await get(ctx, ctx.base, **ctx.params)
    assert result["total"] == 1 and result["selection_version"] == 0
    version = await get(ctx, ctx.live)
    assert version["can_select"] and version["copy"] == COPY and len(version["assets"]) == 4
    assert all(a["url"].startswith("/api/v1/assets/") and "archive_key" not in a for a in version["assets"])
    payload = {"fingerprint": version["fingerprint"], "selection_version": 0, "selected": True}
    url = ctx.live + "/selection"
    assert (await client.put(url, json=payload)).status_code == 200
    assert (await client.put(url, json=payload)).status_code == 409
    assert (await get(ctx, ctx.base, **ctx.params))["selected_task_id"] == ctx.tid
    assert (await get(ctx, "/api/v1/tasks/" + ctx.tid))["task"]["is_selected"]
    assert (await get(ctx, "/api/v1/tasks"))["items"][0]["is_selected"]
    assert (await get(ctx, "/api/v1/packages"))["items"][0]["is_selected"]
    assert (await get(ctx, "/api/v1/copies"))["items"][0]["is_selected"]
    assert (await get(ctx, "/api/v1/copies/" + ctx.copy))["is_selected"]
    assert (await get(ctx, "/api/v1/skus/" + ctx.sku_a))["selected_task_id"] == ctx.tid
    assert (await client.put("/api/v1/copies/" + ctx.copy, json={"title": "New"})).status_code == 409
    assert (await client.delete("/api/v1/assets/" + ctx.asset)).status_code == 409
    assert (await client.post("/api/v1/tasks/" + ctx.tid + "/run")).status_code == 409
    assert (
        await client.put(url, json={**payload, "selected": False, "selection_version": 1})
    ).status_code == 200
    assert (await get(ctx, ctx.base, **ctx.params))["selected_task_id"] is None
    async with ctx.sessions() as db:
        assert len(list(await db.scalars(select(OperationLog).where(OperationLog.tenant_id == ctx.a)))) == 2


async def test_update_product_only_clears_the_confirmed_selection_when_facts_change(versions):
    ctx = versions
    version = await get(ctx, ctx.live)
    product = "/api/v1/skus/" + ctx.sku_a
    selection = {"selected": True, "selection_version": 0, "fingerprint": version["fingerprint"]}
    assert (await ctx.client.put(ctx.live + "/selection", json=selection)).status_code == 200
    sku = await get(ctx, product)
    assert sku["selection_version"] == 1 and sku["selected_task_id"] == ctx.tid
    assert (await ctx.client.put(product, json={"name": sku["name"]})).status_code == 200
    change = {"name": "Updated SKU"}
    for data in [change, {**change, "clear_selection_version": 0}]:
        assert (await ctx.client.put(product, json=data)).status_code == 409
    assert (await get(ctx, product))["name"] == sku["name"]
    assert (await ctx.client.put(product, json={**change, "clear_selection_version": 1})).status_code == 200
    updated = await get(ctx, product)
    assert updated["name"] == change["name"]
    assert updated["selection_version"] == 2 and updated["selected_task_id"] is None
    old = await get(ctx, ctx.live)
    assert old["copy"] == COPY and old["blocked"] and not old["can_select"]


async def test_edit_keeps_original_and_restore_is_an_idempotent_unapproved_draft(versions):
    ctx = versions
    original = await get(ctx, ctx.live)
    assert (await ctx.client.put("/api/v1/copies/" + ctx.copy, json={"title": "Edited"})).status_code == 200
    assert (await get(ctx, ctx.live))["copy"]["title"] == "Edited"
    key = {"Idempotency-Key": "restore-copy"}
    assert (
        await ctx.client.post(
            ctx.live + "/restore", headers=key, json={"fingerprint": original["fingerprint"]}
        )
    ).status_code == 409
    result = await get(ctx, ctx.base, **ctx.params, page_size=1, page=2)
    assert result["total"] == 2 and len(result["items"]) == 1
    history = result["items"][0]
    assert history["reason"] == "edit"
    url = ctx.base + "/" + history["id"]
    before = await get(ctx, url)
    assert before["copy"] == COPY and not before["can_select"]
    assert before["review"]["decision"] == "approved"
    payload = {"fingerprint": before["fingerprint"]}
    assert (
        await ctx.client.put(url + "/selection", json={**payload, "selection_version": 0, "selected": True})
    ).status_code == 409
    one = await ctx.client.post(url + "/restore", json=payload, headers=key)
    two = await ctx.client.post(url + "/restore", json=payload, headers=key)
    assert one.status_code == 200 and one.json() == two.json()
    tid = one.json()["data"]["task_id"]
    assert tid != ctx.tid
    draft = await get(ctx, "/api/v1/tasks/" + tid)
    assert draft["task"]["status"] == "review_required" and draft["copy"] == COPY
    assert draft["task"]["config"]["restored_from"]["version_id"] == history["id"]
    assert not draft["compliance_report"] and draft["review_media_complete"]
    assert len(draft["revision_options"]["targets"]) == 9
    assert (await ctx.client.get(f"/api/v1/packages/{tid}/download")).status_code == 409
    assert (await get(ctx, ctx.live))["copy"]["title"] == "Edited"
    assert (await get(ctx, ctx.base, task_id=tid))["total"] == 3
    assert not (await get(ctx, ctx.base + "/t_" + tid))["can_select"]
    async with ctx.sessions() as db:
        execution = await db.get(TaskExecution, draft["task"]["execution_id"])
        assert execution.status == "completed" and execution.provider_snapshot_enc is None
        assert execution.next_node is None


async def test_restore_review_approve_and_replace_selection_without_regenerating(versions, monkeypatch):
    ctx = versions
    review_model = AsyncMock(return_value=(
        {"score": 98, "passed": 1, "dimensions": {}, "violations": [], "suggestions": []},
        {"cost": 0.001, "prompt_tokens": 100},
        True,
    ))
    monkeypatch.setattr(ComplianceService, "evaluate_copy", review_model)
    original = await get(ctx, ctx.live)
    payload = {"fingerprint": original["fingerprint"]}
    select = {**payload, "selected": True, "selection_version": 0}
    assert (await ctx.client.put(ctx.live + "/selection", json=select)).status_code == 200
    result = await ctx.client.post(ctx.live + "/restore", headers={"Idempotency-Key": "draft"}, json=payload)
    tid = result.json()["data"]["task_id"]
    url = ctx.base + "/t_" + tid
    review = "/api/v1/compliance/tasks/" + tid
    assert (await get(ctx, ctx.base, task_id=tid))["selected_task_id"] == ctx.tid
    review_model.assert_not_awaited()
    response = await ctx.client.post(
        review + "/copy-review", json={}, headers={"Idempotency-Key": "review-restored"}
    )
    assert response.status_code == 200, response.text
    review_model.assert_awaited_once()
    report_id = response.json()["data"]["id"]
    assert not (await get(ctx, url))["can_select"]
    decision = {"report_id": report_id, "decision": "approved"}
    assert (await ctx.client.post(review + "/human-review", json=decision)).status_code == 200
    approved = await get(ctx, url)
    assert approved["can_select"] and approved["copy"] == original["copy"]
    select.update(selection_version=1, fingerprint=approved["fingerprint"])
    assert (await ctx.client.put(url + "/selection", json=select)).status_code == 200
    assert (await get(ctx, ctx.base, task_id=tid))["selected_task_id"] == tid
    manifest = await ctx.client.post("/api/v1/packages/export", json={"task_id": tid})
    assert manifest.status_code == 200 and not manifest.json()["data"]["download_block_reason"]
    assert (await get(ctx, ctx.live))["fingerprint"] == original["fingerprint"]


async def test_selections_are_independent_and_restores_retain_channel(versions):
    ctx = versions
    for number, platform in enumerate(("amazon", "shopify", "tiktok")):
        if not number:
            task_id = ctx.tid
        else:
            source = await get(ctx, ctx.live)
            response = await ctx.client.post(
                ctx.live + "/restore", headers={"Idempotency-Key": "draft-" + platform},
                json={"fingerprint": source["fingerprint"]},
            )
            task_id = response.json()["data"]["task_id"]
            async with ctx.sessions() as db:
                task = await db.get(Task, task_id)
                task.config = {"platform": platform}
                execution = await db.get(TaskExecution, task.execution_id)
                execution.state_snapshot = {**execution.state_snapshot, "config": task.config}
                task.status = "completed"
                db.add(ComplianceReport(
                    tenant_id=ctx.a, task_id=task_id, sku_id=ctx.sku_a, execution_id=task.execution_id,
                    status="passed", passed=1, human_decision="approved",
                ))
                await db.commit()
        url = ctx.base + "/t_" + task_id
        detail = await get(ctx, url)
        assert detail["can_select"] and detail["platform"] == platform
        response = await ctx.client.put(url + "/selection", json={
            "fingerprint": detail["fingerprint"], "selection_version": number, "selected": True,
        })
        assert response.status_code == 200
        choices = (await get(ctx, ctx.base, task_id=task_id))["selected_tasks"]
        assert choices["amazon"] == ctx.tid and choices[platform] == task_id
        assert len(choices) == number + 1
        matching = await get(ctx, "/api/v1/tasks", platform=platform)
        assert matching["total"] == 1 and matching["items"][0]["is_selected"]
        audit = await get(ctx, "/api/v1/compliance/reports", task_id=task_id)
        assert audit["items"][0]["platform"] == platform
        assert (await get(ctx, "/api/v1/compliance/reports/" + detail["review"]["id"]))["platform"] == platform
        if number:
            response = await ctx.client.post(
                url + "/restore", headers={"Idempotency-Key": "copy-" + platform},
                json={"fingerprint": detail["fingerprint"]},
            )
            draft = await get(ctx, "/api/v1/tasks/" + response.json()["data"]["task_id"])
            assert draft["task"]["config"]["platform"] == platform
            assert draft["task"]["status"] == "review_required"
            assert (await ctx.client.delete("/api/v1/assets/" + detail["assets"][0]["id"])).status_code == 409
    assert sum(t["is_selected"] for t in (await get(ctx, "/api/v1/packages"))["items"]) == 3
    assert sum(c["is_selected"] for c in (await get(ctx, "/api/v1/copies"))["items"]) == 3
    assert (await ctx.client.put(url + "/selection", json={
        "fingerprint": detail["fingerprint"], "selection_version": 3, "selected": False,
    })).status_code == 200
    assert set((await get(ctx, ctx.base, **ctx.params))["selected_tasks"]) == {"amazon", "shopify"}


async def test_restored_copy_keeps_the_actual_source_pinned_after_multiple_edits(versions):
    ctx = versions
    original = await get(ctx, ctx.live)
    result = await ctx.client.post(
        ctx.live + "/restore", headers={"Idempotency-Key": "restore-live"},
        json={"fingerprint": original["fingerprint"]},
    )
    tid = result.json()["data"]["task_id"]
    assert (await get(ctx, ctx.base, task_id=tid))["source_version_id"] == "t_" + ctx.tid
    for title in ["First edit", "Second edit"]:
        assert (await ctx.client.put("/api/v1/copies/" + ctx.copy, json={"title": title})).status_code == 200
    result = await get(ctx, ctx.base, task_id=tid, page_size=1)
    pinned = result["source_version_id"]
    assert pinned.startswith("h_") and pinned in [v["id"] for v in result["pinned"]]
    assert (await get(ctx, ctx.base + "/" + pinned))["copy"] == COPY


async def test_rerun_keeps_history_bound_to_prior_execution(versions):
    ctx = versions
    async with ctx.sessions() as db:
        await TaskService(db).retrigger_task(ctx.a, ctx.tid, user_id=ctx.user_id)
    items = (await get(ctx, ctx.base, **ctx.params))["items"]
    assert len(items) == 1 and items[0]["reason"] == "rerun"
    saved = await get(ctx, ctx.base + "/" + items[0]["id"])
    assert saved["copy"] == COPY and len(saved["assets"]) == 4 and not saved["blocked"]
    assert (await ctx.client.get(ctx.live)).status_code == 404


async def test_authorization_and_sku_isolation(versions):
    ctx = versions
    version = await get(ctx, ctx.live)
    payload = {"fingerprint": version["fingerprint"]}
    headers = {"Idempotency-Key": "restore-scope"}
    ctx.actor["user_id"] = uuid4().hex
    assert (await get(ctx, ctx.live))["copy"] == COPY
    assert (await ctx.client.post(ctx.live + "/restore", headers=headers, json=payload)).status_code == 403
    assert (
        await ctx.client.put(
            ctx.live + "/selection", json={**payload, "selected": True, "selection_version": 0}
        )
    ).status_code == 403
    ctx.actor.update(tenant_id=ctx.b, role="admin")
    assert (await ctx.client.get(ctx.live)).status_code == 404
    assert (await ctx.client.get(ctx.base, params=ctx.params)).status_code == 404
    assert (await ctx.client.get(ctx.live.replace(ctx.sku_a, ctx.sku_b))).status_code == 404
    ctx.actor.update(tenant_id=ctx.a)
    other = uuid4().hex
    async with ctx.sessions() as db:
        db.add(Sku(id=other, tenant_id=ctx.a, name="Other", code=other, category="Mug"))
        await db.commit()
    assert (await ctx.client.get(ctx.live.replace(ctx.sku_a, other))).status_code == 404
    assert (
        await ctx.client.post(ctx.live.replace(ctx.sku_a, other) + "/restore", headers=headers, json=payload)
    ).status_code == 404


async def test_changed_facts_missing_archives_and_rejected_review_block_selection(versions):
    ctx = versions
    async with ctx.sessions() as db:
        (await db.get(ComplianceReport, ctx.report)).human_decision = "rejected"
        await db.commit()
    version = await get(ctx, ctx.live)
    assert not version["can_select"]
    assert (
        await ctx.client.put(
            ctx.live + "/selection",
            json={
                "fingerprint": version["fingerprint"],
                "selection_version": 0,
                "selected": True,
            },
        )
    ).status_code == 409
    async with ctx.sessions() as db:
        (await db.get(Asset, ctx.asset)).archive_key = None
        await db.commit()
    incomplete = await get(ctx, ctx.live)
    assert "归档" in incomplete["blocked"]
    assert not next(a for a in incomplete["assets"] if a["id"] == ctx.asset)["url"]
    async with ctx.sessions() as db:
        (await db.get(Sku, ctx.sku_a)).name = "Different"
        await db.commit()
    changed = await get(ctx, ctx.live)
    assert "商品资料" in changed["blocked"]
    assert (
        await ctx.client.post(
            ctx.live + "/restore",
            headers={"Idempotency-Key": "x"},
            json={"fingerprint": changed["fingerprint"]},
        )
    ).status_code == 409
