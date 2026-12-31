"""Workspace-scoped content history and explicit selection/restore actions."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user_and_tenant, get_db
from app.models import Sku
from app.services.content_versions import Version, list_versions, load_version, restore_version, select_version
from app.services.product_access import require_products
from app.services.task_queue import TaskConflictError

router = APIRouter(prefix="/skus/{sku_id}/versions", tags=["商品内容版本"])
Db = Annotated[AsyncSession, Depends(get_db)]
Actor = Annotated[dict, Depends(get_current_user_and_tenant)]


class VersionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")


class SelectionInput(VersionInput):
    selection_version: int = Field(ge=0)
    selected: bool


async def product(sku_id: str, db: Db, actor: Actor, *, write: bool = False) -> Sku:
    if write:
        await require_products(db, actor, [sku_id], exclusive=True)
    sku = await db.scalar(
        select(Sku)
        .where(
            Sku.id == sku_id,
            Sku.tenant_id == actor["tenant_id"],
            Sku.is_deleted == 0,
        )
        .execution_options(populate_existing=True)
    )
    if not sku:
        raise HTTPException(404, "商品不存在")
    return sku


async def response(operation):
    try:
        result = await operation
        return {"code": 200, "data": result.data if isinstance(result, Version) else result}
    except TaskConflictError as error:
        raise HTTPException(409, str(error)) from None
    except LookupError:
        raise HTTPException(404, "版本不存在或已更新，请刷新。") from None


@router.get("")
async def versions(
    sku_id: str,
    task_id: str,
    db: Db,
    actor: Actor,
    page: int = Query(1, ge=1),
    page_size: int = Query(8, ge=1, le=50),
):
    sku = await product(sku_id, db, actor)
    return await response(list_versions(db, sku, task_id, page, page_size))


@router.get("/{version_id}")
async def get_version(sku_id: str, version_id: str, db: Db, actor: Actor):
    sku = await product(sku_id, db, actor)
    return await response(load_version(db, sku, version_id))


@router.put("/{version_id}/selection")
async def select_content(sku_id: str, version_id: str, req: SelectionInput, db: Db, actor: Actor):
    sku = await product(sku_id, db, actor, write=True)
    return await response(select_version(db, sku, actor, version_id, **req.model_dump()))


@router.post("/{version_id}/restore")
async def restore_content(
    sku_id: str,
    version_id: str,
    req: VersionInput,
    db: Db,
    actor: Actor,
    request_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=128),
):
    sku = await product(sku_id, db, actor, write=True)
    return await response(restore_version(db, sku, actor, version_id, req.fingerprint, request_key))
