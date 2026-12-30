"""Node traces expose this attempt's business data without configuration secrets."""
import json

from test_tenant_integration import (
    context as context,  # noqa: PLC0414
)

from app.core.node_logs import log_value, model_metadata, starting_input
from app.core.provider_context import ProviderBinding, ProviderSnapshot, active_providers
from app.models import TaskNodeRun


def test_inputs_are_explicit_and_reflect_all_seven_stages() -> None:
    state = {
        "sku_id": "sku", "config": {"platform": "amazon"},
        "sku_data": {"name": "Cup", "description": "Description", "other": "unrelated"},
        "requirement_report": {"analysis_text": "Outdoor"},
        "creative_plan": {"title": "Blue Cup", "raw_content": "unrelated"},
        "generation_prompts": {"main_image": "White", "scene_image": "Desk", "detail_image": "Rim",
                               "video_storyboard": "Show the rim"},
        "generated_images": [{"url": "https://example.test/one"}],
        "generated_video": {"url": "https://example.test/video"},
        "retry_count": 1, "quality_reports": [{"violations": ["missing facts"]}],
        "provider_snapshot_enc": {"secret": "unrelated"},
    }
    assert starting_input("orchestrator", state)["config"] == {"platform": "amazon"}
    assert starting_input("requirement_analyzer", state)["product_facts"]["name"] == "Cup"
    assert starting_input("creative_planner", state)["review_feedback"]["violations"] == ["missing facts"]
    assert starting_input("visual_designer", state)["copywriting"] == {"title": "Blue Cup"}
    assert len(starting_input("image_generator", state)["prompts"]) == 3
    assert starting_input("video_generator", state)["prompt"] == "Show the rim"
    review = starting_input("quality_reviewer", state)
    assert review["image_count"] == 1 and review["video_ready"] and "unrelated" not in json.dumps(review)


def test_log_metadata_is_scoped_and_redaction_is_repeatable() -> None:
    binding = ProviderBinding("internal", "demo-model", "sensitive", api_base="https://private.test")
    token = active_providers.set(ProviderSnapshot("company", (("llm", binding),)))
    try:
        assert model_metadata("creative_planner", "company") == {"model": "demo-model", "service": "阿里云百炼"}
        assert not model_metadata("orchestrator", "company")
        assert not model_metadata("creative_planner", "other")
    finally:
        active_providers.reset(token)
    data = {"content": json.dumps({"notes": "keep", "apiKey": "sensitive"}),
            "url": "https://example.test/media?signature=sensitive&expires=123",
            "error": "Bearer sensitive", "auth": [{"access_token": "sensitive"}],
            "completion_tokens": 0}
    cleaned = log_value(data)
    assert "sensitive" not in json.dumps(cleaned)
    assert json.loads(cleaned["content"])["notes"] == "keep"
    assert cleaned["completion_tokens"] == 0 and log_value(cleaned) == cleaned


async def test_node_list_uses_current_execution_and_redacts_legacy_rows(context: dict) -> None:
    db, client = context["session"], context["client"]
    old = {"task_id": context["task"], "node_name": "creative_planner", "status": "success"}
    db.add_all([
        TaskNodeRun(**old, tenant_id=context["tenant_a"], input_data={"api_key": "sensitive"},
                    prompt_record={"service": "供应商", "model": "test", "api_key_enc": "sensitive"},
                    output_data={"title": "Draft", "url": "https://example.test/a?auth=sensitive"}),
        TaskNodeRun(**old, tenant_id=context["tenant_b"], output_data={"title": "sensitive"}),
        TaskNodeRun(**old, tenant_id=context["tenant_a"], execution_id="old", output_data={"title": "sensitive"}),
    ])
    await db.flush()
    response = await client.get("/api/v1/tasks/" + context["task"] + "/nodes")
    assert response.status_code == 200
    assert "sensitive" not in response.text
    row, = response.json()["data"]["items"]
    assert row["model_info"] == {"service": "供应商", "model": "test"}
    assert row["output_data"]["title"] == "Draft"
