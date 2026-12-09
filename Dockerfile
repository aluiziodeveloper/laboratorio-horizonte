# syntax=docker/dockerfile:1
# One image, three programs: the assistant (iara), the outside world (exfil-sink) and the bench (labbench).
#   runtime  what the lab runs; non-root, no build tools
#   dev      runtime + test and lint tools, used by "docker compose run --rm dev" and by CI

FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /lab

FROM base AS runtime
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install . && rm -rf build src/*.egg-info
COPY scenarios ./scenarios
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin lab
USER lab
EXPOSE 8000
CMD ["uvicorn", "--factory", "iara.api:create_app_from_env", "--host", "0.0.0.0", "--port", "8000"]

FROM base AS dev
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install -e ".[dev]"
COPY . .
CMD ["pytest"]
