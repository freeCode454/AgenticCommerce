"""Explicit, trusted provisioning only. Never promote or reset an existing account."""
import argparse
import asyncio
import sys
from getpass import getpass
from typing import Literal

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.postgres import AsyncSessionLocal, engine
from app.conf.config import settings
from app.core.accounts import Credentials, Email
from app.core.security import get_password_hash
from app.models import Tenant, User
from app.models.base import generate_uuid32
from app.models.tenant import PLATFORM_ID, PLATFORM_ROLE

Mode = Literal["create", "prepare", "finish"]


def require_local() -> None:
    if (settings.APP_ENV.lower() != "dev" or settings.POSTGRES_HOST not in {"127.0.0.1", "localhost", "::1"}
            or settings.POSTGRES_DB != "agentic_commerce"):
        raise ValueError("本机首次设置只适用于开发环境的本地数据库。")


async def provision(db: AsyncSession, email: str, mode: Mode, password: str | None = None) -> None:
    email = Email(email=email).email
    if mode != "create":
        require_local()
    company = await db.scalar(select(Tenant).where(Tenant.id == PLATFORM_ID).with_for_update())
    if company is not None and (company.is_deleted or company.plan != "platform" or company.status != "active"):
        raise ValueError("平台空间状态异常，操作已取消。")
    user = await db.scalar(select(User).where(
        func.lower(func.btrim(User.email)) == email, User.is_deleted == 0,
    ).with_for_update().execution_options(populate_existing=True))
    if mode == "finish":
        if (company is None or user is None or user.tenant_id != PLATFORM_ID or user.role != PLATFORM_ROLE
                or user.status != "pending_setup" or user.password):
            raise ValueError("没有待设置的本机平台账号。已启用的账号请直接登录。")
    else:
        if user is not None:
            raise ValueError("该邮箱已被使用，未变更任何账号。")
        if company is None:
            db.add(Tenant(id=PLATFORM_ID, name="平台管理", plan="platform"))
        uid = generate_uuid32()
        user = User(id=uid, tenant_id=PLATFORM_ID, role=PLATFORM_ROLE, email=email,
                    name="平台管理员", password="", status="pending_setup", created_by=uid)
        db.add(user)
    if mode != "prepare":
        credentials = Credentials(email=email, password=password)
        user.password = await asyncio.to_thread(get_password_hash, credentials.password.get_secret_value())
        user.status = "active"
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ValueError("账号或平台空间已经存在，请核对后重试。") from None


async def save(email: str, mode: Mode, password: str | None = None) -> None:
    try:
        async with AsyncSessionLocal() as db:
            await provision(db, email, mode, password)
    finally:
        await engine.dispose()


async def pending_email() -> str:
    require_local()
    try:
        async with AsyncSessionLocal() as db:
            emails = (await db.scalars(select(User.email).where(
                User.tenant_id == PLATFORM_ID, User.role == PLATFORM_ROLE, User.is_deleted == 0,
                User.status == "pending_setup", User.password == "",
            ).limit(2))).all()
            if not emails:
                raise ValueError("没有待设置的本机平台账号。已启用的账号请直接登录。")
            if len(emails) > 1:
                raise ValueError("有多个待设置账号，请用 --email 指定其中一个。")
            return emails[0]
    finally:
        await engine.dispose()


def setup_window(email: str) -> None:
    """The password stays in this interactive process, outside HTTP, argv and the shell."""
    import tkinter as tk
    from tkinter import ttk

    require_local()
    root = tk.Tk()
    root.title("AgenticCommerce · 本机首次设置")
    root.resizable(False, False)
    panel = ttk.Frame(root, padding=26)
    panel.grid(sticky="nsew")
    ttk.Label(panel, text="设置平台超级管理员密码", font=("Microsoft YaHei UI", 15, "bold")).grid(sticky="w")
    ttk.Label(panel, text=email).grid(sticky="w", pady=(4, 15))
    entries = []
    for label in ("新密码", "再输入一次新密码"):
        ttk.Label(panel, text=label).grid(sticky="w")
        field = ttk.Entry(panel, show="●", width=42, font=("Microsoft YaHei UI", 11))
        field.grid(sticky="ew", pady=(4, 12), ipady=4)
        entries.append(field)
    message = ttk.Label(panel, text="至少 12 个字符，最多 72 字节。仅用于本机登录。", wraplength=370)
    message.grid(sticky="w", pady=(0, 12))

    def submit() -> None:
        if entries[0].get() != entries[1].get():
            message.config(text="两次密码不一致，请重新输入。", foreground="#b42318")
            return
        try:
            asyncio.run(save(email, "finish", entries[0].get()))
        except ValidationError:
            message.config(text="请使用至少 12 个字符，最多 72 字节。", foreground="#b42318")
            return
        except ValueError as exc:
            message.config(text=str(exc), foreground="#b42318")
            return
        except (SQLAlchemyError, OSError):
            message.config(text="无法保存，请检查本机数据库连接后重试。", foreground="#b42318")
            return
        for entry in entries:
            entry.delete(0, tk.END)
            entry.state(["disabled"])
        message.config(text="设置成功。请使用以上邮箱和新密码登录平台。", foreground="#14683b")
        button.config(text="完成", command=root.destroy)
        root.unbind("<Return>")

    button = ttk.Button(panel, text="保存并启用账号", command=submit)
    button.grid(sticky="ew", ipady=5)
    root.bind("<Return>", lambda _: submit())
    root.bind("<Escape>", lambda _: root.destroy())
    entries[0].focus_set()
    root.mainloop()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", help="Required when provisioning a new account")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare-local", action="store_true", help="Reserve a disabled development account")
    mode.add_argument("--setup-window", action="store_true", help="Complete first-time local setup in a window")
    mode.add_argument("--finish-local", action="store_true", help="Complete first-time local setup in a terminal")
    args = parser.parse_args()
    try:
        if not args.email and not (args.setup_window or args.finish_local):
            parser.error("创建账号时必须指定 --email。")
        email = Email(email=args.email).email if args.email else asyncio.run(pending_email())
        if args.setup_window:
            setup_window(email)
            return
        if args.prepare_local:
            asyncio.run(save(email, "prepare"))
            print("已预留本机平台账号，首次设置密码后才能登录。")
            return
        if not sys.stdin.isatty():
            raise ValueError("请使用交互式终端设置密码。")
        password = getpass("请输入平台管理员密码（至少 12 个字符，最多 72 字节） ")
        if password != getpass("请再次输入密码 "):
            raise ValueError("两次密码不一致。")
        asyncio.run(save(email, "finish" if args.finish_local else "create", password))
        print("平台账号已启用。")
    except ValidationError:
        parser.error("请检查邮箱格式和密码长度。")
    except ValueError as exc:
        parser.error(str(exc))
    except (SQLAlchemyError, OSError):
        parser.error("请检查数据库连接及迁移状态。")


if __name__ == "__main__":
    main()
