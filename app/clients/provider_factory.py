"""
AI 模型厂商工厂 (支持 LLM / 生图 / 生视频 厂商插件化切换与真实 API 调用 / 高保真 Mock 回退)

技术栈与官方文档参考:
- 阿里百炼 / 通义千问 Qwen (LLM & Text Embedding): https://help.aliyun.com/zh/model-studio/developer-reference/use-qwen-by-calling-api
- 阿里百炼 / Qwen Image 3.0 Pro: https://help.aliyun.com/zh/model-studio/developer-reference/multimodal-generation
- 阿里百炼 / Wan 3.0 Video: https://help.aliyun.com/zh/model-studio/developer-reference/video-generation
"""

import asyncio
import logging
import math
import time
from typing import Any, ClassVar, Dict, List, Optional

import httpx

from app.clients.wan_video import VideoProviderError, WanVideoTransport
from app.conf.config import settings
from app.core.provider_context import (
    SERVICE_NAMES,
    ProviderServiceName,
    active_providers,
)
from app.core.task_execution import guard_model_request

logger = logging.getLogger("provider_factory")


class ProviderCallError(RuntimeError):
    """Sanitized provider failure; never include request credentials or response bodies."""


class ProviderDiagnosticError(ProviderCallError):
    """A locally constructed diagnostic safe to display to users."""


class SiliconFlowCallError(ProviderDiagnosticError):
    """A SiliconFlow diagnostic safe to display in the task and model settings."""


class DashScopeCallError(ProviderDiagnosticError):
    @classmethod
    def rejected(cls, response: httpx.Response, operation: str) -> "DashScopeCallError":
        try:
            data = response.json()
            code = data.get("code") if isinstance(data, dict) else None
        except ValueError:
            code = None
        hints = {
            "Endpoint.AccessDenied": "当前 API Key 无法使用配置的业务空间端点，请核对端点与 Key 所属空间。",
            "Workspace.AccessDenied": "请核对 API Key 所属业务空间和访问权限。",
            "Model.AccessDenied": "请在百炼授权当前业务空间及 API Key 调用该模型。",
            "AccessDenied.Unpurchased": "请确认百炼服务及该模型已开通。",
            "AllocationQuota.FreeTierOnly": "请检查免费额度和用完即停设置。",
            "Arrearage": "请检查百炼账户余额和欠费状态。",
            "InvalidApiKey": "请核对 API Key 及接口地域。",
        }
        status = response.status_code
        hint = hints.get(code) if isinstance(code, str) else None
        if not hint:
            hint = {
                400: "请核对模型和请求参数。",
                401: "请核对 API Key 及接口地域。",
                403: "请核对该模型的调用权限和账户额度。",
                429: "模型触发限流，请稍后重试。",
            }.get(status, "请检查百炼服务状态。")
        return cls(f"百炼{operation}请求失败（HTTP {status}）。{hint}")


class EmbeddingAccessError(ProviderDiagnosticError):
    """A rejected embedding request with a safe diagnostic for the workspace."""

    def __init__(self, response: httpx.Response, service: ProviderServiceName = "dashscope") -> None:
        try:
            payload = response.json()
            code = payload.get("code") if isinstance(payload, dict) else None
        except ValueError:
            code = None
        hints = {
            "Model.AccessDenied": "请在百炼为当前业务空间和 API Key 授予该向量模型的调用权限。",
            "AccessDenied.Unpurchased": "请确认百炼服务与该向量模型已开通。",
            "AllocationQuota.FreeTierOnly": "请检查该模型的免费额度和用完即停设置。",
        }
        default = "请核对 API Key 的地域、向量模型权限及账户额度。"
        hint = hints.get(code, default) if service == "dashscope" and isinstance(code, str) else default
        label = SERVICE_NAMES[service]
        super().__init__(f"{label}向量模型访问被拒绝（HTTP {response.status_code}）。{hint}")


def ensure_mock_allowed() -> None:
    if settings.is_production or not settings.ALLOW_MOCK_ASSETS:
        raise ProviderCallError("模型调用失败或未配置凭据；当前环境禁止模拟回退")

# ──────────────────────────────────────────────────────────────────────────────
# 1. 通义千问 (Qwen) LLM & Embedding 客户端
# ──────────────────────────────────────────────────────────────────────────────
class QwenLLMClient:
    """OpenAI-compatible chat with provider-specific embedding requests."""

    BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    EMBEDDING_URL = "https://dashscope.aliyuncs.com/api/v1/services/embeddings/text-embedding/text-embedding"
    SILICONFLOW_BASE_URL = "https://api.siliconflow.cn/v1"
    ENDPOINTS: ClassVar[dict[str, str]] = {
        "siliconflow": SILICONFLOW_BASE_URL,
        "openai": "https://api.openai.com/v1",
        "zhipu": "https://open.bigmodel.cn/api/paas/v4",
        "dashscope": BASE_URL,
    }
    FLASH_MODEL = "qwen3.8-flash"

    def __init__(
        self, api_key: str | None = None, model: str | None = None, embedding_model: str | None = None,
        *, service: ProviderServiceName = "dashscope",
    ) -> None:
        self.service = service
        self.api_key = settings.DASHSCOPE_API_KEY if api_key is None and service == "dashscope" else api_key or ""
        self.model = model
        self.embedding_model = embedding_model

    @property
    def supports_json_schema(self) -> bool:
        return self.service == "dashscope" and self.model == self.FLASH_MODEL

    async def chat_completion(
        self,
        messages: List[Dict[str, str]],
        model: str = "qwen-plus",
        temperature: float = 0.7,
        max_tokens: int = 2048,
        response_format: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """发起千问大语言模型调用；若无 API Key 则自动进入高保真 Mock 模式"""
        await guard_model_request()
        start_time = time.time()
        model = self.model or model
        compatible = self.service != "dashscope"
        label = SERVICE_NAMES[self.service]
        failure = SiliconFlowCallError if self.service == "siliconflow" else ProviderDiagnosticError

        if not self.api_key or self.api_key.strip() == "":
            if compatible:
                raise failure(f"请配置{label} API Key。")
            return self._mock_chat_completion(messages, model)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "messages": [{**m, "role": "user" if m["role"] == "human" else m["role"]} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format:
            payload["response_format"] = response_format
        dashscope_flash = not compatible and model == self.FLASH_MODEL
        if dashscope_flash or (
            self.service == "siliconflow" and model.startswith(("Qwen/Qwen3.5-", "Qwen/Qwen3-"))
        ):
            payload["enable_thinking"] = False
        base = self.ENDPOINTS[self.service]
        read_seconds = 120.0 if dashscope_flash else 60.0

        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, read=read_seconds)) as client:
                resp = await client.post(
                    f"{base}/chat/completions",
                    headers=headers,
                    json=payload,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    elapsed_ms = int((time.time() - start_time) * 1000)
                    content = data["choices"][0]["message"]["content"]
                    if not isinstance(content, str) or not content.strip():
                        if compatible:
                            raise failure(f"{label}未返回有效文本。")
                        raise DashScopeCallError("百炼文本模型未返回有效内容。")
                    usage = data.get("usage") or {}
                    prompt_tokens = usage.get("prompt_tokens", 0 if compatible else 100)
                    completion_tokens = usage.get("completion_tokens", 0 if compatible else 300)
                    return {
                        "content": content,
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "cost": 0.0 if compatible else prompt_tokens * 0.000004 + completion_tokens * 0.000012,
                        "elapsed_ms": elapsed_ms,
                        "model": model,
                        "is_mock": 0,
                    }
                logger.warning("Chat API failed (%s, HTTP %s)", self.service, resp.status_code)
                if compatible:
                    raise failure(f"{label}文本请求失败（HTTP {resp.status_code}）。请核对模型、API Key 和账户额度。")
                raise DashScopeCallError.rejected(resp, "文本")
        except httpx.ReadTimeout:
            provider = SERVICE_NAMES[self.service]
            error_type = failure if compatible else DashScopeCallError
            logger.warning("Chat read timed out (%s, %.0fs)", self.service, read_seconds)
            raise error_type(f"等待{provider}文本模型响应超时（{read_seconds:.0f} 秒），请稍后重试。") from None
        except ProviderCallError:
            raise
        except (httpx.RequestError, ValueError, TypeError, KeyError, IndexError) as e:
            logger.error("Chat API failed (%s, %s)", self.service, type(e).__name__)
            if compatible:
                raise failure(f"{label}文本服务暂不可用，请稍后重试。") from None
            raise DashScopeCallError("百炼文本服务暂不可用或响应无效，请稍后重试。") from None

    async def get_embedding(self, text: str, model: str = "text-embedding-v4") -> List[float]:
        """Return a finite 1024-dimensional vector for the configured model."""
        await guard_model_request()
        model = self.embedding_model or model
        compatible = self.service != "dashscope"
        label = SERVICE_NAMES[self.service]
        failure = SiliconFlowCallError if self.service == "siliconflow" else ProviderDiagnosticError
        if not self.api_key or self.api_key.strip() == "":
            # 伪归一化向量 (1024 维)
            if compatible:
                raise failure(f"请配置{label} API Key。")
            ensure_mock_allowed()
            return [0.03125] * 1024

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if compatible:
            url = self.ENDPOINTS[self.service] + "/embeddings"
            payload = {"model": model, "input": text}
            if self.service in ("openai", "zhipu"):
                payload["dimensions"] = 1024
        else:
            url = self.EMBEDDING_URL
            payload = {"model": model, "input": {"texts": [text]}, "parameters": {"dimension": 1024}}
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    url,
                    headers=headers,
                    json=payload,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    vector = data["data"][0]["embedding"] if compatible else data["output"]["embeddings"][0]["embedding"]
                    if not isinstance(vector, list) or len(vector) != 1024 or not all(type(v) in (int, float) and math.isfinite(v) for v in vector):
                        if compatible:
                            raise failure(f"{label}向量模型需返回有效的 1024 维向量，请核对模型 ID。")
                        raise ProviderCallError("Invalid embedding dimension or value")
                    return vector
                else:
                    logger.warning("Embedding API failed (HTTP %s)", resp.status_code)
                    if resp.status_code in (401, 403):
                        raise EmbeddingAccessError(resp, self.service)
                    if compatible:
                        raise failure(f"{label}向量请求失败（HTTP {resp.status_code}）。请核对模型和账户额度。")
                    raise DashScopeCallError.rejected(resp, "向量")
        except ProviderDiagnosticError:
            raise
        except (httpx.RequestError, ValueError, TypeError, KeyError, IndexError, ProviderCallError) as e:
            logger.warning("Embedding API failed (%s)", type(e).__name__)
        if compatible:
            raise failure(f"{label}向量服务暂不可用，请稍后重试。")
        raise DashScopeCallError("百炼向量服务暂不可用或返回维度错误，请核对向量模型。")

    def _mock_chat_completion(self, messages: List[Dict[str, str]], model: str) -> Dict[str, Any]:
        """针对电商多智能体业务构建的高拟真 Mock 文本"""
        ensure_mock_allowed()
        last_msg = messages[-1]["content"] if messages else ""
        
        if "需求分析" in last_msg or "analyzer" in last_msg.lower():
            mock_text = (
                "【目标受众定位】25-45岁热爱轻量化户外探险与露营的精致生活人群。\n"
                "【核心卖点提炼】\n"
                "1. 航天级 7075 铝合金骨架，仅重 1.1kg，轻量化携带无负担。\n"
                "2. 600D 加厚抗撕裂牛津布，高弹透气人体工学承重达 150kg。\n"
                "3. 3 秒快速折叠收纳系统，紧凑体积随意塞入后备箱与背包。\n"
                "【多语种关键词】Ultralight Camping Chair, Portable Folding Chair, Ergonomic Outdoor Seating, Backpacking Stool."
            )
        elif "文案" in last_msg or "copy" in last_msg.lower() or "planner" in last_msg.lower():
            mock_text = (
                "TITLE: Ultralight Aviation Aluminum Folding Camping Chair - 3s Quick Setup, 330lbs Heavy Duty\n\n"
                "BULLETS:\n"
                "- [FEATHERLIGHT YET ROCK-SOLID] Crafted from aerospace-grade 7075 aluminum alloy, weighing just 2.4 lbs while easily supporting up to 330 lbs.\n"
                "- [3-SECOND RAPID DEPLOYMENT] Patented elastic cord pole structure enables intuitive 3-second setup and teardown anywhere.\n"
                "- [ERGONOMIC COMFORT] Deep bucket seat with breathable dual-side mesh keeps you cool and relieves spinal pressure during long outdoor gatherings.\n"
                "- [COMPACT PACKABILITY] Packs down to a neat 13.8 x 4.7 inches cylindrical carry bag, ideal for trekking, angling, and beach weekends.\n"
                "- [WEATHER-READY DURABILITY] Water-resistant 600D ripstop fabric resists abrasions, UV rays, and heavy outdoor wear.\n\n"
                "DESCRIPTION: Rediscover the backcountry without the heavy load. The Ultralight Aviation Aluminum Folding Chair combines peak engineering with effortless comfort."
            )
        elif "分镜" in last_msg or "storyboard" in last_msg.lower() or "designer" in last_msg.lower():
            mock_text = (
                "分镜规划方案（5镜头 15秒海外带货短视频）：\n"
                "Shot 1 (0-3s): [Hook] 主播在崎岖山顶单手从背包抽出椅子，3秒甩开成型，特写金属扣咬合声。\n"
                "Shot 2 (3-6s): [Pain Point] 对比传统笨重老旧折叠椅的狼狈，凸显 1.1kg 羽量化轻巧。\n"
                "Shot 3 (6-9s): [Demo] 健壮成年人猛烈坐下，微距展现 7075 铝合金骨架与加厚牛津布稳固无晃动。\n"
                "Shot 4 (9-12s): [Lifestyle] 森林日落与溪流营地，主人公端咖啡惬意斜倚，展现人体工学包裹感。\n"
                "Shot 5 (12-15s): [CTA] 3秒收纳塞入背包，弹出独立站特惠倒计时与折扣标牌。"
            )
        elif "审核" in last_msg or "compliance" in last_msg.lower() or "reviewer" in last_msg.lower():
            mock_text = (
                "{\n"
                '  "score": 96.5,\n'
                '  "passed": 1,\n'
                '  "dimensions": {"brand_consistency": 98.0, "platform_compliance": 95.0, "readability": 97.0, "legal_safety": 96.0},\n'
                '  "violations": [],\n'
                '  "suggestions": ["文案整体合规严谨，未出现‘世界第一’等绝对化违禁词", "建议主图添加 330lbs 承重图标以提高转化率"]\n'
                "}"
            )
        else:
            mock_text = f"基于智能体电商生成模型，已成功处理上下文输入并生成高质量营销内容。模型: {model}"

        return {
            "content": mock_text,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cost": 0.0,
            "elapsed_ms": 320,
            "model": f"{model}-mock",
            "is_mock": 1,
        }


# ──────────────────────────────────────────────────────────────────────────────
# 2. Qwen Image 3.0 Pro 生图客户端
# ──────────────────────────────────────────────────────────────────────────────
class WanxImageClient:
    """通义万相 / Qwen Image 3.0 Pro 生图客户端"""

    SUBMIT_URL = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"

    # 高清商品展示样本图 (Unsplash 高清商业级正版素材)
    DEMO_PRODUCT_IMAGES = [
        "https://images.unsplash.com/photo-1510312305653-8ed496efae75?w=1200&q=80",
        "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=1200&q=80",
        "https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=1200&q=80",
        "https://images.unsplash.com/photo-1542291026-7eec264c27ff?w=1200&q=80",
    ]

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = (settings.WANX_API_KEY or settings.DASHSCOPE_API_KEY) if api_key is None else api_key
        self.model = model

    async def generate_images(
        self,
        prompt: str,
        n: int = 1,
        size: str = "1024*1024",
        model: str = "qwen-image-3.0-pro",
    ) -> Dict[str, Any]:
        """同步返回结果文生图任务；无 Key 时自动切换高清商品级 Mock"""
        await guard_model_request()
        start_time = time.time()
        model = self.model or model

        if not self.api_key or self.api_key.strip() == "":
            logger.info("未检测到 API_KEY，启用 Qwen Image 高保真 Mock 生图模式")
            return self._mock_generate_images(prompt, n, size, model)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "input": {
                "messages": [
                    {
                        "role": "user",
                        "content": [{"text": prompt}]
                    }
                ]
            },
            "parameters": {"prompt_extend": True, "n": n, "size": size}
        }

        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, read=180.0)) as client:
                resp = await client.post(self.SUBMIT_URL, headers=headers, json=payload)
        except httpx.ReadTimeout:
            raise DashScopeCallError("等待百炼生图响应超时（180 秒），请先核对厂商任务和费用。") from None
        except httpx.RequestError:
            raise DashScopeCallError("百炼生图连接中断，请先核对厂商任务和费用。") from None
        if resp.status_code != 200:
            raise DashScopeCallError.rejected(resp, "生图")

        try:
            data = resp.json()
            urls = []
            for choice in data["output"]["choices"]:
                for item in choice["message"]["content"]:
                    url = item.get("image") if isinstance(item, dict) else None
                    if isinstance(url, str) and url.startswith("https://"):
                        urls.append(url)
        except (ValueError, KeyError, TypeError):
            raise DashScopeCallError("百炼生图响应格式无效，请检查厂商任务记录。") from None
        if len(urls) != n:
            raise DashScopeCallError("百炼生图返回的素材数量与请求不符，请检查厂商任务记录。")
        return {
            "urls": urls,
            "task_id": data.get("request_id", ""),
            "elapsed_ms": int((time.time() - start_time) * 1000),
            "cost": 0.08 * len(urls),
            "is_mock": 0,
            "model": model,
        }

    def _mock_generate_images(self, prompt: str, n: int, size: str, model: str) -> Dict[str, Any]:
        """返回高质量电商商品图片链接与详细元数据"""
        ensure_mock_allowed()
        selected_urls = []
        for i in range(n):
            url = self.DEMO_PRODUCT_IMAGES[i % len(self.DEMO_PRODUCT_IMAGES)]
            selected_urls.append(url)

        return {
            "urls": selected_urls,
            "task_id": f"mock_wanx_{int(time.time()*1000)}",
            "elapsed_ms": 650,
            "cost": 0.0,
            "is_mock": 1,
            "model": f"{model}-mock",
        }


# ──────────────────────────────────────────────────────────────────────────────
# 3. 万相 Wan 3.0 Video 生视频客户端
# ──────────────────────────────────────────────────────────────────────────────
class KlingVideoClient(WanVideoTransport):
    """通义万相 Wan 3.0 Video 生视频客户端"""

    SUBMIT_URL = "https://dashscope.aliyuncs.com/api/v1/services/aigc/video-generation/video-synthesis"
    TASK_URL = "https://dashscope.aliyuncs.com/api/v1/tasks/{task_id}"

    # 高清产品动态视频样本 (电商带货场景演示流)
    DEMO_PRODUCT_VIDEOS = [
        "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerBlazes.mp4",
        "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerEscapes.mp4",
        "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerFun.mp4",
    ]

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None, api_base: Optional[str] = None):
        super().__init__(settings.DASHSCOPE_API_KEY if api_key is None else api_key, model, api_base)

    async def generate_video(
        self, prompt: str, duration: int = 5, aspect_ratio: str = "16:9",
        model: str = "wan3.0-video", image_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Compatibility helper; task executions use the durable submission/query service."""
        await guard_model_request()
        if not self.api_key:
            return self._mock_generate_video(prompt, duration, aspect_ratio, self.model or model)
        try:
            submitted = await self.submit_video(prompt, duration, aspect_ratio, model, image_url)
            for _ in range(60):
                result = await self.query_video(submitted["task_id"])
                if result["task_status"] == "SUCCEEDED":
                    return {**result, "duration": duration, "aspect_ratio": aspect_ratio}
                if result["task_status"] not in ("PENDING", "RUNNING"):
                    raise VideoProviderError("远端视频任务未成功，请检查厂商任务记录。")
                await asyncio.sleep(5)
            raise VideoProviderError("视频查询等待超时；远端任务可能仍在生成，未重新提交。")
        except VideoProviderError as error:
            raise ProviderCallError(str(error)) from None

    def _mock_generate_video(self, prompt: str, duration: int, aspect_ratio: str, model: str) -> Dict[str, Any]:
        """返回高质量演示视频链接与分镜元数据"""
        ensure_mock_allowed()
        video_url = self.DEMO_PRODUCT_VIDEOS[0]
        return {
            "video_url": video_url,
            "task_id": f"mock_wan3_video_{int(time.time()*1000)}",
            "duration": duration,
            "aspect_ratio": aspect_ratio,
            "elapsed_ms": 1200,
            "cost": 0.0,
            "is_mock": 1,
            "model": f"{model}-mock",
        }


# ──────────────────────────────────────────────────────────────────────────────
# 4. 统一门面工厂 ProviderFactory
# ──────────────────────────────────────────────────────────────────────────────
class ProviderFactory:
    """提供统一的单例或实例模型客户端访问入口"""

    @staticmethod
    def get_llm_client(provider_type: str = "qwen") -> QwenLLMClient:
        runtime = active_providers.get()
        binding = runtime.get("llm") if runtime else None
        if binding:
            return QwenLLMClient(binding.api_key, binding.model, binding.embedding_model, service=binding.service)
        if runtime and runtime.tenant_id != settings.ENV_PROVIDER_TENANT_ID:
            return QwenLLMClient(api_key="")
        return QwenLLMClient()

    @staticmethod
    def get_image_client(provider_type: str = "wanx") -> WanxImageClient:
        runtime = active_providers.get()
        binding = runtime.get("image") if runtime else None
        if binding:
            return WanxImageClient(binding.api_key, binding.model)
        if runtime and runtime.tenant_id != settings.ENV_PROVIDER_TENANT_ID:
            return WanxImageClient(api_key="")
        return WanxImageClient()

    @staticmethod
    def get_video_client(provider_type: str = "kling") -> KlingVideoClient:
        runtime = active_providers.get()
        binding = runtime.get("video") if runtime else None
        if binding:
            return KlingVideoClient(binding.api_key, binding.model, binding.api_base)
        if runtime and runtime.tenant_id != settings.ENV_PROVIDER_TENANT_ID:
            return KlingVideoClient(api_key="")
        return KlingVideoClient()
