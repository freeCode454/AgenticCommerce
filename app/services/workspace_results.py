"""Company results for the same cohort of generation tasks, including retries."""

from datetime import timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

from app.models import ComplianceReport, ProviderJob, Sku, Task, TaskNodeRun
from app.models.base import utc_now


def outcomes(tenant_id: str, days: int) -> Select:
    """One row per task. Never count a superseded decision or an earlier execution."""
    report = ComplianceReport
    latest = select(report.id).where(
        report.tenant_id == tenant_id, report.task_id == Task.id, report.is_deleted == 0,
        report.execution_id.is_not_distinct_from(Task.execution_id),
    ).order_by(report.create_time.desc(), report.id.desc()).limit(1).correlate(Task).scalar_subquery()
    passed = and_(Task.status == "completed", report.passed == 1, report.status == "passed")
    return select(
        Task.id, Task.sku_id, Task.status,
        and_(passed, report.human_decision == "approved").label("approved"),
        and_(passed, report.human_decision.is_(None)).label("waiting"),
    ).outerjoin(report, and_(report.id == latest, report.tenant_id == tenant_id)).where(
        Task.tenant_id == tenant_id, Task.is_deleted == 0,
        Task.create_time >= utc_now() - timedelta(days=days),
    )


async def workspace_results(db: AsyncSession, tenant_id: str, days: int) -> dict:
    tasks = outcomes(tenant_id, days).cte("cohort")
    runs = select(
        TaskNodeRun.task_id, func.sum(TaskNodeRun.cost).label("cost"),
    ).where(
        TaskNodeRun.tenant_id == tenant_id, TaskNodeRun.is_deleted == 0,
        TaskNodeRun.task_id.in_(select(tasks.c.id)),
    ).group_by(TaskNodeRun.task_id).subquery()
    jobs = select(ProviderJob.task_id, func.count().label("count")).where(
        ProviderJob.tenant_id == tenant_id, ProviderJob.is_deleted == 0,
        ProviderJob.task_id.in_(select(tasks.c.id)),
        or_(ProviderJob.remote_id.is_not(None), ProviderJob.status.in_(("submitting", "submission_unknown"))),
    ).group_by(ProviderJob.task_id).subquery()
    query = select(
        tasks.c.sku_id, Sku.name, Sku.code, func.count().label("tasks"),
        func.count().filter(tasks.c.approved).label("approved"),
        func.count().filter(tasks.c.waiting).label("waiting"),
        func.count().filter(tasks.c.status == "failed").label("failed"),
        func.coalesce(func.sum(runs.c.cost), 0).label("cost"),
        func.coalesce(func.sum(jobs.c.count), 0).label("unreported"),
    ).select_from(tasks).outerjoin(Sku, and_(
        Sku.id == tasks.c.sku_id, Sku.tenant_id == tenant_id, Sku.is_deleted == 0,
    )).outerjoin(runs, runs.c.task_id == tasks.c.id).outerjoin(jobs, jobs.c.task_id == tasks.c.id)
    grouped = query.group_by(tasks.c.sku_id, Sku.name, Sku.code).subquery()
    totals = (await db.execute(select(
        *[func.coalesce(func.sum(grouped.c[key]), 0).label(key)
          for key in ("tasks", "approved", "waiting", "failed", "cost", "unreported")],
        func.count().filter(grouped.c.approved > 0).label("approved_products"),
    ))).mappings().one()
    top = (await db.execute(select(grouped).order_by(
        grouped.c.cost.desc(), grouped.c.tasks.desc(), grouped.c.sku_id,
    ).limit(5))).mappings()
    counts = {key: int(value) for key, value in totals.items() if key != "cost"}
    return {"days": days, **counts, "cost": round(float(totals["cost"]), 4),
            "products": [{**row, "cost": round(float(row["cost"]), 4), "unreported": int(row["unreported"])}
                         for row in top]}
