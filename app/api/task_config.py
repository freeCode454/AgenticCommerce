"""Bounded generation inputs shared by task and batch endpoints."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from app.core.channels import Channel


class TaskConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Literal["en"] = "en"
    platform: Channel = "amazon"
    media_type: Literal["both"] = "both"
    model_llm: Literal["qwen"] = "qwen"
    model_image: Literal["wanx"] = "wanx"
    model_video: Literal["kling"] = "kling"
    max_retries: int = Field(2, ge=0, le=2, strict=True)


RevisionTarget = Literal["copy", "title", "bullets", "description", "keywords", "main", "scene", "detail", "video"]


class RevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    target: RevisionTarget
    instruction: str = Field(default="", max_length=400, pattern=r"^[^\x00]*$")
    source_version: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirm_video_resubmission: bool = Field(default=False, strict=True)
