"""
批次任务服务层 (BatchService)
核心业务: 批次创建、批量任务生成
"""

import logging
from typing import Any, Dict, List

from sqlalchemy import select

from app.models.base import generate_uuid32
from app.models.batch import Batch
from app.models.sku import Sku
from app.models.task import Task
from app.core.provider_context import ProviderSnapshot
from app.services.base import BaseService
from app.services.task_queue import deduplicate, enqueue

logger = logging.getLogger("batch_service")


class BatchService(BaseService):

    async def list_batches(self, tenant_id: str, page: int = 1, page_size: int = 10) -> tuple:
        query = select(Batch).where(Batch.tenant_id == tenant_id, Batch.is_deleted == 0)
        query = query.order_by(Batch.create_time.desc())
        items, total = await self.paginate(query, page, page_size)
        return [
            {
                "id": b.id, "name": b.name, "status": b.status,
                "total_count": b.total_count, "completed_count": b.completed_count,
                "failed_count": b.failed_count, "config": b.config,
                "create_time": b.create_time.isoformat() if b.create_time else None,
            }
            for b in items
        ], total

    async def create_batch(
        self, tenant_id: str, user_id: str,
        name: str, sku_ids: List[str], config: Dict[str, Any] = None,
        request_key: str | None = None,
        providers: ProviderSnapshot | None = None,
    ) -> dict:
        """创建批次 + 批量创建 Task 记录，返回各 task 信息供路由层调度工作流"""
        if not sku_ids:
            raise ValueError("sku_ids 不能为空")

        sku_ids = list(dict.fromkeys(sku_ids))
        if len(sku_ids) > 100:
            raise ValueError("每个批次最多包含 100 个商品")
        existing, fingerprint = await deduplicate(self.session, Batch, tenant_id, request_key, {
            "name": name, "sku_ids": sku_ids, "config": config or {},
        })
        if existing:
            tasks = (await self.session.execute(select(Task).where(
                Task.tenant_id == tenant_id, Task.batch_id == existing.id, Task.is_deleted == 0,
            ))).scalars().all()
            return {"batch_id": existing.id, "tasks": [{"task_id": t.id} for t in tasks]}
        owned = (await self.session.execute(select(Sku.id).where(
            Sku.id.in_(sku_ids), Sku.tenant_id == tenant_id, Sku.is_deleted == 0,
        ))).scalars().all()
        if set(owned) != set(sku_ids):
            raise ValueError("部分商品 SKU 不存在或不可访问")

        batch_id = generate_uuid32()
        batch = Batch(
            id=batch_id, tenant_id=tenant_id, name=name,
            status="pending", total_count=len(sku_ids),
            request_key=request_key, request_hash=fingerprint,
            completed_count=0, failed_count=0,
            config=config or {}, created_by=user_id,
        )
        self.session.add(batch)

        task_infos = []
        for sku_id in sku_ids:
            task_id = generate_uuid32()
            task = Task(
                id=task_id, tenant_id=tenant_id, sku_id=sku_id,
                batch_id=batch_id,
                retry_count=0, config=config or {}, created_by=user_id,
            )
            self.session.add(task)
            enqueue(self.session, task, user_id, providers=providers)
            task_infos.append({"task_id": task_id, "sku_id": sku_id, "config": config or {}})

        await self.session.commit()
        logger.info(f"批次创建完成: {batch_id}, 包含 {len(sku_ids)} 个任务")
        return {"batch_id": batch_id, "tasks": task_infos}

    async def get_batch_detail(self, tenant_id: str, batch_id: str) -> dict:
        b_res = await self.session.execute(
            select(Batch).where(Batch.id == batch_id, Batch.tenant_id == tenant_id, Batch.is_deleted == 0)
        )
        batch = b_res.scalar_one_or_none()
        if not batch:
            raise ValueError("批次不存在")

        tasks_res = await self.session.execute(select(Task).where(Task.batch_id == batch_id, Task.tenant_id == tenant_id, Task.is_deleted == 0))
        tasks = tasks_res.scalars().all()

        return {
            "batch": {
                "id": batch.id, "name": batch.name, "status": batch.status,
                "config": batch.config,
                "total_count": batch.total_count, "completed_count": batch.completed_count,
                "failed_count": batch.failed_count,
            },
            "tasks": [
                {"id": t.id, "sku_id": t.sku_id, "status": t.status, "current_node": t.current_node}
                for t in tasks
            ],
        }
