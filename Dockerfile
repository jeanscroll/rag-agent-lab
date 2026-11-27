# Image de l'API FastAPI (lab.api:app).
# Les secrets (MISTRAL_API_KEY, LANGFUSE_*) ne sont jamais dans l'image : ils arrivent à l'exécution.

FROM python:3.12-slim

# uv, épinglé sur la version utilisée en local
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# 1. Dépendances seules : cette couche n'est reconstruite que si pyproject.toml ou uv.lock change.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project

# 2. Code de l'application, installé dans l'environnement.
COPY src ./src
RUN uv sync --locked --no-dev

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"

# Un seul worker : la mémoire des threads (InMemorySaver) est locale au processus.
CMD ["uvicorn", "lab.api:app", "--host", "0.0.0.0", "--port", "8000"]
