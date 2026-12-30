"""Company membership, expiring invitations and product responsibility."""

import asyncio
import hashlib
import secrets
from datetime import timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_password_hash
from app.models import OperationLog, Sku, Tenant, User
from app.models.base import generate_uuid32, utc_now
from app.models.tenant import PLATFORM_ID


def record(db: AsyncSession, actor: dict, action: str, target: User | Sku, **details: Any) -> None:
    db.add(OperationLog(
        tenant_id=actor["tenant_id"], user_id=actor["user_id"], user_name=actor["name"],
        action=action, target_type="sku" if isinstance(target, Sku) else "member",
        target_id=target.id, detail=details, created_by=actor["user_id"],
    ))


async def lock_company(db: AsyncSession, tenant_id: str) -> None:
    company = await db.scalar(select(Tenant.id).where(
        Tenant.id == tenant_id, Tenant.is_deleted == 0, Tenant.status == "active",
    ).with_for_update())
    if not company:
        raise HTTPException(403, "工作空间不可用")


async def commit_account(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "该邮箱已关联工作空间或已有邀请，请登录或联系管理员。") from None


async def release_expired_invitation(db: AsyncSession, email: str) -> None:
    """Only release expired, never activated invitations under the global email constraint."""
    await db.execute(update(User).where(
        func.lower(func.btrim(User.email)) == email, User.is_deleted == 0,
        User.tenant_id != PLATFORM_ID, User.role == "operator", User.status == "invited",
        User.invite_expires_at <= utc_now(),
    ).values(is_deleted=1, invite_digest=None, invite_expires_at=None))


async def create_company(db: AsyncSession, company: str, name: str, email: str, password: str) -> None:
    tenant_id, user_id = generate_uuid32(), generate_uuid32()
    password_hash = await asyncio.to_thread(get_password_hash, password)
    await release_expired_invitation(db, email)
    db.add(Tenant(id=tenant_id, name=company))
    db.add(User(id=user_id, name=name, email=email, tenant_id=tenant_id, role="admin",
                password=password_hash, created_by=user_id))
    await commit_account(db)


def issue_invitation(user: User) -> dict:
    code = secrets.token_urlsafe(24)
    user.invite_digest = hashlib.sha256(code.encode()).hexdigest()
    user.invite_expires_at = utc_now() + timedelta(hours=48)
    return {"code": code, "expires_at": user.invite_expires_at.isoformat()}


async def invite(db: AsyncSession, actor: dict, email: str, name: str) -> dict:
    await lock_company(db, actor["tenant_id"])
    await release_expired_invitation(db, email)
    member = User(id=generate_uuid32(), tenant_id=actor["tenant_id"], name=name, email=email,
                  role="operator", status="invited", password="", created_by=actor["user_id"])
    result = issue_invitation(member)
    db.add(member)
    record(db, actor, "邀请成员", member, name=name)
    await commit_account(db)
    return result


async def activate(db: AsyncSession, email: str, code: str, password: str) -> None:
    eligible = (
        func.lower(func.btrim(User.email)) == email, User.is_deleted == 0, User.status == "invited",
        User.role == "operator", User.tenant_id != PLATFORM_ID,
        User.invite_digest == hashlib.sha256(code.encode()).hexdigest(),
    )
    # Same lock order as member management. Recheck expiry and digest after locking.
    company = await db.scalar(select(Tenant.id).join(User, Tenant.id == User.tenant_id).where(
        *eligible, User.invite_expires_at > utc_now(), Tenant.is_deleted == 0, Tenant.status == "active",
    ).with_for_update(of=Tenant, read=True))
    member = await db.scalar(select(User).where(
        *eligible, User.tenant_id == company, User.invite_expires_at > utc_now(),
    ).with_for_update()) if company else None
    if member is None:
        raise HTTPException(400, "邮箱与邀请码不匹配，或邀请已失效。请联系企业管理员。")
    member.password = await asyncio.to_thread(get_password_hash, password)
    member.status, member.invite_digest, member.invite_expires_at = "active", None, None
    record(db, {"tenant_id": member.tenant_id, "user_id": member.id, "name": member.name},
           "加入工作空间", member)
    await db.commit()


async def members(db: AsyncSession, actor: dict) -> list[dict]:
    company = actor["tenant_id"]
    count = select(func.count(Sku.id)).where(
        Sku.tenant_id == company, Sku.is_deleted == 0,
        Sku.assignee_ids.op("?")(User.id),
    ).correlate(User).scalar_subquery()
    query = select(User, count).where(User.tenant_id == company, User.is_deleted == 0)
    admin = actor["role"] == "admin"
    if not admin:
        query = query.where(User.status == "active")
    rows = await db.execute(query.order_by(User.role, User.create_time, User.id))
    return [{
        "id": member.id, "name": member.name, "role": member.role,
        "status": member.status, "products": product_count,
        **({"email": member.email, "expires_at": member.invite_expires_at} if admin else {}),
    } for member, product_count in rows]


async def change_member(
    db: AsyncSession, actor: dict, member_id: str, action: str, successor_id: str | None,
) -> dict:
    company = actor["tenant_id"]
    await lock_company(db, company)
    member = await db.scalar(select(User).where(
        User.id == member_id, User.tenant_id == company, User.is_deleted == 0,
    ).with_for_update())
    if not member:
        raise HTTPException(404, "成员不存在")
    if member.id == actor["user_id"] or member.role == "admin":
        raise HTTPException(403, "不能通过成员管理停用管理员或自己的账号")
    expected = {"renew": "invited", "revoke": "invited", "disable": "active", "enable": "disabled"}
    if member.status != expected[action]:
        raise HTTPException(409, "成员状态已变化，请刷新后重试")
    result = {}
    if action == "renew":
        result = issue_invitation(member)
    elif action == "revoke":
        member.is_deleted = 1
        member.invite_digest, member.invite_expires_at = None, None
    elif action == "disable":
        products = list(await db.scalars(select(Sku).where(
            Sku.tenant_id == company, Sku.is_deleted == 0, Sku.assignee_ids.contains([member.id]),
        ).order_by(Sku.id).with_for_update()))
        if products:
            if not successor_id or successor_id == member.id:
                raise HTTPException(409, "请指定一位在职成员接手该成员的商品。")
            await validate_assignees(db, company, [successor_id])
            for product in products:
                remaining = [uid for uid in product.assignee_ids if uid != member.id]
                assign(db, actor, product, list(dict.fromkeys([*remaining, successor_id])))
        result = {"transferred": len(products)}
        member.status = "disabled"
        member.session_version += 1
    else:
        member.status = "active"
    member.updated_by = actor["user_id"]
    label = {"disable": "停用成员", "enable": "启用成员", "revoke": "撤回邀请", "renew": "重新邀请"}
    record(db, actor, label[action], member, name=member.name, transferred=result.get("transferred", 0))
    await db.commit()
    return result


async def validate_assignees(db: AsyncSession, tenant_id: str, ids: list[str]) -> None:
    active = set(await db.scalars(select(User.id).where(
        User.id.in_(ids), User.tenant_id == tenant_id, User.status == "active", User.is_deleted == 0,
    )))
    if not active or len(active) != len(ids):
        raise HTTPException(422, "请至少选择一位本企业在职成员，不能重复选择。")


def assign(db: AsyncSession, actor: dict, sku: Sku, ids: list[str]) -> None:
    record(db, actor, "变更商品负责人", sku, code=sku.code, previous=sku.assignee_ids, current=ids)
    sku.assignee_ids, sku.updated_by = ids, actor["user_id"]


async def change_assignees(
    db: AsyncSession, actor: dict, sku_id: str, ids: list[str], previous: list[str],
) -> None:
    company = actor["tenant_id"]
    await lock_company(db, company)
    sku = await db.scalar(select(Sku).where(
        Sku.tenant_id == company, Sku.id == sku_id, Sku.is_deleted == 0,
    ).with_for_update())
    if sku is None:
        raise HTTPException(404, "商品不存在")
    if set(sku.assignee_ids) != set(previous):
        raise HTTPException(409, "负责人已变化，请刷新商品列表后再分配。")
    await validate_assignees(db, company, ids)
    assign(db, actor, sku, ids)
    await db.commit()
