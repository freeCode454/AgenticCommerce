"""Platform operations are deliberately limited to company metadata and access."""
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import OperationLog, Tenant, User
from app.models.base import utc_now
from app.models.tenant import PLATFORM_ID
from app.services.product_access import has_inflight_work, pending_work


async def companies(
    db: AsyncSession, page: int, page_size: int, q: str, status: str | None,
) -> dict:
    conditions = [Tenant.is_deleted == 0, Tenant.id != PLATFORM_ID]
    if search := q.strip().lower():
        conditions.append(or_(
            func.lower(Tenant.name).contains(search, autoescape=True), Tenant.id == search,
        ))
    if status:
        conditions.append(Tenant.status == status)
    count = select(func.count(User.id)).where(
        User.tenant_id == Tenant.id, User.status == "active", User.is_deleted == 0,
    ).correlate(Tenant).scalar_subquery()
    tasks, reviews = pending_work(Tenant.id)
    query = select(
        Tenant.id, Tenant.name, Tenant.status, Tenant.create_time.label("created_at"),
        Tenant.update_time.label("updated_at"), count.label("member_count"),
        (tasks.exists() | reviews.exists()).label("busy"),
    ).where(*conditions).order_by(Tenant.create_time.desc(), Tenant.id)
    total = await db.scalar(select(func.count(Tenant.id)).where(*conditions))
    rows = await db.execute(query.limit(page_size).offset((page - 1) * page_size))
    return {"items": [dict(row) for row in rows.mappings()], "total": total}


async def change_access(
    db: AsyncSession, actor: dict, tenant_id: str, action: str, reason: str, expected_updated_at: datetime,
) -> None:
    company = await db.scalar(select(Tenant).where(
        Tenant.id == tenant_id, Tenant.id != PLATFORM_ID, Tenant.is_deleted == 0,
    ).with_for_update().execution_options(populate_existing=True))
    if company is None:
        raise HTTPException(404, "企业不存在")
    suspend = action == "suspend"
    if company.status != ("active" if suspend else "disabled") or company.update_time != expected_updated_at:
        raise HTTPException(409, "企业状态已变化，请刷新列表后重新确认。")
    if suspend:
        if await has_inflight_work(db, tenant_id):
            raise HTTPException(409, "企业仍有生成或审核任务，请等待任务结束后再暂停。")
        users = update(User).where(User.tenant_id == tenant_id, User.is_deleted == 0)
        await db.execute(users.values(session_version=User.session_version + 1))
        await db.execute(users.where(User.status == "invited").values(
            invite_digest=None, invite_expires_at=utc_now(),
        ))
    company.status = "disabled" if suspend else "active"
    company.update_time = utc_now()
    db.add(OperationLog(
        tenant_id=PLATFORM_ID, target_type="tenant", target_id=company.id,
        user_id=actor["user_id"], created_by=actor["user_id"], user_name=actor["name"],
        action="暂停企业" if suspend else "恢复企业",
        detail={"name": company.name, "reason": reason},
    ))
    await db.commit()


async def logs(db: AsyncSession, page: int, page_size: int) -> dict:
    conditions = [OperationLog.tenant_id == PLATFORM_ID, OperationLog.target_type == "tenant",
                  OperationLog.is_deleted == 0]
    total = await db.scalar(select(func.count(OperationLog.id)).where(*conditions))
    rows = await db.scalars(select(OperationLog).where(*conditions).order_by(
        OperationLog.create_time.desc(), OperationLog.id,
    ).limit(page_size).offset((page - 1) * page_size))
    return {"items": [{
        "id": row.id, "company_id": row.target_id, "name": row.detail.get("name"),
        "action": row.action, "reason": row.detail.get("reason"), "operator": row.user_name,
        "operator_id": row.user_id, "created_at": row.create_time,
    } for row in rows], "total": total}
