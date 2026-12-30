# syntax=docker/dockerfile:1
# One image recipe for every Python app of this repo; choose the app with --build-arg APP=api.
ARG PYTHON_VERSION=3.14
ARG MIRROR=docker.io

FROM ghcr.io/astral-sh/uv:0.13.5 AS uv

FROM ${MIRROR}/library/python:${PYTHON_VERSION}-slim AS build
COPY --from=uv /uv /uvx /bin/
ARG APP=api
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
# 1) third-party dependencies only: cached until uv.lock changes. Behind a TLS-intercepting proxy,
#    pass its CA bundle as the optional build secret `ca_bundle` (compose: CA_BUNDLE=/path/ca.pem);
#    it is used for downloads only and never lands in a layer.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=ca_bundle,required=false \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=apps,target=apps \
    --mount=type=bind,source=packages,target=packages \
    if [ -s /run/secrets/ca_bundle ]; then export SSL_CERT_FILE=/run/secrets/ca_bundle; fi; \
    uv sync --locked --no-dev --package "moaref-${APP}" --no-install-workspace
# 2) the app and workspace packages, installed non-editable
COPY pyproject.toml uv.lock ./
COPY apps ./apps
COPY packages/py-common ./packages/py-common
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=ca_bundle,required=false \
    if [ -s /run/secrets/ca_bundle ]; then export SSL_CERT_FILE=/run/secrets/ca_bundle; fi; \
    uv sync --locked --no-dev --package "moaref-${APP}" --no-editable

FROM ${MIRROR}/library/python:${PYTHON_VERSION}-slim AS runtime
ARG APP=api
LABEL org.opencontainers.image.source="https://github.com/resana-ai/moaref" \
      org.opencontainers.image.vendor="Resana AI" \
      org.opencontainers.image.licenses="LicenseRef-Proprietary"
RUN python -m pip uninstall --yes --quiet pip \
 && groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --home-dir /nonexistent --shell /usr/sbin/nologin app
COPY --from=build --chown=10001:10001 /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8000
ENTRYPOINT ["python", "-m"]
CMD ["moaref_api"]
