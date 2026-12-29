"""Workspaces are selected by verified identity. Only registration creates a company."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import (
    BaseModel,
    ConfigDict,
    SecretStr,
    StringConstraints,
    field_validator,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.conf.config import settings
from app.core.deps import get_current_user_and_tenant, get_db, require_admin
from app.services import workspace

router = APIRouter(prefix="/workspace", tags=["企业工作空间"])
DB = Annotated[AsyncSession, Depends(get_db)]
Admin = Annotated[dict, Depends(require_admin)]
Member = Annotated[dict, Depends(get_current_user_and_tenant)]
Name = Annotated[str, StringConstraints(min_length=1, max_length=64, strip_whitespace=True)]
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=32)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Email(Request):
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=128,
                                            pattern=r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")]


class Invitation(Email):
    name: Name


class Credentials(Email):
    password: SecretStr

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if len(raw.strip()) < 12 or len(raw.encode()) > 72:
            raise ValueError("密码请使用至少 12 个字符，且不超过 72 字节")
        return value


class Registration(Credentials):
    name: Name
    company: Annotated[str, StringConstraints(min_length=1, max_length=128, strip_whitespace=True)]


class Activation(Credentials):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class MemberChange(Request):
    action: Literal["disable", "enable", "renew", "revoke"]
    successor_id: Identifier | None = None


@router.get("/registration")
async def registration_config() -> dict:
    return {"code": 200, "data": {"enabled": settings.workspace_registration_enabled}}


@router.post("/register")
async def register(req: Registration, db: DB) -> dict:
    if not settings.workspace_registration_enabled:
        raise HTTPException(403, "当前未开放企业自助注册")
    await workspace.create_company(db, req.company, req.name, req.email, req.password.get_secret_value())
    return {"code": 200, "data": None, "message": "企业工作空间已创建"}


@router.post("/activate")
async def accept_invite(req: Activation, db: DB) -> dict:
    await workspace.activate(db, req.email, req.code, req.password.get_secret_value())
    return {"code": 200, "data": None, "message": "已加入企业工作空间"}


@router.get("/members")
async def list_members(db: DB, actor: Member) -> dict:
    return {"code": 200, "data": {"items": await workspace.members(db, actor)}}


@router.post("/members")
async def invite_member(req: Invitation, db: DB, actor: Admin) -> dict:
    data = await workspace.invite(db, actor, req.email, req.name)
    return {"code": 200, "data": data, "message": "请将一次性邀请码发送给本人"}


@router.patch("/members/{member_id}")
async def update_member(member_id: str, req: MemberChange, db: DB, actor: Admin) -> dict:
    data = await workspace.change_member(db, actor, member_id, req.action, req.successor_id)
    return {"code": 200, "data": data, "message": "成员状态已更新"}
