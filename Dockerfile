FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN pip install --no-cache-dir uv

COPY pyproject.toml /app/
# If there's no build-system, uv pip install might fail without a lockfile. 
# We can just extract the dependencies or install them directly.
# Alternatively, since we know the deps, we can just install them:
RUN uv pip install --system fastapi[standard] sqlalchemy alembic psycopg[binary] pydantic-settings uvicorn[standard]

COPY . /app/

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
