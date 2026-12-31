"""Tenant provider resolution. Loading a snapshot does not call any model."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.postgres import AsyncSessionLocal
from app.conf.config import settings
from app.core.provider_context import (
    DEFAULT_EMBEDDINGS,
    SERVICE_NAMES,
    ProviderBinding,
    ProviderKind,
    ProviderServiceName,
    ProviderSnapshot,
    active_providers,
)
from app.core.provider_keys import ProviderConfigurationError, decrypt_api_key
from app.models.provider import Provider

DEFAULT_MODELS = {
    "llm": "qwen-plus",
    "image": "qwen-image-3.0-pro",
    "video": "wan3.0-video",
}


class ModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    model: str = Field(
        min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$"
    )
    credential_source: Literal["environment", "stored"]
    service: ProviderServiceName = "dashscope"
    embedding_model: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]*$",
    )


def model_config(kind: str, value: dict[str, Any]) -> dict[str, Any]:
    if kind not in DEFAULT_MODELS:
        raise ProviderConfigurationError("当前厂商类型没有可用的模型适配器。")
    try:
        parsed = ModelConfig.model_validate(value)
        if kind != "llm" and parsed.embedding_model is not None:
            raise ValueError()
    except (ValidationError, ValueError):
        raise ProviderConfigurationError(
            "模型参数无效，请核对服务商、模型 ID 和凭据来源。"
        ) from None
    if parsed.service != "dashscope" and (kind != "llm" or parsed.credential_source != "stored"):
        raise ProviderConfigurationError(f"{SERVICE_NAMES[parsed.service]} 支持语言与向量模型，请填写 API Key。")
    result = parsed.model_dump(exclude_none=True)
    if kind == "llm":
        result.setdefault("embedding_model", DEFAULT_EMBEDDINGS[parsed.service])
    return result


def default_config(kind: str) -> dict[str, Any]:
    return model_config(
        kind,
        {"model": DEFAULT_MODELS.get(kind, ""), "credential_source": "environment"},
    )


def applied(provider: Provider) -> bool:
    return isinstance(provider.config, dict) and "credential_source" in provider.config


def check_source(tenant_id: str, config: dict, owner_id: str | None = None) -> None:
    if owner_id is not None and config["credential_source"] != "stored":
        raise ProviderConfigurationError("个人模型请使用自己的 API Key。")
    if config["credential_source"] == "environment" and tenant_id != settings.ENV_PROVIDER_TENANT_ID:
        raise ProviderConfigurationError("本企业仅可使用本工作空间的 API Key。")


def environment_key(kind: str) -> str:
    if kind == "image":
        return settings.WANX_API_KEY or settings.DASHSCOPE_API_KEY
    return settings.DASHSCOPE_API_KEY


def resolve_binding(provider: Provider) -> ProviderBinding:
    if not applied(provider):
        raise ProviderConfigurationError("请先保存这条旧配置，再测试或应用。")
    config = model_config(provider.type, provider.config)
    check_source(provider.tenant_id, config, provider.owner_id)
    # None is deliberately distinct from an empty stored credential in the clients.
    if config["credential_source"] == "stored":
        key = decrypt_api_key(
            provider.api_key_enc,
            provider.tenant_id,
            provider.id,
            settings.PROVIDER_ENCRYPTION_KEY,
        )
    else:
        key = environment_key(provider.type)
    return ProviderBinding(
        provider.id,
        config["model"],
        key,
        config.get("embedding_model", "text-embedding-v4"),
        service=config["service"],
    )


async def selected_rows(
    db: AsyncSession, tenant_id: str,
    provider_id: str | None = None, kinds: tuple[ProviderKind, ...] | None = None,
    user_id: str | None = None,
) -> dict[str, Provider]:
    """Resolve each purpose independently, before reading any credential."""
    query = select(Provider).where(Provider.tenant_id == tenant_id, Provider.is_deleted == 0)
    if provider_id is not None:
        query = query.where(Provider.id == provider_id, Provider.owner_id == user_id)
    else:
        query = query.where(
            Provider.is_default == 1,
            or_(Provider.owner_id.is_(None), Provider.owner_id == user_id),
        )
    if kinds is not None:
        query = query.where(Provider.type.in_(kinds))
    rows = list((await db.execute(query)).scalars().all())
    if provider_id is not None and (len(rows) != 1 or not applied(rows[0])):
        raise ProviderConfigurationError("目标配置不存在、不可访问或尚未保存应用。")
    choices: dict[tuple[str | None, str], Provider] = {}
    for row in rows:
        if row.tenant_id != tenant_id or row.owner_id not in (None, user_id) or (
            provider_id is not None and (row.id != provider_id or row.owner_id != user_id)
        ):
            raise ProviderConfigurationError("模型配置不属于当前工作空间或目标记录。")
        if provider_id is None and (not row.is_default or not applied(row)):
            continue
        key = (row.owner_id, row.type)
        if key in choices:
            raise ProviderConfigurationError("同一模型类型存在多条默认配置，请重新选择默认配置。")
        choices[key] = row
    selected = {kind: row for (owner, kind), row in choices.items() if owner is None}
    selected.update({kind: row for (owner, kind), row in choices.items() if owner is not None})
    return selected


async def load_snapshot(
    db: AsyncSession, tenant_id: str,
    provider_id: str | None = None, kinds: tuple[ProviderKind, ...] | None = None,
    user_id: str | None = None,
) -> ProviderSnapshot:
    rows = await selected_rows(db, tenant_id, provider_id, kinds, user_id)
    bindings = []
    for kind, row in rows.items():
        binding = resolve_binding(row)
        if row.owner_id is not None and not binding.api_key:
            raise ProviderConfigurationError("个人模型缺少有效密钥，请更新 API Key 或切回企业默认。")
        bindings.append((kind, binding))
    return ProviderSnapshot(tenant_id, tuple(bindings))


def has_key(snapshot: ProviderSnapshot, kind: str) -> bool:
    binding = snapshot.get(kind)
    if binding is not None:
        return bool(binding.api_key.strip())
    return snapshot.tenant_id == settings.ENV_PROVIDER_TENANT_ID and bool(environment_key(kind).strip())


async def check_generation_models(
    db: AsyncSession, tenant_id: str, user_id: str | None = None,
    *, kinds: tuple[ProviderKind, ...] | None = None,
) -> ProviderSnapshot:
    """Select once at submission, including the submitter's overrides."""
    snapshot = await load_snapshot(db, tenant_id, user_id=user_id, kinds=kinds)
    labels = {"llm": "语言", "image": "图片", "video": "视频"}
    missing = [label for kind, label in labels.items()
               if (kinds is None or kind in kinds) and not has_key(snapshot, kind)]
    if missing:
        raise ProviderConfigurationError(
            f"请在模型服务中配置{'、'.join(missing)}模型和密钥，或联系管理员设置企业默认。尚未提交生成任务。"
        )
    return snapshot


@asynccontextmanager
async def provider_scope(
    tenant_id: str,
    db: AsyncSession | None = None,
    provider_id: str | None = None,
    kinds: tuple[ProviderKind, ...] | None = None,
    user_id: str | None = None,
) -> AsyncIterator[ProviderSnapshot]:
    if db is None:
        async with AsyncSessionLocal() as session:
            snapshot = await load_snapshot(session, tenant_id, provider_id, kinds, user_id)
    else:
        snapshot = await load_snapshot(db, tenant_id, provider_id, kinds, user_id)
    if kinds:
        for kind in kinds:
            if not has_key(snapshot, kind):
                raise ProviderConfigurationError("请先在模型服务中添加个人模型和 API Key，或联系管理员设置企业默认。")
    token = active_providers.set(snapshot)
    try:
        yield snapshot
    finally:
        active_providers.reset(token)
