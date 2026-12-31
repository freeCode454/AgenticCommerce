"""Product-scoped versions. Current outputs stay live until an edit or rerun supersedes them."""

from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.task_config import TaskConfig
from app.core.channels import CHANNELS, channel
from app.core.generation import CopyDraft
from app.models import Asset, ContentHistory, Copy, OperationLog, Sku, Task, TaskExecution
from app.models.base import generate_uuid32, utc_now
from app.services.delivery_content import (
    DELIVERY_MEDIA,
    current_media,
    latest_copy,
    latest_report,
    report_status,
)
from app.services.media_archive import archive_metadata_valid
from app.services.task_queue import TaskConflictError, deduplicate, request_hash
from app.services.task_revision import copy_fields, matches_product, reuse_media


def review_summary(report) -> dict | None:
    if report is None:
        return None
    return {
        "id": report.id,
        "status": report_status(report),
        "score": report.score,
        "passed": report.passed,
        "decision": report.human_decision or "pending",
    }


async def guard_selected(db: AsyncSession, tenant_id: str, task_id: str) -> None:
    selected = await db.scalar(
        select(Sku).join(Task, Task.sku_id == Sku.id).where(
            Sku.tenant_id == tenant_id, Sku.is_deleted == 0,
            Task.tenant_id == tenant_id, Task.id == task_id,
        )
    )
    if selected and task_id in selected.selected_tasks.values():
        raise TaskConflictError("团队正在使用这个版本。请先在版本对比中恢复为副本，或取消采用后再修改。")


async def preserve_version(db: AsyncSession, task: Task, reason: str, user_id: str | None) -> None:
    """Caller owns the product and task locks. Snapshot before changing the active row."""
    await guard_selected(db, task.tenant_id, task.id)
    if not task.execution_id:
        return
    copy = await latest_copy(db, task)
    if not copy or copy.sku_id != task.sku_id or copy.language != "en":
        return
    assets = await current_media(db, task, lock=True)
    report = await latest_report(db, task)
    db.add(
        ContentHistory(
            tenant_id=task.tenant_id,
            sku_id=task.sku_id,
            task_id=task.id,
            execution_id=task.execution_id,
            generation_round=task.retry_count,
            reason=reason,
            created_by=user_id,
            content=copy_fields(copy),
            asset_ids=[a.id for a in assets if a.sku_id == task.sku_id],
            review=review_summary(report),
        )
    )


def version_index(sku: Sku):
    """Page over lightweight IDs only. Never load provider credentials into history."""
    latest = (
        select(Copy.update_time)
        .where(
            Copy.tenant_id == sku.tenant_id,
            Copy.task_id == Task.id,
            Copy.execution_id == Task.execution_id,
            Copy.sku_id == sku.id,
            Copy.is_deleted == 0,
            Copy.language == "en",
        )
        .order_by(Copy.create_time.desc(), Copy.id.desc())
        .limit(1)
        .correlate(Task)
    )
    live = select(
        (literal("t_") + Task.id).label("id"),
        Task.id.label("task_id"),
        Task.execution_id,
        Task.config,
        Task.status,
        latest.scalar_subquery().label("at"),
        literal(None).cast(Task.status.type).label("reason"),
    ).where(
        Task.sku_id == sku.id,
        Task.tenant_id == sku.tenant_id,
        Task.is_deleted == 0,
        Task.status.in_(("completed", "review_required", "failed", "canceled")),
        Task.execution_id.is_not(None),
        latest.exists(),
    )
    history = (
        select(
            literal("h_") + ContentHistory.id,
            ContentHistory.task_id,
            ContentHistory.execution_id,
            Task.config,
            literal("history"),
            ContentHistory.create_time,
            ContentHistory.reason,
        )
        .join(Task, Task.id == ContentHistory.task_id)
        .where(
            ContentHistory.tenant_id == sku.tenant_id,
            ContentHistory.sku_id == sku.id,
            ContentHistory.is_deleted == 0,
            Task.tenant_id == sku.tenant_id,
            Task.sku_id == sku.id,
            Task.is_deleted == 0,
        )
    )
    return union_all(live, history).subquery()


def describe(row) -> dict:
    config = row.config or {}
    return {
        "id": row.id,
        "platform": channel(config),
        "task_id": row.task_id,
        "status": row.status,
        "reason": row.reason,
        "at": row.at.isoformat(),
        "target": (config.get("revision") or {}).get("target"),
        "restored": bool(config.get("restored_from")),
    }


async def list_versions(db: AsyncSession, sku: Sku, task_id: str, page: int, size: int) -> dict:
    index = version_index(sku)
    query = select(index).order_by(index.c.at.desc(), index.c.id.desc())
    total = await db.scalar(select(func.count()).select_from(index))
    rows = (await db.execute(query.offset((page - 1) * size).limit(size))).all()
    anchor = await db.scalar(
        select(Task).where(
            Task.tenant_id == sku.tenant_id,
            Task.sku_id == sku.id,
            Task.id == task_id,
            Task.is_deleted == 0,
        )
    )
    if not anchor:
        raise LookupError
    source = (anchor.config or {}).get("revision") or {}
    restored = (anchor.config or {}).get("restored_from") or {}
    keys = ["t_" + task_id]
    keys.extend("t_" + tid for tid in sku.selected_tasks.values())
    source_id = restored.get("version_id")
    if source.get("source_task_id"):
        source_id = "t_" + source["source_task_id"]
    if source_id and source_id.startswith("t_"):
        # The first snapshot after the child was made holds the source it actually used.
        original = select(index.c.id).where(
            index.c.task_id == source_id[2:], index.c.reason.is_not(None),
            index.c.at >= anchor.create_time,
        )
        if source.get("source_execution_id"):
            original = original.where(index.c.execution_id == source["source_execution_id"])
        source_id = await db.scalar(original.order_by(index.c.at, index.c.id).limit(1)) or source_id
    if source_id:
        keys.append(source_id)
    pins = (await db.execute(query.where(index.c.id.in_(keys)))).all()
    return {
        "items": [describe(row) for row in rows],
        "page": page,
        "page_size": size,
        "total": total,
        "pinned": [describe(row) for row in pins],
        "source_version_id": source_id if any(row.id == source_id for row in pins) else None,
        "selected_task_id": sku.selected_tasks.get(channel(anchor.config)),
        "selected_tasks": sku.selected_tasks,
        "selection_version": sku.selection_version,
    }


@dataclass
class Version:
    data: dict
    assets: list[Asset]
    state: dict


def restore_block(
    state: dict, sku: Sku, content: dict, assets: list[Asset], generation_round: int
) -> str | None:
    if not state:
        return "缺少可核对的商品快照，仅供查看。"
    if not matches_product(state, sku):
        return "商品资料已变化，请使用最新资料重新生成。"
    try:
        CopyDraft.model_validate(content)
    except ValidationError:
        return "文案不完整，仅供查看。"
    if (
        len(assets) != len(DELIVERY_MEDIA)
        or {(a.type, a.sub_type) for a in assets} != DELIVERY_MEDIA
        or any(
            a.generation_round != generation_round
            or a.is_mock
            or not a.url
            or a.status != "completed"
            or not a.archive_key
            or not archive_metadata_valid(a.archive_size or 0, a.archive_content_type or "", a.type)
            for a in assets
        )
    ):
        return "需要同轮的三张图片和一段视频全部归档。"
    return None


async def load_version(db: AsyncSession, sku: Sku, version_id: str, *, lock: bool = False) -> Version:
    index = version_index(sku)
    row = (await db.execute(select(index).where(index.c.id == version_id))).one_or_none()
    if not row:
        raise LookupError
    task_query = select(Task).where(
        Task.tenant_id == sku.tenant_id,
        Task.id == row.task_id,
        Task.sku_id == sku.id,
        Task.is_deleted == 0,
    )
    task = await db.scalar(task_query.with_for_update() if lock else task_query)
    if not task:
        raise LookupError
    if row.reason:
        history = await db.scalar(
            select(ContentHistory).where(
                ContentHistory.id == version_id[2:],
                ContentHistory.tenant_id == sku.tenant_id,
                ContentHistory.sku_id == sku.id,
                ContentHistory.task_id == task.id,
                ContentHistory.is_deleted == 0,
            )
        )
        if not history:
            raise LookupError
        content, review, generation_round = history.content, history.review, history.generation_round
        asset_query = select(Asset).where(
            Asset.id.in_(history.asset_ids),
            Asset.tenant_id == sku.tenant_id,
            Asset.sku_id == sku.id,
            Asset.task_id == task.id,
            Asset.execution_id == row.execution_id,
            Asset.is_deleted == 0,
        )
        assets = list(await db.scalars(asset_query.with_for_update(read=True) if lock else asset_query))
    else:
        copy = await latest_copy(db, task)
        if (
            not copy
            or copy.language != "en"
            or copy.sku_id != sku.id
            or task.execution_id != row.execution_id
            or task.status != row.status
        ):
            raise TaskConflictError("版本已更新，请重新加载。")
        content, generation_round = copy_fields(copy), task.retry_count
        report = await latest_report(db, task)
        review = review_summary(report) if report and report.sku_id == sku.id else None
        assets = [a for a in await current_media(db, task, lock=lock) if a.sku_id == sku.id]
    state = await db.scalar(
        select(TaskExecution.state_snapshot).where(
            TaskExecution.id == row.execution_id,
            TaskExecution.task_id == task.id,
            TaskExecution.tenant_id == sku.tenant_id,
            TaskExecution.is_deleted == 0,
        )
    )
    if (
        not isinstance(state, dict)
        or state.get("sku_id") != sku.id
        or state.get("task_id") != task.id
        or state.get("tenant_id") != sku.tenant_id
        or state.get("retry_count", 0) != generation_round
    ):
        state = {}
    blocked = restore_block(state, sku, content, assets, generation_round)
    platform = channel(task.config)
    if platform not in CHANNELS or (task.config or {}).get("language", "en") != "en":
        blocked = "该平台或语言暂不支持恢复和采用。"
    elif state.get("config") and channel(state["config"]) != platform:
        blocked = "平台与原任务快照不匹配，仅供查看。"
    if review and review["status"] == "reviewing" and not row.reason:
        blocked = "审核正在进行，请稍后重试。"
    approved = bool(
        not row.reason
        and task.status == "completed"
        and review
        and review["status"] == "passed"
        and review["passed"] == 1
        and review["decision"] == "approved"
    )
    media = [
        {
            "id": a.id,
            "type": a.type,
            "sub_type": a.sub_type,
            "archive_status": a.archive_status,
            "url": a.display_url if a.archive_key and not a.is_mock else "",
            "file_id": request_hash({"key": a.archive_key, "tenant": sku.tenant_id})
            if a.archive_key
            else None,
        }
        for a in assets
    ]
    data = {
        **describe(row),
        "copy": content,
        "assets": media,
        "review": review,
        "blocked": blocked,
        "can_select": approved and not blocked,
        "fingerprint": request_hash(
            {
                "version": row.id,
                "platform": platform,
                "execution": row.execution_id,
                "copy": content,
                "media": sorted(media, key=lambda a: a["id"]),
                "review": review,
            }
        ),
    }
    return Version(data, assets, state)


def check_version(version: Version, fingerprint: str) -> None:
    if version.data["fingerprint"] != fingerprint:
        raise TaskConflictError("内容或审核状态已变化，请重新加载后核对。")
    if version.data["blocked"]:
        raise TaskConflictError(version.data["blocked"])


async def select_version(
    db: AsyncSession,
    sku: Sku,
    actor: dict,
    version_id: str,
    fingerprint: str,
    selection_version: int,
    selected: bool,
) -> dict:
    if selection_version != sku.selection_version:
        raise TaskConflictError("其他成员已更改团队采用的版本，请重新加载。")
    version = await load_version(db, sku, version_id, lock=True)
    task_id = version.data["task_id"]
    platform = version.data["platform"]
    previous = sku.selected_tasks.get(platform)
    if selected:
        check_version(version, fingerprint)
        if not version.data["can_select"]:
            raise TaskConflictError("只有人工已批准且素材已归档的任务可以设为团队当前版本。")
    elif (
        previous != task_id
        or version.data["reason"]
        or version.data["fingerprint"] != fingerprint
    ):
        raise TaskConflictError("当前版本已变化，请重新加载。")
    current = task_id if selected else None
    sku.set_selected(platform, current)
    db.add(
        OperationLog(
            tenant_id=sku.tenant_id,
            user_id=actor["user_id"],
            user_name=actor.get("name"),
            action="select_content" if selected else "unselect_content",
            target_type="sku",
            target_id=sku.id,
            created_by=actor["user_id"],
            detail={"platform": platform, "previous_task_id": previous, "task_id": current},
        )
    )
    result = {"selected_task_id": current, "selected_tasks": sku.selected_tasks, "selection_version": sku.selection_version}
    await db.commit()
    return result


async def restore_version(
    db: AsyncSession, sku: Sku, actor: dict, version_id: str, fingerprint: str, request_key: str
) -> dict:
    user_id = actor["user_id"]
    previous, digest = await deduplicate(
        db,
        Task,
        sku.tenant_id,
        request_key,
        {
            "restore": version_id,
            "sku_id": sku.id,
            "user_id": user_id,
            "fingerprint": fingerprint,
        },
    )
    if previous:
        return {"task_id": previous.id}
    version = await load_version(db, sku, version_id, lock=True)
    check_version(version, fingerprint)
    task_id, execution_id = generate_uuid32(), generate_uuid32()
    origin = {"version_id": version_id, "task_id": version.data["task_id"]}
    config = {**TaskConfig(max_retries=0, platform=version.data["platform"]).model_dump(), "restored_from": origin}
    identity = dict(tenant_id=sku.tenant_id, sku_id=sku.id, task_id=task_id)
    ownership = dict(**identity, created_by=user_id, execution_id=execution_id)
    # This is an editable draft. No job, provider snapshot, inherited approval or paid call.
    db.add(
        Task(
            id=task_id,
            sku_id=sku.id,
            tenant_id=sku.tenant_id,
            created_by=user_id,
            request_key=request_key,
            request_hash=digest,
            execution_id=execution_id,
            config=config,
            status="review_required",
            retry_count=0,
        )
    )
    state = {
        **identity,
        "config": config,
        "retry_count": 0,
        "creative_plan": version.data["copy"],
        **{
            k: version.state[k]
            for k in ("sku_data", "generation_prompts", "requirement_report")
            if k in version.state
        },
    }
    db.add(
        TaskExecution(
            id=execution_id,
            tenant_id=sku.tenant_id,
            task_id=task_id,
            status="completed",
            created_by=user_id,
            finished_at=utc_now(),
            state_snapshot=state,
        )
    )
    db.add(Copy(**ownership, **version.data["copy"], language="en", status="completed"))
    reuse_media(db, ownership, version.assets)
    db.add(
        OperationLog(
            tenant_id=sku.tenant_id,
            user_id=user_id,
            user_name=actor.get("name"),
            action="restore_content",
            target_type="task",
            target_id=task_id,
            created_by=user_id,
            detail=origin,
        )
    )
    await db.commit()
    return {"task_id": task_id}
