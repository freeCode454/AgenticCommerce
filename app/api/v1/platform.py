"""Separate platform administration API. No customer workspace impersonation."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_db, require_platform_admin
from app.services import platform

router = APIRouter(prefix="/platform", tags=["平台管理"], dependencies=[Depends(require_platform_admin)])
DB = Annotated[AsyncSession, Depends(get_db)]
Page = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]


class AccessChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["suspend", "resume"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
    expected_updated_at: AwareDatetime


@router.get("/companies")
async def list_companies(
    db: DB, page: Page = 1, page_size: PageSize = 12, q: Annotated[str, Query(max_length=128)] = "",
    status: Literal["active", "disabled"] | None = None,
) -> dict:
    return {"code": 200, "data": await platform.companies(db, page, page_size, q, status)}


@router.patch("/companies/{tenant_id}")
async def set_access(
    tenant_id: str, req: AccessChange, db: DB, actor: Annotated[dict, Depends(require_platform_admin)],
) -> dict:
    await platform.change_access(db, actor, tenant_id, req.action, req.reason, req.expected_updated_at)
    return {"code": 200, "data": None, "message": "企业访问状态已更新"}


@router.get("/logs")
async def list_logs(db: DB, page: Page = 1, page_size: PageSize = 12) -> dict:
    return {"code": 200, "data": await platform.logs(db, page, page_size)}
