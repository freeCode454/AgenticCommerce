"""Create an independent, narrowly scoped task from a version the operator actually saw."""

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.task_config import RevisionRequest, TaskConfig
from app.core.channels import channel
from app.core.generation import CopyDraft, VisualPlan
from app.core.provider_context import ProviderKind
from app.models import Asset, ComplianceReport, Copy, ProviderJob, Sku, Task, TaskExecution
from app.models.base import generate_uuid32
from app.services.delivery_content import current_media, latest_copy, latest_report, report_status
from app.services.media_archive import archive_metadata_valid
from app.services.provider_runtime import check_generation_models
from app.services.task_queue import TaskConflictError, deduplicate, enqueue, request_hash

IMAGES = ("main", "scene", "detail")
MEDIA = (*IMAGES, "video")
COPY_TARGETS = ("copy", *CopyDraft.model_fields)


def revision_node(target: str) -> str:
    if target in COPY_TARGETS:
        return "creative_planner"
    if target in IMAGES:
        return "image_generator"
    if target == "video":
        return "video_generator"
    raise TaskConflictError("不支持这个重做范围。")


def revision_kinds(target: str) -> tuple[ProviderKind, ...]:
    node = revision_node(target)
    if node == "image_generator":
        return ("llm", "image")
    if node == "video_generator":
        return ("llm", "video")
    return ("llm",)


def copy_fields(copy: Copy) -> dict:
    return {key: getattr(copy, key) for key in CopyDraft.model_fields}


def matches_product(state: dict, sku: Sku) -> bool:
    facts = state.get("sku_data")
    return bool(isinstance(facts, dict) and facts.get("name") and all(
        facts.get(k) == getattr(sku, k) for k in ("code", "name", "category", "specs", "description", "images")
    ))


def slot(asset: Asset) -> str | None:
    if asset.type == "image" and asset.sub_type in IMAGES:
        return asset.sub_type
    if asset.type == "video" and asset.sub_type == "product_showcase":
        return "video"
    return None


def revision_options(
    task: Task,
    execution: TaskExecution | None,
    sku: Sku | None,
    copy: Copy | None,
    assets: list[Asset],
    report: ComplianceReport | None,
    jobs: list[ProviderJob],
) -> dict | None:
    """The read path and submission share the same rules; only reusable files must be archived."""
    if (
        not execution
        or not sku
        or not copy
        or task.status not in {"completed", "failed", "review_required", "canceled"}
        or execution.status in {"pending", "running"}
        or copy.sku_id != task.sku_id
        or copy.language != "en"
        or (report and report_status(report) == "reviewing")
    ):
        return None
    state = execution.state_snapshot or {}
    if not isinstance(state, dict) or (state.get("task_id"), state.get("tenant_id"), state.get("sku_id")) != (
        task.id,
        task.tenant_id,
        task.sku_id,
    ):
        return None
    if state.get("retry_count", 0) != task.retry_count:
        return None
    if not matches_product(state, sku):
        return {"targets": [], "reason": "商品资料已变化，请按最新资料创建完整任务。"}
    try:
        TaskConfig.model_validate({k: v for k, v in (task.config or {}).items() if k not in {"revision", "restored_from"}})
        VisualPlan.model_validate(state.get("generation_prompts"))
    except ValidationError:
        return None
    sources = {slot(a): a for a in assets}
    if None in sources or len(sources) != len(assets) or any(a.sku_id != task.sku_id for a in assets):
        return None
    available = {
        key
        for key, a in sources.items()
        if a.archive_key
        and archive_metadata_valid(a.archive_size or 0, a.archive_content_type or "", a.type)
        and a.url
        and not a.is_mock
        and a.status == "completed"
        and a.generation_round == task.retry_count
    }
    missing = set(MEDIA) - available
    if len(missing) > 1:
        if len(assets) < 3:
            return None
        return {"targets": [], "reason": "其余素材需先完成归档。请稍后刷新，或在素材库检查归档状态。"}
    try:
        CopyDraft.model_validate(copy_fields(copy))
    except ValidationError:
        targets = [] if missing else ["copy"]
    else:
        targets = sorted(missing) if missing else [*COPY_TARGETS, *MEDIA]
    if not targets:
        return {"targets": [], "reason": "请先补全文案并检查素材归档状态。"}
    unconfirmed = [
        j for j in jobs if j.round == task.retry_count and j.status not in {"failed", "canceled", "succeeded"}
    ]
    return {
        "targets": targets,
        "confirm_video_resubmission": bool(unconfirmed),
        "source_version": request_hash(
            {
                "source": task.id,
                "platform": channel(task.config),
                "execution": execution.id,
                "round": task.retry_count,
                "copy": copy_fields(copy),
                "assets": sorted(a.id for a in assets),
                "report": (report.id, report.status, report.human_decision) if report else None,
                "unconfirmed": sorted((j.id, j.status) for j in unconfirmed),
            }
        ),
    }


async def create_revision(
    db: AsyncSession, tenant_id: str, user_id: str, task_id: str, req: RevisionRequest, request_key: str
) -> dict:
    previous, fingerprint = await deduplicate(
        db,
        Task,
        tenant_id,
        request_key,
        {
            "source_task_id": task_id,
            "user_id": user_id,
            **req.model_dump(),
        },
    )
    if previous:
        return {"task_id": previous.id, "status": previous.status}
    source = await db.scalar(
        select(Task)
        .where(
            Task.tenant_id == tenant_id,
            Task.id == task_id,
            Task.is_deleted == 0,
        )
        .with_for_update()
    )
    if not source:
        raise LookupError("原任务不存在。")
    execution = await db.scalar(
        select(TaskExecution).where(
            TaskExecution.id == source.execution_id,
            TaskExecution.task_id == task_id,
            TaskExecution.tenant_id == tenant_id,
            TaskExecution.is_deleted == 0,
        )
    )
    sku = await db.scalar(
        select(Sku).where(Sku.id == source.sku_id, Sku.tenant_id == tenant_id, Sku.is_deleted == 0)
    )
    copy, report = await latest_copy(db, source), await latest_report(db, source)
    assets = await current_media(db, source, lock=True)
    jobs = list(
        await db.scalars(
            select(ProviderJob)
            .where(
                ProviderJob.tenant_id == tenant_id,
                ProviderJob.task_id == task_id,
                ProviderJob.execution_id == source.execution_id,
                ProviderJob.is_deleted == 0,
            )
            .with_for_update(read=True)
        )
    )
    options = revision_options(source, execution, sku, copy, assets, report, jobs) or {}
    target = req.target
    if options.get("source_version") != req.source_version or target not in options.get("targets", []):
        raise TaskConflictError(options.get("reason") or "原任务或可用内容已变化，请刷新后再选择。")
    if target == "video" and options.get("confirm_video_resubmission") and not req.confirm_video_resubmission:
        raise TaskConflictError("上次视频可能仍在执行或已计费，请核对厂商记录并确认再次提交。")
    state = execution.state_snapshot
    prompts = dict(state["generation_prompts"])
    if target in MEDIA and req.instruction:
        field = "video_storyboard" if target == "video" else target + "_image"
        prompts[field] += "\nRevision (preserve product identity): " + req.instruction
        if len(prompts[field]) > 6000:
            raise TaskConflictError("原提示词与调整要求合计过长，请缩短调整要求。")
    kinds = revision_kinds(target)
    providers = await check_generation_models(db, tenant_id, user_id, kinds=kinds)
    config = TaskConfig(max_retries=0, platform=channel(source.config)).model_dump()
    config["revision"] = {"source_task_id": task_id, "source_execution_id": execution.id, "target": target}
    task = Task(
        id=generate_uuid32(),
        tenant_id=tenant_id,
        sku_id=source.sku_id,
        created_by=user_id,
        request_key=request_key,
        request_hash=fingerprint,
        config=config,
    )
    db.add(task)
    attempt = enqueue(db, task, user_id, providers=providers, kinds=kinds)
    identity = dict(tenant_id=tenant_id, task_id=task.id, sku_id=task.sku_id)
    ownership = dict(**identity, execution_id=attempt.id, created_by=user_id)
    fields = copy_fields(copy)
    if target not in COPY_TARGETS:
        db.add(Copy(**ownership, **fields, language="en", status="completed"))
    reused = reuse_media(db, ownership, assets, target)
    attempt.next_node = revision_node(target)
    attempt.state_snapshot = {
        **identity,
        "config": config,
        "sku_data": state["sku_data"],
        "retry_count": 0,
        "max_retries": 0,
        "completed_steps": [],
        "requirement_report": state.get("requirement_report") or {},
        "generation_prompts": prompts,
        "creative_plan": fields,
        "revision_instruction": req.instruction,
        "generated_images": [reused[key] for key in IMAGES if key in reused],
        "generated_video": reused.get("video"),
    }
    result = {"task_id": task.id, "status": "pending"}
    await db.commit()
    return result


def reuse_media(db: AsyncSession, ownership: dict, assets: list[Asset], target: str | None = None) -> dict:
    reused = {}
    for a in assets:
        key = slot(a)
        if key == target:
            continue
        # Archive objects are immutable. The version has its own metadata, never a second provider job.
        db.add(
            Asset(
                **ownership,
                type=a.type,
                sub_type=a.sub_type,
                generation_round=0,
                status="completed",
                url=a.url,
                meta={**(a.meta or {}), "reused_asset_id": (a.meta or {}).get("reused_asset_id", a.id)},
                archive_key=a.archive_key,
                archive_content_type=a.archive_content_type,
                archive_size=a.archive_size,
            )
        )
        reused[key] = {"url": a.url, "type": a.type, "sub_type": a.sub_type, "is_mock": 0}
    return reused
