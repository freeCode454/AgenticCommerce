"""A revision executes exactly one generation node, then a fresh review."""

from app.agent.graph import observed_node
from app.agent.nodes.creative_planner import creative_planner_node
from app.agent.nodes.image_generator import image_generator_node
from app.agent.nodes.quality_reviewer import quality_reviewer_node
from app.agent.nodes.video_generator import video_generator_node
from app.services.task_revision import revision_node


async def run_revision(state: dict) -> dict:
    name = revision_node(state["config"]["revision"]["target"])
    node = {
        "creative_planner": creative_planner_node,
        "image_generator": image_generator_node,
        "video_generator": video_generator_node,
    }[name]
    resume = state.get("resume_node")
    if resume and (name != "video_generator" or resume not in (name, "quality_reviewer")):
        raise ValueError("Unexpected revision recovery boundary")
    state = {**state, "max_retries": 0}
    if resume != "quality_reviewer":
        state.update(await observed_node(name, node)(state))
    return await observed_node("quality_reviewer", quality_reviewer_node)(state)
