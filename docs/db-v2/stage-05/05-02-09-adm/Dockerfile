ARG PG_IMAGE=postgres:16.12-bookworm@sha256:31424d3261c4ba75df1fca72d44f6842b66ce4ec76c1a4685f7a7219f6ec8924
FROM ${PG_IMAGE}
ARG PGBACKREST_VERSION=2.60.1-1.pgdg12+1
RUN apt-get update \
    && apt-get install -y --no-install-recommends "pgbackrest=${PGBACKREST_VERSION}" openssl \
    && rm -rf /var/lib/apt/lists/*
