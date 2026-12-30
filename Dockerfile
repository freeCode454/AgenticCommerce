# 后端 Python 3.12 生产镜像构建文件
FROM python:3.12-slim

WORKDIR /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
RUN pip install --no-cache-dir uv==0.12.15
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project --no-python-downloads --no-cache

# 以 /app 作为导入根目录，也供 Alembic 和管理命令使用。
COPY app/ ./app/
COPY prompts/ ./prompts/
COPY migrations/ ./migrations/
COPY main.py alembic.ini ./
COPY docker/prepare.py ./prepare.py
RUN useradd --system --create-home commerce
USER commerce

EXPOSE 8002

# 不自动执行迁移。旧版本或空库先由运维人员完成检查与升级。
CMD ["sh", "-c", "python -m alembic current --check-heads && exec python -m uvicorn main:app --host 0.0.0.0 --port 8002"]
