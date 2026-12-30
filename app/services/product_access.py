"""Company-wide reading, with workflow changes reserved for the product team."""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql import Select

from app.models import Asset, ComplianceReport, Copy, Sku, Task, TaskExecution, Tenant
from app.models.base import utc_now
from app.services.delivery_content import REVIEW_LEASE
from app.services.task_service import ACTIVE_TASK_STATES


def pending_work(
    tenant_id: str | InstrumentedAttribute[str], sku_id: str | None = None,
) -> tuple[Select, Select]:
    executing = select(TaskExecution.id).where(
        TaskExecution.tenant_id == Task.tenant_id, TaskExecution.task_id == Task.id,
        TaskExecution.is_deleted == 0, TaskExecution.status.in_(("pending", "running")),
    ).exists()
    tasks = select(Task.id).where(
        Task.tenant_id == tenant_id, Task.is_deleted == 0, Task.status.in_(ACTIVE_TASK_STATES) | executing,
    )
    reviews = select(ComplianceReport.id).where(
        ComplianceReport.tenant_id == tenant_id, ComplianceReport.is_deleted == 0,
        ComplianceReport.status == "reviewing", ComplianceReport.create_time > utc_now() - REVIEW_LEASE,
    )
    if sku_id is not None:
        tasks = tasks.where(Task.sku_id == sku_id)
        reviews = reviews.where(ComplianceReport.sku_id == sku_id)
    return tasks, reviews


async def has_inflight_work(db: AsyncSession, tenant_id: str, sku_id: str | None = None) -> bool:
    tasks, reviews = pending_work(tenant_id, sku_id)
    return bool(await db.scalar(select(tasks.exists() | reviews.exists())))


async def require_products(
    db: AsyncSession, user: dict, sku_ids: list[str], *, exclusive: bool = False,
) -> None:
    # Lock in the same order as suspension and member changes: company, then products.
    if not await db.scalar(select(Tenant.id).where(
        Tenant.id == user["tenant_id"], Tenant.is_deleted == 0, Tenant.status == "active",
    ).with_for_update(read=True)):
        raise HTTPException(403, "工作空间不可用")
    ids = set(sku_ids)
    rows = (await db.execute(select(Sku.id, Sku.assignee_ids).where(
        Sku.id.in_(ids), Sku.tenant_id == user["tenant_id"], Sku.is_deleted == 0,
    ).order_by(Sku.id).with_for_update(read=not exclusive))).all()
    if not ids or len(rows) != len(ids):
        raise HTTPException(404, "目标商品不存在")
    if user["role"] != "admin" and any(user["user_id"] not in row.assignee_ids for row in rows):
        raise HTTPException(403, "仅商品负责人或企业管理员可以操作该商品。")


async def require_product_for(
    db: AsyncSession, user: dict, model: type[Task] | type[Copy] | type[Asset], item_id: str,
) -> None:
    sku_id = await db.scalar(select(model.sku_id).where(
        model.id == item_id, model.tenant_id == user["tenant_id"], model.is_deleted == 0,
    ))
    if not sku_id:
        raise HTTPException(404, "记录不存在")
    await require_products(db, user, [sku_id])
