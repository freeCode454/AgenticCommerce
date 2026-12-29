"""Immutable provider snapshots, isolated by asynchronous execution context."""

from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Literal

ProviderKind = Literal["llm", "image", "video"]
ProviderServiceName = Literal["dashscope", "siliconflow", "openai", "zhipu"]

SERVICE_NAMES = {
    "dashscope": "阿里云百炼",
    "siliconflow": "硅基流动",
    "openai": "OpenAI",
    "zhipu": "智谱 AI",
}
DEFAULT_EMBEDDINGS = {
    "dashscope": "text-embedding-v4",
    "siliconflow": "BAAI/bge-m3",
    "openai": "text-embedding-3-small",
    "zhipu": "embedding-3",
}


@dataclass(frozen=True)
class ProviderBinding:
    provider_id: str
    model: str
    api_key: str = field(repr=False)
    embedding_model: str = "text-embedding-v4"
    api_base: str | None = None
    service: ProviderServiceName = "dashscope"


@dataclass(frozen=True)
class ProviderSnapshot:
    tenant_id: str
    bindings: tuple[tuple[str, ProviderBinding], ...]

    def get(self, kind: str) -> ProviderBinding | None:
        return next((binding for key, binding in self.bindings if key == kind), None)


active_providers: ContextVar[ProviderSnapshot | None] = ContextVar(
    "active_providers", default=None
)
