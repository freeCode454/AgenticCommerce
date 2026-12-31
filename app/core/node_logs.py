"""Small, explicit workflow inputs and safe values for user-visible execution logs."""
import json
import re
from typing import Any

from app.core.provider_context import SERVICE_NAMES, active_providers

_PRIVATE_FIELD = re.compile(
    r"(?i)(?:api[_-]?key|access[_-]?key|secret|password|authorization|credential|cookie|"
    r"private[_-]?key|signature|(?:^|[_-])(?:token|token_enc)$|(?:access|refresh|auth|bearer)[_-]?token|"
    r"provider_snapshot|invite_digest|invite_code)"
)
_LINK = re.compile(r"""https?://[^\s<>"'\\]+""", re.I)
_INLINE_CREDENTIAL = re.compile(
    r"(?i)\b(?:bearer\s+[a-z0-9._~+/=-]+|sk-[a-z0-9_-]{12,}|"
    r"(?:api[_-]?key|access[_-]?token|password|secret[_-]?key)\s*[:=]\s*[\w.+/=-]+)"
)
_HIDDEN = "[已隐藏]"


def _safe_link(match: re.Match[str]) -> str:
    link = match.group()
    path = link.partition("?")[0].partition("#")[0]
    if "@" in path.partition("://")[2].partition("/")[0]:
        return _HIDDEN
    return path if path == link else path + "?[参数已隐藏]"


def log_value(value: Any, depth: int = 0) -> Any:
    """Sanitize at write and read time, including older records and JSON embedded in messages."""
    if depth > 24:
        return "[层级过深]"
    if isinstance(value, dict):
        return {
            str(key): _HIDDEN if _PRIVATE_FIELD.search(str(key)) else log_value(item, depth + 1)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [log_value(item, depth + 1) for item in value]
    if not isinstance(value, str):
        return value
    if value.lstrip().startswith(("{", "[")):
        try:
            parsed = json.loads(value)
        except (ValueError, RecursionError):
            pass
        else:
            return json.dumps(log_value(parsed, depth + 1), ensure_ascii=False)
    return _INLINE_CREDENTIAL.sub(_HIDDEN, _LINK.sub(_safe_link, value))


def model_metadata(node: str, tenant_id: str, model: str | None = None) -> dict[str, str]:
    """Keep public model identification only, never the provider binding or endpoint."""
    if node == "orchestrator":
        return {}
    result = {"model": model} if isinstance(model, str) and model else {}
    snapshot = active_providers.get()
    if snapshot and snapshot.tenant_id == tenant_id:
        kind = {"image_generator": "image", "video_generator": "video"}.get(node, "llm")
        if binding := snapshot.get(kind):
            result.setdefault("model", binding.model)
            result["service"] = SERVICE_NAMES.get(binding.service, binding.service)
    return result


def starting_input(node: str, state: dict) -> dict:
    """Capture the inputs available before an external request, even if the call later fails."""
    product = state.get("sku_data") or {}
    copy = state.get("creative_plan") or {}
    plan = state.get("generation_prompts") or {}
    images = state.get("generated_images") or []
    reviews = state.get("quality_reports") or []
    retry = state.get("retry_count", 0)
    inputs: dict[str, Any] = {"retry_count": retry}
    revision = (state.get("config") or {}).get("revision")
    if revision and node != "quality_reviewer":
        inputs.update(revision_target=revision["target"], revision_instruction=state.get("revision_instruction", ""))
    if state.get("resume_node") == node:
        inputs["resumed"] = True
    if node in {"orchestrator", "requirement_analyzer", "creative_planner", "visual_designer", "quality_reviewer"}:
        inputs["product_facts"] = {k: product[k] for k in (
            "name", "code", "category", "description", "specs",
        ) if k in product}
    if node == "orchestrator":
        inputs.update(sku_id=state.get("sku_id"), config=state.get("config", {}))
    if node in {"creative_planner", "visual_designer"}:
        inputs["requirement_analysis"] = (state.get("requirement_report") or {}).get("analysis_text")
        if retry and reviews:
            inputs["review_feedback"] = reviews[-1]
    if node in {"visual_designer", "quality_reviewer"}:
        inputs["copywriting"] = {k: copy[k] for k in ("title", "bullets", "description", "keywords") if k in copy}
    if node == "image_generator":
        keys = (revision["target"] + "_image",) if revision else ("main_image", "scene_image", "detail_image")
        inputs["prompts"] = {k: plan[k] for k in keys if k in plan}
    if node == "video_generator":
        inputs.update(prompt=plan.get("video_storyboard"), ref_image=bool(images and images[0].get("url")))
    if node == "quality_reviewer":
        inputs.update(image_count=len(images), video_ready=bool(state.get("generated_video")))
    return inputs
