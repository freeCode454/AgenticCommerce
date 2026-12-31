"""
生成任务服务层 (TaskService)
核心业务: 任务的创建、查询、工作流调度、详情聚合
"""

import logging
from typing import Any, Dict, Optional

from pydantic import ValidationError
from sqlalchemy import func, select

from app.api.task_config import TaskConfig
from app.services.delivery_content import (
    complete_media, current_media, latest_copy, latest_report, report_data, report_status,
)
from app.models.base import generate_uuid32, utc_now
from app.models.batch import Batch
from app.models.provider_job import ProviderJob
from app.models.sku import Sku
from app.models.task import Task
from app.models.task_execution import TaskExecution
from app.models.task_node_run import TaskNodeRun
from app.core.provider_context import ProviderSnapshot
from app.core.node_logs import log_value
from app.services.base import BaseService
from app.services.content_versions import preserve_version
from app.services.task_revision import revision_options
from app.services.task_queue import (
    TaskConflictError,
    deduplicate,
    enqueue,
    refresh_batch,
)
from app.services.workflow_checkpoint import mark_unknown_submission
from app.services.workspace_results import outcomes

logger = logging.getLogger("task_service")
ACTIVE_TASK_STATES = {"pending", "running", "retrying"}


class TaskService(BaseService):

    async def list_tasks(
        self, tenant_id: str, page: int = 1, page_size: int = 10,
        status: Optional[str] = None, sku_id: Optional[str] = None,
        assignee_id: str | None = None,
        days: int | None = None, outcome: str | None = None, platform: str | None = None,
    ) -> tuple:
        """分页查询任务列表（含 SKU 关联信息）"""
        query = select(Task).where(Task.tenant_id == tenant_id, Task.is_deleted == 0)
        if platform:
            query = query.where(func.coalesce(Task.config["platform"].as_string(), "amazon") == platform)
        if status:
            query = query.where(Task.status == status)
        if days or outcome:
            period = outcomes(tenant_id, days or 30).subquery()
            matching = select(period.c.id)
            if outcome:
                matching = matching.where(period.c[outcome])
            query = query.where(Task.id.in_(matching))
        if sku_id:
            query = query.where(Task.sku_id == sku_id)
        if assignee_id:
            query = query.where(Task.sku_id.in_(select(Sku.id).where(
                Sku.tenant_id == tenant_id, Sku.is_deleted == 0, Sku.assignee_ids.contains([assignee_id]),
            )))
        query = query.order_by(Task.create_time.desc())

        items, total = await self.paginate(query, page, page_size)

        products = {s.id: s for s in await self.session.scalars(select(Sku).where(
            Sku.tenant_id == tenant_id, Sku.is_deleted == 0, Sku.id.in_({t.sku_id for t in items}),
        ))} if items else {}
        result = []
        for t in items:
            sku_info = products.get(t.sku_id)
            result.append({
                "id": t.id, "sku_id": t.sku_id,
                "is_selected": bool(sku_info and t.id in sku_info.selected_tasks.values()),
                "sku_code": sku_info.code if sku_info else "",
                "sku_name": sku_info.name if sku_info else "",
                "assignee_ids": sku_info.assignee_ids if sku_info else [],
                "batch_id": t.batch_id, "status": t.status,
                "current_node": t.current_node, "retry_count": t.retry_count,
                "config": t.config,
                "create_time": t.create_time.isoformat() if t.create_time else None,
            })
        return result, total

    async def create_task(
        self, tenant_id: str, user_id: str,
        sku_id: str, batch_id: Optional[str] = None,
        config: Dict[str, Any] = None,
        request_key: str | None = None,
        providers: ProviderSnapshot | None = None,
    ) -> dict:
        """原子保存任务与排队记录；重复请求复用已有任务"""
        existing, fingerprint = await deduplicate(self.session, Task, tenant_id, request_key, {
            "sku_id": sku_id, "batch_id": batch_id, "config": config or {},
        })
        if existing:
            return {"task_id": existing.id, "sku_id": existing.sku_id, "config": existing.config, "status": existing.status}
        sku_check = await self.session.execute(
            select(Sku).where(Sku.id == sku_id, Sku.tenant_id == tenant_id, Sku.is_deleted == 0)
        )
        if not sku_check.scalar_one_or_none():
            raise ValueError("目标商品 SKU 不存在")
        if batch_id and (await self.session.execute(select(Batch).where(
            Batch.id == batch_id, Batch.tenant_id == tenant_id, Batch.is_deleted == 0,
        ))).scalar_one_or_none() is None:
            raise ValueError("目标批次不存在")

        task_id = generate_uuid32()
        task = Task(
            id=task_id, tenant_id=tenant_id, sku_id=sku_id,
            batch_id=batch_id, request_key=request_key, request_hash=fingerprint,
            retry_count=0, config=config or {}, created_by=user_id,
        )
        self.session.add(task)
        enqueue(self.session, task, user_id, providers=providers)
        await refresh_batch(self.session, tenant_id, batch_id)
        await self.session.commit()

        logger.info(f"任务创建成功: {task_id}, sku={sku_id}")
        return {"task_id": task_id, "sku_id": sku_id, "config": config or {}, "status": "pending"}

    async def get_task_detail(self, tenant_id: str, task_id: str) -> dict:
        """聚合查询: 任务 + 文案 + 素材资产 + 质检报告"""
        res = await self.session.execute(
            select(Task).where(Task.id == task_id, Task.tenant_id == tenant_id, Task.is_deleted == 0)
        )
        task = res.scalar_one_or_none()
        if not task:
            raise ValueError("任务不存在")

        # 关联查询：仅展示当前执行的产物，历史费用与记录仍保留。
        copy_obj = await latest_copy(self.session, task)
        assets = await current_media(self.session, task)
        report_obj = await latest_report(self.session, task)
        sku_obj = (await self.session.execute(select(Sku).where(Sku.id == task.sku_id, Sku.tenant_id == tenant_id, Sku.is_deleted == 0))).scalar_one_or_none()
        execution = (await self.session.execute(select(TaskExecution).where(
            TaskExecution.id == task.execution_id, TaskExecution.tenant_id == tenant_id,
            TaskExecution.task_id == task_id, TaskExecution.is_deleted == 0,
        ))).scalar_one_or_none()
        jobs = (await self.session.execute(select(ProviderJob).where(
            ProviderJob.tenant_id == tenant_id, ProviderJob.task_id == task_id,
            ProviderJob.execution_id == task.execution_id, ProviderJob.is_deleted == 0,
        ).order_by(ProviderJob.round.desc()))).scalars().all()

        return {
            "task": {
                "id": task.id, "sku_id": task.sku_id,
                "is_selected": bool(sku_obj and task.id in sku_obj.selected_tasks.values()),
                "sku_name": sku_obj.name if sku_obj else "",
                "assignee_ids": sku_obj.assignee_ids if sku_obj else [],
                "sku_code": sku_obj.code if sku_obj else "",
                "status": task.status, "current_node": task.current_node,
                "execution_id": task.execution_id, "error_message": task.error_message,
                "next_poll_at": execution.next_poll_at.isoformat() if execution and execution.next_poll_at else None,
                "retry_count": task.retry_count, "config": task.config,
                "create_time": task.create_time.isoformat() if task.create_time else None,
            },
            "copy": {
                "title": copy_obj.title, "bullets": copy_obj.bullets,
                "description": copy_obj.description, "keywords": copy_obj.keywords,
            } if copy_obj else None,
            "remote_jobs": [{
                "id": job.id, "remote_id": job.remote_id, "round": job.round + 1,
                "status": job.status, "remote_status": job.remote_status, "model": job.model,
                "error_message": job.error_message, "billing_status": "not_reported",
                "expires_at": job.expires_at.isoformat(),
            } for job in jobs],
            "assets": [
                {
                    "id": a.id, "type": a.type, "sub_type": a.sub_type, "url": a.display_url,
                    "is_mock": a.is_mock, "meta": a.meta,
                    "archive_status": a.archive_status, "archive_error": a.archive_error,
                }
                for a in assets
            ],
            "compliance_report": report_data(report_obj) if report_obj else None,
            "review_media_complete": complete_media(task, assets),
            "revision_options": revision_options(task, execution, sku_obj, copy_obj, assets, report_obj, jobs),
        }

    async def get_node_runs(self, tenant_id: str, task_id: str) -> list:
        """获取任务节点执行明细"""
        task = (await self.session.execute(select(Task).where(
            Task.id == task_id, Task.tenant_id == tenant_id, Task.is_deleted == 0,
        ))).scalar_one_or_none()
        if task is None:
            return []
        query = (
            select(TaskNodeRun)
            .where(TaskNodeRun.task_id == task_id, TaskNodeRun.tenant_id == tenant_id, TaskNodeRun.is_deleted == 0, TaskNodeRun.execution_id == task.execution_id)
            .order_by(TaskNodeRun.create_time.asc(), TaskNodeRun.id.asc())
        )
        result = await self.session.execute(query)
        return [
            {
                "id": r.id, "node_name": r.node_name, "status": r.status,
                "execution_id": r.execution_id,
                "elapsed_ms": r.elapsed_ms, "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens, "cost": r.cost,
                "input_data": log_value(r.input_data), "output_data": log_value(r.output_data),
                "model_info": log_value({
                    key: value for key, value in (r.prompt_record or {}).items()
                    if key in {"model", "service"} and isinstance(value, str)
                }) if isinstance(r.prompt_record, dict) else {},
                "create_time": r.create_time.isoformat() if r.create_time else None,
            }
            for r in result.scalars().all()
        ]

    async def retrigger_task(
        self, tenant_id: str, task_id: str, request_key: str | None = None,
        user_id: str | None = None, providers: ProviderSnapshot | None = None,
    ) -> dict:
        """锁定任务后创建新的持久化执行，阻止重复排队"""
        res = await self.session.execute(
            select(Task).where(Task.id == task_id, Task.tenant_id == tenant_id, Task.is_deleted == 0).with_for_update()
        )
        task = res.scalar_one_or_none()
        if not task:
            raise ValueError("任务不存在")
        if (task.config or {}).get("revision") or (task.config or {}).get("restored_from"):
            raise TaskConflictError("独立版本不能直接覆盖。请在工作台选择重做内容，或返回原任务重试。")
        if request_key is not None:
            if not request_key.strip() or len(request_key) > 128:
                raise TaskConflictError("Idempotency-Key 必须为 1–128 个字符")
            previous = (await self.session.execute(select(TaskExecution.id).where(
                TaskExecution.task_id == task_id, TaskExecution.tenant_id == tenant_id,
                TaskExecution.request_key == request_key, TaskExecution.is_deleted == 0,
            ))).first()
            if previous:
                return {"task_id": task.id, "sku_id": task.sku_id, "config": task.config or {}, "status": task.status}
        active = (await self.session.execute(select(TaskExecution.id).where(
            TaskExecution.task_id == task_id, TaskExecution.tenant_id == tenant_id,
            TaskExecution.status.in_(("pending", "running")), TaskExecution.is_deleted == 0,
        ))).first()
        if task.status in ACTIVE_TASK_STATES or active:
            raise TaskConflictError("任务已排队或正在执行，请勿重复触发")
        if task.status == "review_required":
            report = await latest_report(self.session, task)
            if report and report_status(report) == "reviewing":
                raise TaskConflictError("文案审核正在进行，请等待结果后再重新生成")

        try:
            TaskConfig.model_validate(task.config or {})
        except ValidationError as error:
            raise TaskConflictError("旧任务的生成配置不再支持，请新建英文完整生成任务。") from error
        await preserve_version(self.session, task, "rerun", user_id)
        enqueue(self.session, task, user_id, request_key=request_key, providers=providers)
        await refresh_batch(self.session, tenant_id, task.batch_id)
        await self.session.commit()
        return {"task_id": task_id, "sku_id": task.sku_id, "config": task.config or {}, "status": "pending"}

    async def cancel_task(
        self, tenant_id: str, task_id: str, execution_id: str | None, user_id: str,
    ) -> dict:
        """Stop this attempt and keep the local state of already submitted requests."""
        task = (await self.session.execute(select(Task).where(
            Task.id == task_id, Task.tenant_id == tenant_id, Task.is_deleted == 0,
        ).with_for_update())).scalar_one_or_none()
        if task is None:
            raise LookupError("任务不存在")
        if task.execution_id != execution_id:
            raise TaskConflictError("任务已切换到新的执行，请刷新后再取消")
        result = {"task_id": task_id, "execution_id": execution_id, "status": "canceled"}
        if task.status == "canceled":
            return result
        if task.status not in ACTIVE_TASK_STATES:
            raise TaskConflictError("只有排队中或执行中的任务可以取消")

        execution = None
        if execution_id is not None:
            execution = (await self.session.execute(select(TaskExecution).where(
                TaskExecution.id == execution_id, TaskExecution.task_id == task_id,
                TaskExecution.tenant_id == tenant_id, TaskExecution.is_deleted == 0,
            ).with_for_update())).scalar_one_or_none()
            if execution is None or execution.status not in {"pending", "running"}:
                raise TaskConflictError("执行状态已更新，请刷新后重试")

        started = task.status != "pending" or bool(execution and execution.started_at)
        message = (
            "已停止本地后续步骤。已发出的模型请求可能继续执行或产生费用，请核对厂商账单。"
            if started else "已从本地队列取消。"
        )
        task.status, task.error_message, task.updated_by = "canceled", message, user_id
        if execution is not None:
            execution.status, execution.finished_at = "canceled", utc_now()
            execution.error_message, execution.updated_by = message, user_id
            execution.next_poll_at = None
            await mark_unknown_submission(self.session, tenant_id, task_id, execution.id)
        latest_node = await self.session.scalar(select(TaskNodeRun).where(
            TaskNodeRun.tenant_id == tenant_id, TaskNodeRun.task_id == task_id,
            TaskNodeRun.execution_id == execution_id, TaskNodeRun.is_deleted == 0,
        ).order_by(TaskNodeRun.create_time.desc(), TaskNodeRun.id.desc()).limit(1))
        if latest_node is not None and latest_node.status == "running":
            latest_node.status, latest_node.updated_by = "canceled", user_id
        await refresh_batch(self.session, tenant_id, task.batch_id)
        await self.session.commit()
        return result
