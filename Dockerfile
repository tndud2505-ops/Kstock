# Linux public-data collector/build image.
# This image intentionally excludes the Windows-only Kiwoom OpenAPI/COM stack.
FROM node:22-bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    MPLBACKEND=Agg \
    TZ=Asia/Seoul

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        git \
        openssh-client \
        python3 \
        python3-dev \
        python3-pip \
        python3-venv \
        build-essential \
        tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/kiwom-venv

ENV PATH="/opt/kiwom-venv/bin:${PATH}"
WORKDIR /app

# Compose mounts the host checkout's read-only .git directory for the
# production branch/clean-worktree guards. Docker runs the app as node, while
# the bind-mounted checkout is owned by the host user; explicitly trust this
# fixed application path so Git does not reject it as dubious ownership.
RUN git config --system --add safe.directory /app

COPY requirements-server.txt ./requirements-server.txt
RUN python -m pip install --upgrade pip setuptools wheel \
    && python -m pip install --no-cache-dir -r requirements-server.txt \
    && python -m playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*

COPY public-web/package.json public-web/package-lock.json ./public-web/
RUN cd public-web && npm ci --no-audit --no-fund

COPY . .

ARG KSTOCK_SOURCE_COMMIT=unknown
LABEL org.opencontainers.image.revision="${KSTOCK_SOURCE_COMMIT}"
RUN install -d /opt/kstock \
    && printf '%s\n' "$KSTOCK_SOURCE_COMMIT" > /opt/kstock/source-commit

RUN python -m compileall -q public_api.py platform domains scripts \
    && node --version \
    && python --version

ENV KIWOM_RESEARCH_ONLY_API=1 \
    KIWOM_ALLOW_NON_WORKSPACE_PYTHON=1 \
    KIWOM_PUBLIC_API_HOST=0.0.0.0 \
    KIWOM_PUBLIC_API_PORT=8100

CMD ["python", "public_api.py"]
