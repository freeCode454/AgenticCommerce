"""
FastAPI 依赖注入（租户上下文、当前用户、数据库会话）
"""

from typing import AsyncGenerator, Optional, Dict, Any
import jwt
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import decode_token
from app.conf.config import settings
from app.clients.postgres import AsyncSessionLocal
from sqlalchemy import select
from app.models.user import User
from app.models.tenant import PLATFORM_ID, PLATFORM_ROLE, Tenant

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """获取数据库异步会话"""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()

def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="请登录或重新登录",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def authenticate_token(
    token: str, db: AsyncSession, *, allow_platform: bool = False,
) -> Dict[str, Any]:
    """验证签名及当前用户/租户状态，以数据库中的角色为准。"""
    try:
        payload = decode_token(token)
    except (ValueError, TypeError, OverflowError, jwt.InvalidTokenError):
        raise unauthorized() from None
    user = (await db.execute(
        select(User).where(
            User.id == payload["user_id"], User.tenant_id == payload["tenant_id"],
            User.is_deleted == 0, User.status == "active",
        )
    )).scalar_one_or_none()
    tenant = (await db.execute(
        select(Tenant).where(
            Tenant.id == payload["tenant_id"], Tenant.is_deleted == 0,
            Tenant.status == "active",
        )
    )).scalar_one_or_none()
    if user is None or tenant is None or payload.get("session_version", 0) != user.session_version:
        raise unauthorized()
    if tenant.id == PLATFORM_ID or user.role == PLATFORM_ROLE:
        if tenant.id != PLATFORM_ID or user.role != PLATFORM_ROLE or tenant.plan != "platform":
            raise unauthorized()
        if not allow_platform:
            raise HTTPException(403, "平台账号不能访问企业业务数据")
    return {
        "user_id": user.id, "tenant_id": user.tenant_id, "name": user.name,
        "email": user.email, "role": user.role, "exp": payload["exp"], "type": "access",
        "tenant_name": tenant.name,
        "session_version": user.session_version,
        "environment_credentials": tenant.id != PLATFORM_ID and tenant.id == settings.ENV_PROVIDER_TENANT_ID,
    }


async def get_identity(
    authorization: Optional[str] = Header(None), db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    if not authorization:
        raise unauthorized()
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise unauthorized()
    return await authenticate_token(token.strip(), db, allow_platform=True)


async def get_current_user_and_tenant(user: dict = Depends(get_identity)) -> dict:
    if user["tenant_id"] == PLATFORM_ID:
        raise HTTPException(403, "平台账号不能访问企业业务数据")
    return user


async def require_platform_admin(user: dict = Depends(get_identity)) -> dict:
    if user["tenant_id"] != PLATFORM_ID or user["role"] != PLATFORM_ROLE:
        raise HTTPException(403, "此操作仅限平台超级管理员")
    return user


async def require_admin(user: dict = Depends(get_current_user_and_tenant)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="此操作需要管理员权限")
    return user
