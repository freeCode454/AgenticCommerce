"""Independent scoped versions, provider call counts and recovery. No external calls."""

import json
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from test_task_queue import create, queue_db as queue_db, task_and_execution, worker

from app.agent import recorder
from app.agent.nodes import creative_planner, image_generator, quality_reviewer, video_generator
from app.api.task_config import RevisionRequest
from app.api.v1.packages import download_block_reason, load_delivery
from app.clients import postgres
from app.clients.provider_factory import KlingVideoClient, ProviderFactory
from app.core.deps import get_current_user_and_tenant, get_db
from app.models import Asset, Copy, ProviderJob, Sku, Task, TaskExecution
from app.models.base import utc_now
from app.services import media_archive, task_worker
from app.services.asset_service import AssetService
from app.services.delivery_review import decide_delivery
from app.services.task_queue import TaskConflictError
from app.services.task_revision import create_revision
from app.services.task_service import TaskService

COPY = {
    "title": "My cup",
    "bullets": [f"Feature {n}" for n in range(5)],
    "description": "My edited description.",
    "keywords": ["a", "b", "c", "d", "e"],
}
PASS = {"score": 96, "passed": 1, "violations": [], "suggestions": []}


async def detail(ctx, task_id):
    async with ctx.sessions() as db:
        return await TaskService(db).get_task_detail(ctx.a, task_id)


@pytest_asyncio.fixture
async def source(queue_db, monkeypatch):
    ctx = queue_db
    for module in (
        task_worker,
        postgres,
        recorder,
        creative_planner,
        image_generator,
        video_generator,
        quality_reviewer,
    ):
        monkeypatch.setattr(module, "AsyncSessionLocal", ctx.sessions)
    ctx.llm, ctx.image = AsyncMock(), AsyncMock()
    ctx.video = KlingVideoClient("offline-key", "wan3.0-video")
    ctx.video.submit_video = AsyncMock(return_value={"task_id": "test-revision-id"})
    ctx.video.query_video = AsyncMock(return_value={"task_status": "RUNNING"})
    ctx.llm.chat_completion.return_value = {"content": json.dumps(PASS)}
    monkeypatch.setattr(ProviderFactory, "get_llm_client", lambda *_: ctx.llm)
    monkeypatch.setattr(ProviderFactory, "get_image_client", lambda *_: ctx.image)
    monkeypatch.setattr(ProviderFactory, "get_video_client", lambda *_: ctx.video)
    ctx.tid = (await create(ctx))["task_id"]
    ctx.user_id = uuid4().hex
    async with ctx.sessions() as db:
        task = await db.get(Task, ctx.tid)
        sku = await db.get(Sku, ctx.sku_a)
        attempt = await db.get(TaskExecution, task.execution_id)
        task.status = attempt.status = "completed"
        task.retry_count = 1
        common = dict(tenant_id=ctx.a, sku_id=ctx.sku_a, task_id=task.id)
        attempt.state_snapshot = {
            **common,
            "retry_count": 1,
            "sku_data": {
                k: getattr(sku, k) for k in ("code", "name", "category", "description", "specs", "images")
            },
            "generation_prompts": {
                k: f"Plan for {k}" for k in ("main_image", "scene_image", "detail_image", "video_storyboard")
            },
        }
        db.add(Copy(**common, execution_id=attempt.id, language="en", **COPY))
        for key in ("scene", "detail", "main", "product_showcase"):
            video = key == "product_showcase"
            db.add(
                Asset(
                    **common,
                    execution_id=attempt.id,
                    type="video" if video else "image",
                    sub_type=key,
                    url=f"https://example.test/expired/{key}",
                    status="completed",
                    archive_key=key,
                    archive_size=3,
                    archive_content_type="video/mp4" if video else "image/png",
                    generation_round=1,
                )
            )
        await db.commit()
    ctx.original = await detail(ctx, ctx.tid)
    ctx.version = ctx.original["revision_options"]["source_version"]
    ctx.worker = worker(ctx, task_worker.execute_workflow)
    return ctx


async def revise(ctx, target, instruction="", key="order"):
    async with ctx.sessions() as db:
        result = await create_revision(
            db,
            ctx.a,
            ctx.user_id,
            ctx.tid,
            RevisionRequest(source_version=ctx.version, target=target, instruction=instruction),
            key,
        )
        return result["task_id"]


@pytest.mark.parametrize("target", ["copy", "title", "bullets", "description", "keywords"])
async def test_revision_limits_copy_schema_and_never_rebills_media(source, target):
    ctx = source
    new = {"title": "A mug", "description": "Glazed.", "keywords": list("mugsv"), "bullets": ["Mug"] * 5}
    changed = new if target == "copy" else {target: new[target]}
    ctx.llm.chat_completion.side_effect = [{"content": json.dumps(x)} for x in (changed, PASS)]
    tid = await revise(ctx, target, "Shorter")
    assert await revise(ctx, target, "Shorter") == tid != ctx.tid
    with pytest.raises(TaskConflictError):
        await revise(ctx, target, "Different")
    task, execution = await task_and_execution(ctx, tid)
    assert set(execution.provider_snapshot_enc) == {"llm"}
    assert task.created_by == ctx.user_id
    assert await ctx.worker.run_one(ctx.a, tid)
    result = await detail(ctx, tid)
    assert result["copy"] == {**COPY, **changed}
    assert result["review_media_complete"] and result["task"]["status"] == "completed"
    assert result["compliance_report"]["human_review"]["decision"] == "pending"
    assert len(result["revision_options"]["targets"]) == 9
    async with ctx.sessions() as db:
        assert (await AssetService(db).list_assets(ctx.a))[1] == 4
        assert (await AssetService(db).list_assets(ctx.a, task_id=tid))[1] == 4
        task, media, manifest = await load_delivery(db, ctx.a, tid)
        assert manifest["copywriting"] == result["copy"]
        assert download_block_reason(task, media, manifest["quality_audit"]["human_review"]["decision"])
        decision = await decide_delivery(
            db, ctx.a, tid, ctx.user_id, result["compliance_report"]["id"], "approved", ""
        )
        assert download_block_reason(task, media, decision["human_review"]["decision"]) is None
    assert ctx.llm.chat_completion.await_count == 2
    request = json.loads(ctx.llm.chat_completion.await_args_list[0].args[0][-1]["content"])
    assert set(request["output_schema"]["properties"]) == set(changed)
    assert request["context"]["revision_instruction"] == "Shorter"
    ctx.image.generate_images.assert_not_awaited()
    ctx.video.submit_video.assert_not_awaited()
    assert await detail(ctx, ctx.tid) == ctx.original


@pytest.mark.parametrize("target", ["main", "scene", "detail"])
async def test_one_image_even_on_rejected_review(source, target):
    ctx = source
    ctx.image.generate_images.return_value = {"urls": ["https://example.test/new"], "is_mock": 0}
    ctx.llm.chat_completion.return_value = {"content": json.dumps({**PASS, "passed": 0, "score": 70})}
    tid = await revise(ctx, target, "Warm light")
    assert await ctx.worker.run_one(ctx.a, tid)
    result = await detail(ctx, tid)
    assert result["task"]["status"] == "failed" and result["task"]["retry_count"] == 0
    assert result["copy"] == COPY and result["review_media_complete"]
    assert [a["sub_type"] for a in result["assets"] if "reused_asset_id" not in a["meta"]] == [target]
    ctx.image.generate_images.assert_awaited_once()
    assert (
        ctx.image.generate_images.await_args.kwargs["prompt"]
        == f"Plan for {target}_image\nRevision (preserve product identity): Warm light"
    )
    ctx.llm.chat_completion.assert_awaited_once()
    ctx.video.submit_video.assert_not_awaited()
    async with ctx.sessions() as db:
        nodes = await TaskService(db).get_node_runs(ctx.a, tid)
        assert {row["node_name"] for row in nodes} == {"image_generator", "quality_reviewer"}
        assert list(nodes[0]["input_data"]["prompts"]) == [target + "_image"]


async def test_video_uses_archived_main_once_and_resumes_query_only(source, monkeypatch):
    ctx = source

    def archived(key, size):
        assert (key, size) == ("main", 3)
        yield b"abc"

    monkeypatch.setattr(media_archive, "iter_object", archived)
    tid = await revise(ctx, "video", "Orbit")
    assert not await ctx.worker.run_one(ctx.a, tid)
    ctx.video.submit_video.assert_awaited_once()
    assert ctx.video.submit_video.await_args.kwargs["image_url"] == "data:image/png;base64,YWJj"
    async with ctx.sessions() as db:
        execution = await db.get(TaskExecution, (await db.get(Task, tid)).execution_id)
        assert "base64" not in json.dumps(execution.state_snapshot)
        assert execution.next_poll_at
        execution.next_poll_at = None
        await db.commit()
    query = AsyncMock(return_value={"task_status": "SUCCEEDED", "video_url": "https://example.test/new.mp4"})
    monkeypatch.setattr(KlingVideoClient, "query_video", query)
    monkeypatch.setattr(KlingVideoClient, "submit_video", AsyncMock(side_effect=AssertionError()))
    monkeypatch.setattr(media_archive, "iter_object", lambda *_: pytest.fail("unexpected reread"))
    assert await ctx.worker.run_one(ctx.a, tid)
    query.assert_awaited_once_with("test-revision-id")
    result = await detail(ctx, tid)
    assert result["task"]["status"] == "completed" and result["review_media_complete"]
    ctx.image.generate_images.assert_not_awaited()
    ctx.llm.chat_completion.assert_awaited_once()


async def test_invalid_response_never_changes_source_or_reruns_chain(source):
    ctx = source
    ctx.llm.chat_completion.return_value = {"content": json.dumps(COPY)}
    tid = await revise(ctx, "title")
    assert not await ctx.worker.run_one(ctx.a, tid)
    result = await detail(ctx, tid)
    assert result["task"]["status"] == "failed" and result["copy"] is None
    assert not result["compliance_report"] and await detail(ctx, ctx.tid) == ctx.original
    async with ctx.sessions() as db:
        with pytest.raises(TaskConflictError):
            await TaskService(db).retrigger_task(ctx.a, tid)
    ctx.llm.chat_completion.assert_awaited_once()


async def test_revision_requires_ownership_current_version_and_confirmed_scope(source):
    from main import app

    ctx = source

    async def database():
        async with ctx.sessions() as db:
            yield db

    identity = {"tenant_id": ctx.a, "role": "operator", "user_id": ctx.user_id}
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user_and_tenant] = lambda: identity
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost"
        ) as client:

            async def request(**extra):
                return await client.post(
                    f"/api/v1/tasks/{ctx.tid}/revisions",
                    headers={"Idempotency-Key": "api-revise"},
                    json={"source_version": ctx.version, "target": "main", **extra},
                )

            assert (await request()).status_code == 403
            identity.update(tenant_id=ctx.b, role="admin")
            assert (await request()).status_code == 404
            identity.update(tenant_id=ctx.a)
            assert (await request(source_task_id="other")).status_code in (400, 422)
            assert (await request(target="full")).status_code in (400, 422)
            async with ctx.sessions() as db:
                copy = await db.scalar(select(Copy).where(Copy.task_id == ctx.tid))
                copy.title = "Edited simultaneously"
                await db.commit()
            assert (await request()).status_code == 409
            version = (await detail(ctx, ctx.tid))["revision_options"]["source_version"]
            response = await request(source_version=version)
            assert response.status_code == 200
            assert (await request(source_version=version)).json() == response.json()
    finally:
        app.dependency_overrides.pop(get_current_user_and_tenant)
        app.dependency_overrides.pop(get_db)


@pytest.mark.parametrize("platform", ["shopify", "tiktok"])
async def test_revision_inherits_platform(source, platform):
    ctx = source
    async with ctx.sessions() as db:
        task = await db.get(Task, ctx.tid)
        task.config = {**task.config, "platform": platform}
        await db.commit()
    ctx.version = (await detail(ctx, ctx.tid))["revision_options"]["source_version"]
    child = await revise(ctx, "title")
    assert (await detail(ctx, child))["task"]["config"]["platform"] == platform


async def test_one_missing_slot_can_be_repaired_and_changed_sku_blocks_reuse(source):
    ctx = source
    async with ctx.sessions() as db:
        video = await db.scalar(select(Asset).where(Asset.task_id == ctx.tid, Asset.type == "video"))
        video.is_deleted = 1
        (await db.get(Task, ctx.tid)).status = "failed"
        await db.commit()
    options = (await detail(ctx, ctx.tid))["revision_options"]
    assert options["targets"] == ["video"]
    ctx.version = options["source_version"]
    with pytest.raises(TaskConflictError):
        await revise(ctx, "copy")
    async with ctx.sessions() as db:
        (await db.get(Sku, ctx.sku_a)).name = "New model"
        await db.commit()
    with pytest.raises(TaskConflictError, match="商品资料已变化"):
        await revise(ctx, "video")
    assert (await detail(ctx, ctx.tid))["revision_options"]["targets"] == []


async def test_unconfirmed_provider_job_requires_explicit_video_resubmission(source):
    ctx = source
    async with ctx.sessions() as db:
        task = await db.get(Task, ctx.tid)
        task.status = "canceled"
        db.add(
            ProviderJob(
                tenant_id=ctx.a,
                task_id=ctx.tid,
                execution_id=task.execution_id,
                round=1,
                model="offline",
                status="submission_unknown",
                api_base="https://example.test",
                api_key_enc="offline",
                request_hash="a" * 64,
                expires_at=utc_now() + timedelta(hours=1),
            )
        )
        await db.commit()
    options = (await detail(ctx, ctx.tid))["revision_options"]
    assert options["confirm_video_resubmission"]
    ctx.version = options["source_version"]
    with pytest.raises(TaskConflictError, match="厂商记录"):
        await revise(ctx, "video")
    async with ctx.sessions() as db:
        req = RevisionRequest(target="video", source_version=ctx.version, confirm_video_resubmission=True)
        assert (await create_revision(db, ctx.a, ctx.user_id, ctx.tid, req, "explicit"))[
            "status"
        ] == "pending"
    ctx.video.submit_video.assert_not_awaited()
