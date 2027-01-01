FROM ghcr.io/astral-sh/uv:0.10.3 AS uv
FROM python:3.11.14-slim-bookworm AS dependencies

ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY --from=uv /uv /bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.11.14-slim-bookworm
ENV PATH="/opt/venv/bin:$PATH" \
    SKYBOT_MODE=offline \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN groupadd --system skybot && useradd --system --create-home --gid skybot skybot
WORKDIR /app
COPY --from=dependencies /opt/venv /opt/venv
COPY app/ ./app/
COPY .streamlit/config.toml ./.streamlit/config.toml
COPY streamlit_app.py ./
USER skybot
EXPOSE 8501
HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=8 \
    CMD ["python", "-c", "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8501/_stcore/health', timeout=2).read() == b'ok'"]
CMD ["streamlit", "run", "streamlit_app.py", "--server.address=0.0.0.0"]
