"""
商品 SKU 管理接口 (SKU Router)
薄路由层: 仅负责参数解析、权限检查与 HTTP 响应映射
"""

from typing import Annotated, Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.deps import get_db, get_current_user_and_tenant, require_admin
from app.services.workspace import change_assignees
from app.services.product_access import require_products
from app.services.sku_service import SkuService

router = APIRouter(prefix="/skus", tags=["商品SKU管理"])

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
ProductName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
Description = Annotated[str, StringConstraints(max_length=1024)]


class SkuCreateRequest(BaseModel):
    code: ShortText
    name: ProductName
    category: ShortText
    specs: Dict[str, Any] = {}
    description: Optional[Description] = None
    images: List[str] = []

class SkuUpdateRequest(BaseModel):
    clear_selection_version: int | None = Field(default=None, ge=0, strict=True)
    name: Optional[ProductName] = None
    category: Optional[ShortText] = None
    specs: Optional[Dict[str, Any]] = None
    description: Optional[Description] = None
    images: Optional[List[str]] = None


@router.get("")
async def list_skus(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    q: Optional[str] = None,
    category: Optional[str] = None,
    mine: bool = False,
    writable: bool = False,
    db: AsyncSession = Depends(get_db),
    user_tenant: dict = Depends(get_current_user_and_tenant),
):
    """分页查询商品 SKU 列表"""
    svc = SkuService(db)
    assigned_only = mine or (writable and user_tenant["role"] != "admin")
    items, total = await svc.list_skus(
        user_tenant["tenant_id"], page, page_size, q, category,
        assignee_id=user_tenant["user_id"] if assigned_only else None,
    )
    return {"code": 200, "data": {"items": items, "total": total, "page": page, "page_size": page_size}, "message": "获取成功"}


@router.post("")
async def create_sku(
    req: SkuCreateRequest,
    db: AsyncSession = Depends(get_db),
    user_tenant: dict = Depends(get_current_user_and_tenant),
):
    """新建商品 SKU"""
    svc = SkuService(db)
    try:
        result = await svc.create_sku(
            tenant_id=user_tenant["tenant_id"], user_id=user_tenant.get("user_id"),
            code=req.code, name=req.name, category=req.category,
            specs=req.specs, description=req.description, images=req.images,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"code": 200, "data": result, "message": "商品创建成功"}


class SkuExtractSpecsRequest(BaseModel):
    description: Description


@router.post("/extract-specs")
async def extract_sku_specs(
    req: SkuExtractSpecsRequest,
    db: AsyncSession = Depends(get_db),
    user_tenant: dict = Depends(get_current_user_and_tenant),
):
    """调用 SkuService 服务层从白话描述中提取结构化规格参数 (依赖 prompts/spec_extractor.md 提示词)"""
    if not req.description or not req.description.strip():
        raise HTTPException(status_code=400, detail="描述内容不能为空")

    svc = SkuService(db)
    from app.services.provider_runtime import provider_scope
    async with provider_scope(user_tenant["tenant_id"], db, kinds=("llm",), user_id=user_tenant["user_id"]):
        result = await svc.extract_specs(req.description)
    return {
        "code": 200,
        "data": result.get("specs", {}),
        "is_mock": result.get("is_mock", 0),
        "model": result.get("model", ""),
        "message": "大模型结构化规格提取成功"
    }


@router.get("/{sku_id}")
async def get_sku(
    sku_id: str,
    db: AsyncSession = Depends(get_db),
    user_tenant: dict = Depends(get_current_user_and_tenant),
):
    """获取单个商品 SKU 详情"""
    svc = SkuService(db)
    try:
        result = await svc.get_sku(user_tenant["tenant_id"], sku_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"code": 200, "data": result, "message": "获取成功"}


class AssignmentRequest(BaseModel):
    assignee_ids: List[str] = Field(min_length=1, max_length=100)
    previous_ids: List[str] = Field(max_length=100)


@router.put("/{sku_id}/assignees")
async def assign_product(
    sku_id: str, req: AssignmentRequest, db: AsyncSession = Depends(get_db),
    actor: dict = Depends(require_admin),
) -> dict:
    await change_assignees(db, actor, sku_id, req.assignee_ids, req.previous_ids)
    return {"code": 200, "data": {"id": sku_id}, "message": "负责人已更新"}


@router.put("/{sku_id}")
async def update_sku(
    sku_id: str,
    req: SkuUpdateRequest,
    db: AsyncSession = Depends(get_db),
    user_tenant: dict = Depends(get_current_user_and_tenant),
):
    """更新商品 SKU 信息"""
    await require_products(db, user_tenant, [sku_id], exclusive=True)
    svc = SkuService(db)
    try:
        result_id = await svc.update_sku(
            user_tenant["tenant_id"], sku_id, req.model_dump(exclude={"clear_selection_version"}),
            clear_selection_version=req.clear_selection_version, user_id=user_tenant["user_id"],
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"code": 200, "data": {"id": result_id}, "message": "更新成功"}


@router.delete("/{sku_id}")
async def delete_sku(
    sku_id: str,
    db: AsyncSession = Depends(get_db),
    user_tenant: dict = Depends(get_current_user_and_tenant),
):
    """逻辑删除商品 SKU"""
    await require_products(db, user_tenant, [sku_id], exclusive=True)
    svc = SkuService(db)
    result_id = await svc.delete_sku(user_tenant["tenant_id"], sku_id)
    return {"code": 200, "data": {"id": result_id}, "message": "删除成功"}
