"""Operator-only deployment step. Never run migrations or demo seeds on API start."""

import argparse
import asyncio
import json

from minio import Minio
from minio.error import S3Error
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.clients.minio import ensure_bucket_exists, minio_client
from app.conf.config import settings
from app.scripts.init_db import init_db


def check_target(tables: set[str], *, initialize: bool) -> None:
    if initialize:
        if tables:
            raise RuntimeError("初始化要求 public 为空。已有数据请先确认备份和迁移版本。")
    elif not {"alembic_version", "ac_tenant", "ac_user"}.issubset(tables):
        raise RuntimeError("未找到完整的企业库和 Alembic 基线，请核对数据库及挂载卷。")


def prepare_storage(client: Minio = minio_client) -> None:
    """Check the existing bucket without changing any operator-defined policy."""
    ensure_bucket_exists(client=client)
    try:
        policy = json.loads(client.get_bucket_policy(settings.MINIO_BUCKET))
    except S3Error as exc:
        if exc.code == "NoSuchBucketPolicy":
            return
        raise
    statements = policy["Statement"]
    for statement in statements if isinstance(statements, list) else [statements]:
        if statement.get("Effect") != "Allow":
            continue
        principal = statement.get("Principal")
        if isinstance(principal, dict):
            principal = principal.get("AWS", [])
        if not principal or "*" in (principal if isinstance(principal, list) else [principal]):
            raise RuntimeError("素材桶存在未限定身份的授权，请先检查访问策略。未修改原有策略。")


async def prepare(*, initialize: bool) -> None:
    if not settings.is_production:
        raise RuntimeError("仅用于容器环境。开发环境请使用 scripts/dev.ps1。")
    engine = create_async_engine(settings.database_url, poolclass=NullPool, hide_parameters=True)
    try:
        async with engine.begin() as conn:
            if not await conn.scalar(text("SELECT pg_try_advisory_xact_lock(1767218159, 1)")):
                raise RuntimeError("数据库准备任务正在执行，请等待其结束。")
            if await conn.scalar(text("SELECT current_schema()")) != "public":
                raise RuntimeError("请核对 PostgreSQL 搜索路径，当前模式应为 public。")
            rows = await conn.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
            check_target(set(rows), initialize=initialize)
            if not initialize and not await conn.scalar(text("SELECT version_num FROM alembic_version LIMIT 1")):
                raise RuntimeError("迁移版本为空，请先核实历史基线。")
            await asyncio.to_thread(prepare_storage)
            await asyncio.to_thread(init_db)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="显式准备数据库与私有素材桶")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--initialize", action="store_true", help="确认仅对全新空库执行")
    modes.add_argument("--upgrade", action="store_true", help="升级有迁移记录的现有库")
    asyncio.run(prepare(initialize=parser.parse_args().initialize))
