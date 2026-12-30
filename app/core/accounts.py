"""Shared rules for new identities. Existing users can still log in with their original email."""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, SecretStr, StringConstraints, field_validator


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Email(Request):
    email: Annotated[str, StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=128,
        pattern=r"^[a-zA-Z0-9.!#$%&'*+/=?^_\x60{|}~-]+@[a-zA-Z0-9-]+(\.[a-zA-Z0-9-]+)+$",
    )]

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        local, domain = value.split("@")
        if (len(local) > 64 or local.startswith(".") or local.endswith(".") or ".." in local
                or any(part.startswith("-") or part.endswith("-") or len(part) > 63 for part in domain.split("."))):
            raise ValueError("请填写有效的邮箱地址")
        return value


class Credentials(Email):
    password: SecretStr

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if len(raw.strip()) < 12 or len(raw.encode()) > 72:
            raise ValueError("密码请使用至少 12 个字符，且不超过 72 字节")
        return value
