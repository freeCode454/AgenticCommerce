"""
文案服务层 (CopyService)
核心业务: 文案列表查询、详情、人工编辑修改
"""

import logging
from typing import Optional
from sqlalchemy import select, update
from app.services.base import BaseService
from app.models.copy import Copy
from app.models.sku import Sku
from app.models.task import Task
from app.models.compliance import ComplianceReport
from app.services.delivery_content import latest_copy
from app.services.content_versions import preserve_version
from app.core.channels import channel
from app.services.task_queue import TaskConflictError, refresh_batch

logger = logging.getLogger("copy_service")


class CopyService(BaseService):

    async def _selected_copy_ids(self, tenant_id: str, task_ids: set[str]) -> set[str]:
        if not task_ids:
            return set()
        latest = select(Copy.id).where(
            Copy.task_id == Task.id, Copy.tenant_id == tenant_id,
            Copy.execution_id == Task.execution_id, Copy.is_deleted == 0,
        ).order_by(Copy.create_time.desc(), Copy.id.desc()).limit(1).correlate(Task)
        return set(await self.session.scalars(
            select(latest.scalar_subquery()).select_from(Task).where(
                Task.id.in_(task_ids), Task.tenant_id == tenant_id, Task.is_deleted == 0,
            )
        ))

    async def list_copies(
        self, tenant_id: str, page: int = 1, page_size: int = 10,
        sku_id: Optional[str] = None, task_id: Optional[str] = None,
    ) -> tuple:
        query = select(Copy).where(Copy.tenant_id == tenant_id, Copy.is_deleted == 0)
        if sku_id:
            query = query.where(Copy.sku_id == sku_id)
        if task_id:
            query = query.where(Copy.task_id == task_id)
        query = query.order_by(Copy.create_time.desc())

        items, total = await self.paginate(query, page, page_size)

        products = {s.id: s for s in await self.session.scalars(select(Sku).where(
            Sku.tenant_id == tenant_id, Sku.is_deleted == 0, Sku.id.in_({c.sku_id for c in items}),
        ))} if items else {}
        selected = await self._selected_copy_ids(tenant_id, {
            tid for s in products.values() for tid in s.selected_tasks.values()
        })
        channels = {tid: channel(config) for tid, config in await self.session.execute(
            select(Task.id, Task.config).where(Task.tenant_id == tenant_id, Task.is_deleted == 0,
                                             Task.id.in_({c.task_id for c in items}))
        )} if items else {}
        result = []
        for c in items:
            sku_info = products.get(c.sku_id)
            result.append({
                "id": c.id, "task_id": c.task_id, "sku_id": c.sku_id,
                "is_selected": c.id in selected,
                "platform": channels.get(c.task_id),
                "sku_name": sku_info.name if sku_info else "",
                "sku_code": sku_info.code if sku_info else "",
                "assignee_ids": sku_info.assignee_ids if sku_info else [],
                "language": c.language, "title": c.title, "bullets": c.bullets,
                "description": c.description, "keywords": c.keywords,
                "status": c.status,
                "create_time": c.create_time.isoformat() if c.create_time else None,
            })
        return result, total

    async def get_copy(self, tenant_id: str, copy_id: str) -> dict:
        res = await self.session.execute(
            select(Copy).where(Copy.id == copy_id, Copy.tenant_id == tenant_id, Copy.is_deleted == 0)
        )
        c = res.scalar_one_or_none()
        if not c:
            raise ValueError("文案不存在")
        sku = await self.session.scalar(select(Sku).where(
            Sku.id == c.sku_id, Sku.tenant_id == tenant_id, Sku.is_deleted == 0,
        ))
        selected = await self._selected_copy_ids(
            tenant_id, {c.task_id} if sku and c.task_id in sku.selected_tasks.values() else set()
        )
        return {
            "assignee_ids": sku.assignee_ids if sku else [],
            "is_selected": c.id in selected,
            "id": c.id, "task_id": c.task_id, "sku_id": c.sku_id,
            "language": c.language, "title": c.title, "bullets": c.bullets,
            "description": c.description, "keywords": c.keywords,
            "status": c.status,
            "create_time": c.create_time.isoformat() if c.create_time else None,
        }

    async def update_copy(self, tenant_id: str, copy_id: str, update_data: dict, user_id: str | None = None) -> str:
        res = await self.session.execute(
            select(Copy).where(Copy.id == copy_id, Copy.tenant_id == tenant_id, Copy.is_deleted == 0)
        )
        copy_obj = res.scalar_one_or_none()
        if copy_obj is None:
            raise ValueError("文案不存在")
        clean = {k: v for k, v in update_data.items() if v is not None}
        if clean:
            task = (await self.session.execute(select(Task).where(
                Task.id == copy_obj.task_id, Task.tenant_id == tenant_id, Task.is_deleted == 0,
            ).with_for_update())).scalar_one_or_none()
            copy_obj = (await self.session.execute(select(Copy).where(
                Copy.id == copy_id, Copy.tenant_id == tenant_id, Copy.is_deleted == 0,
            ).execution_options(populate_existing=True))).scalar_one_or_none()
            if copy_obj is None:
                raise ValueError("文案不存在")
            current = task is not None and task.execution_id == copy_obj.execution_id
            if current and task.status in {"pending", "running", "retrying"}:
                raise TaskConflictError("任务仍在执行，请等待本次生成结束后编辑文案")
            content_changed = any(
                key != "status" and getattr(copy_obj, key) != value for key, value in clean.items()
            )
            if current and content_changed and await latest_copy(self.session, task) is copy_obj:
                await preserve_version(self.session, task, "edit", user_id)
                if task.status != "canceled":
                    task.status = "review_required"
                await self.session.execute(update(ComplianceReport).where(
                    ComplianceReport.task_id == copy_obj.task_id, ComplianceReport.tenant_id == tenant_id,
                    ComplianceReport.execution_id == task.execution_id, ComplianceReport.is_deleted == 0,
                ).values(passed=0, status="outdated"))
                await refresh_batch(self.session, tenant_id, task.batch_id)
            await self.session.execute(update(Copy).where(Copy.id == copy_id, Copy.tenant_id == tenant_id, Copy.is_deleted == 0).values(**clean))
            await self.session.commit()
        return copy_id
