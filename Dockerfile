# syntax=docker/dockerfile:1

# The Teimerr server: API, worker and migrations, with the web app built in
# (decisions 0031 and 0032). One image, three commands:
#
#   teimerr web --host 0.0.0.0    the default
#   teimerr worker
#   teimerr migrate
#
# Build from the repository root: docker build -t teimerr .
# GIT_SHA (7 hex characters) makes the version <pyproject version>+g<sha>.

# uv, copied into the server stage. A stage of its own so Dependabot updates it.
FROM ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d AS uv

# The web app. Its export is the same on every architecture, so it is built
# once, natively, on the machine that runs the build.
FROM --platform=$BUILDPLATFORM node:26.13.1-slim@sha256:e6bedef217677b276c591795e169840edd9096dbf13f29df8ef8d1856b8820bc AS web
ENV CI=1 EXPO_NO_TELEMETRY=1
WORKDIR /src
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
# The pnpm that package.json names.
RUN npm install --global --no-fund --no-audit \
      "$(node -p "require('./package.json').packageManager.split('+')[0]")"
# Manifests first, so the install is cached until a dependency changes.
COPY apps/app/package.json apps/app/
COPY packages/api-client/package.json packages/api-client/
COPY packages/core/package.json packages/core/
RUN --mount=type=cache,id=pnpm-store,target=/pnpm-store \
    pnpm install --frozen-lockfile --store-dir /pnpm-store --filter "@teimerr/app..."
COPY tsconfig.base.json ./
COPY packages packages
COPY apps/app apps/app
RUN pnpm --filter @teimerr/app web:export

# The server and its dependencies, in a virtual environment that the final
# stage copies as it is. The same base image, so the venv's Python is there.
FROM python:3.15.2-slim-trixie@sha256:65a65fc7b30b06cb6df4930fd4650697cb23f4c2698ab81fc87e4b031bc36928 AS server
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /src
# Dependencies first, cached until the lockfile changes.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=apps/server/pyproject.toml,target=apps/server/pyproject.toml \
    uv sync --frozen --no-dev --package teimerr-server --no-install-workspace
COPY pyproject.toml uv.lock ./
COPY apps/server/pyproject.toml apps/server/
COPY apps/server/src apps/server/src
ARG GIT_SHA=""
RUN if [ -n "$GIT_SHA" ]; then \
      case "$GIT_SHA" in \
        [0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]) ;; \
        *) echo "GIT_SHA must be 7 lowercase hex characters, got '$GIT_SHA'" >&2; exit 1 ;; \
      esac; \
      version="$(uv version --package teimerr-server --short)+g${GIT_SHA}"; \
      uv version --package teimerr-server --frozen "$version"; \
    fi
# A wheel, not an editable install: the final stage has no source tree.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package teimerr-server --no-editable

FROM python:3.15.2-slim-trixie@sha256:65a65fc7b30b06cb6df4930fd4650697cb23f4c2698ab81fc87e4b031bc36928
RUN groupadd --system --gid 10001 teimerr \
 && useradd --system --uid 10001 --gid teimerr --home-dir /app --no-create-home \
      --shell /usr/sbin/nologin teimerr
COPY --from=server /app/.venv /app/.venv
COPY --from=web /src/apps/app/dist /app/web
ENV PATH="/app/.venv/bin:$PATH" \
    WEB_APP_DIR=/app/web \
    PYTHONUNBUFFERED=1
WORKDIR /app
USER 10001:10001
EXPOSE 8000
# Kamal checks `service` on images it didn't build (decision 0032).
LABEL service=teimerr \
      org.opencontainers.image.title=Teimerr \
      org.opencontainers.image.source=https://github.com/teimerr/app \
      org.opencontainers.image.licenses=AGPL-3.0-only
CMD ["teimerr", "web", "--host", "0.0.0.0"]
