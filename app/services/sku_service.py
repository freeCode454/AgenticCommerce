"""
商品 SKU 服务层 (SkuService)
核心业务: SKU 的增删改查、编码唯一性校验
"""

import logging
from typing import Optional, Dict, Any, List
from sqlalchemy import select, update, func
from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException
from app.models import OperationLog, Task, User
from app.services.base import BaseService
from app.models.sku import Sku

logger = logging.getLogger("sku_service")


class SkuService(BaseService):

    async def list_skus(
        self, tenant_id: str, page: int = 1, page_size: int = 10,
        q: Optional[str] = None, category: Optional[str] = None,
        assignee_id: str | None = None,
    ) -> tuple:
        """分页查询 SKU 列表, 返回 (items_dicts, total)"""
        query = select(Sku).where(Sku.tenant_id == tenant_id, Sku.is_deleted == 0)
        if q:
            query = query.where((Sku.code.ilike(f"%{q}%")) | (Sku.name.ilike(f"%{q}%")))
        if category:
            query = query.where(Sku.category == category)
        if assignee_id:
            query = query.where(Sku.assignee_ids.contains([assignee_id]))
        query = query.order_by(Sku.create_time.desc())

        items, total = await self.paginate(query, page, page_size)
        return await self._with_team(tenant_id, items), total

    async def _with_team(self, tenant_id: str, items: list[Sku]) -> list[dict]:
        if not items:
            return []
        member_ids = {uid for sku in items for uid in sku.assignee_ids}
        names = dict((await self.session.execute(select(User.id, User.name).where(
            User.tenant_id == tenant_id, User.id.in_(member_ids), User.is_deleted == 0, User.status == "active",
        ))).all())
        ranked = select(
            Task.sku_id, Task.id, Task.status, func.count().over(partition_by=Task.sku_id).label("total"),
            func.row_number().over(partition_by=Task.sku_id,
                                   order_by=(Task.create_time.desc(), Task.id.desc())).label("rank"),
        ).where(
            Task.tenant_id == tenant_id, Task.is_deleted == 0, Task.sku_id.in_([s.id for s in items]),
        ).subquery()
        history = (await self.session.execute(select(ranked).where(ranked.c.rank == 1))).all()
        latest = {row.sku_id: {"id": row.id, "status": row.status, "total": row.total} for row in history}
        return [{
            **self._to_dict(s), "assignee_ids": s.assignee_ids,
            "assignees": [{"id": uid, "name": names[uid]} for uid in s.assignee_ids if uid in names],
            "latest_task": latest.get(s.id),
        } for s in items]

    async def create_sku(
        self, tenant_id: str, user_id: str,
        code: str, name: str, category: str,
        specs: Dict[str, Any] = None, description: str = None, images: List[str] = None,
    ) -> dict:
        """创建 SKU, 如果 code 已存在则抛异常"""
        check = await self.session.execute(
            select(Sku).where(Sku.tenant_id == tenant_id, Sku.code == code, Sku.is_deleted == 0)
        )
        if check.scalar_one_or_none():
            raise ValueError(f"商品编码 {code} 已存在")

        # Serialise with offboarding. A concurrent disable must not strand a newly created product.
        active = await self.session.scalar(select(User.id).where(
            User.tenant_id == tenant_id, User.id == user_id, User.status == "active", User.is_deleted == 0,
        ).with_for_update(read=True))
        if not active:
            raise HTTPException(403, "当前账号不可用")

        sku = Sku(
            tenant_id=tenant_id, code=code, name=name, category=category,
            specs=specs or {}, description=description or "", images=images or [],
            created_by=user_id, assignee_ids=[user_id],
        )
        self.session.add(sku)
        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            raise HTTPException(409, "当前工作空间已存在相同商品编码") from None
        await self.session.refresh(sku)
        logger.info("新建 SKU id=%s", sku.id)
        return {"id": sku.id, "code": sku.code, "name": sku.name}

    async def get_sku(self, tenant_id: str, sku_id: str) -> dict:
        """查询单个 SKU 详情"""
        sku = await self._get_or_404(tenant_id, sku_id)
        return (await self._with_team(tenant_id, [sku]))[0]

    async def update_sku(
        self, tenant_id: str, sku_id: str, update_data: dict, *,
        clear_selection_version: int | None = None, user_id: str,
    ) -> str:
        """更新 SKU 非空字段"""
        sku = await self._get_or_404(tenant_id, sku_id)
        clean = {k: v for k, v in update_data.items() if v is not None and getattr(sku, k) != v}
        if clean:
            if sku.selected_tasks or clear_selection_version is not None:
                if not sku.selected_tasks or sku.selection_version != clear_selection_version:
                    raise HTTPException(409, "团队当前版本已变化，请刷新商品列表后重新确认。")
                self.session.add(OperationLog(
                    tenant_id=tenant_id, user_id=user_id, created_by=user_id,
                    action="unselect_content", target_type="sku", target_id=sku.id,
                    detail={"previous_tasks": sku.selected_tasks, "task_id": None, "reason": "sku_changed"},
                ))
                clean.update(selected_task_id=None, channel_tasks={}, selection_version=sku.selection_version + 1)
            await self.session.execute(update(Sku).where(Sku.id == sku_id, Sku.tenant_id == tenant_id, Sku.is_deleted == 0).values(**clean))
            await self.session.commit()
        return sku_id

    async def delete_sku(self, tenant_id: str, sku_id: str) -> str:
        """逻辑删除"""
        from app.services.product_access import has_inflight_work

        if await has_inflight_work(self.session, tenant_id, sku_id):
            raise HTTPException(409, "该商品仍有生成或审核任务，请等待任务结束后再删除。")
        await self.session.execute(
            update(Sku).where(Sku.tenant_id == tenant_id, Sku.id == sku_id, Sku.is_deleted == 0).values(is_deleted=1)
        )
        await self.session.commit()
        return sku_id

    async def extract_specs(self, description: str) -> dict:
        """从白话长描述中提取结构化规格参数 (基于独立 Prompt 模版与 Qwen LLM 服务)"""
        import json
        import re
        from app.prompt.templates import render_prompt_template
        from app.clients.provider_factory import ProviderDiagnosticError, ProviderFactory

        # 1. 从 prompts/spec_extractor.md 独立加载与渲染提示词
        rendered_prompt = render_prompt_template("spec_extractor", description=description)

        # 2. 调用模型服务层
        llm = ProviderFactory.get_llm_client()
        messages = [{"role": "user", "content": rendered_prompt}]

        res = await llm.chat_completion(messages=messages, temperature=0.1)
        content = res.get("content")
        if not isinstance(content, str):
            raise ProviderDiagnosticError("模型没有返回规格文本，请检查模型配置。")

        # 3. 提取与清洗 JSON 对象
        json_match = re.search(r"\{.*\}", content, re.DOTALL)
        if json_match:
            content = json_match.group(0)

        try:
            specs_dict = json.loads(content)
            if isinstance(specs_dict, dict):
                return {
                    "specs": specs_dict,
                    "is_mock": res.get("is_mock", 0),
                    "model": res.get("model", ""),
                }
        except json.JSONDecodeError:
            logger.warning("模型规格提取返回了无效的 JSON")
        raise ProviderDiagnosticError("模型返回的规格格式无效，请重试或手动填写。")

    # ─── private helpers ───

    async def _get_or_404(self, tenant_id: str, sku_id: str) -> Sku:
        res = await self.session.execute(
            select(Sku).where(Sku.tenant_id == tenant_id, Sku.id == sku_id, Sku.is_deleted == 0)
        )
        sku = res.scalar_one_or_none()
        if not sku:
            raise ValueError("商品 SKU 不存在")
        return sku

    @staticmethod
    def _to_dict(s: Sku) -> dict:
        return {
            "id": s.id, "code": s.code, "name": s.name, "category": s.category,
            "selected_task_id": s.selected_task_id,
            "selected_tasks": s.selected_tasks,
            "selection_version": s.selection_version,
            "specs": s.specs, "description": s.description, "images": s.images,
            "create_time": s.create_time.isoformat() if s.create_time else None,
        }
