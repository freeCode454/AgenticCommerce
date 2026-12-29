"""Company-wide reading, with workflow changes reserved for the product team."""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Asset, Copy, Sku, Task


async def require_products(db: AsyncSession, user: dict, sku_ids: list[str]) -> None:
    ids = set(sku_ids)
    rows = (await db.execute(select(Sku.id, Sku.assignee_ids).where(
        Sku.id.in_(ids), Sku.tenant_id == user["tenant_id"], Sku.is_deleted == 0,
    ).order_by(Sku.id).with_for_update(read=True))).all()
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
