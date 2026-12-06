FROM rust:1.98.1-trixie AS build
RUN apt-get update && apt-get install -y --no-install-recommends clang libclang-dev cmake pkg-config curl protobuf-compiler libssl-dev python3-yaml && rm -rf /var/lib/apt/lists/*
WORKDIR /work
COPY Cargo.toml Cargo.lock rust-toolchain.toml ./
COPY .cargo .cargo
COPY packages packages
COPY apps apps
COPY overlay/locales overlay/locales
COPY overlay/web overlay/web
COPY overlay/config overlay/config
COPY overlay/manifests/state-sources.json overlay/manifests/access-requests.json overlay/manifests/
COPY overlay/inventories/federal/senate/summary.json overlay/inventories/federal/senate/acquisition-summary.json overlay/inventories/federal/senate/
COPY overlay/inventories/federal/camara/sources.json overlay/inventories/federal/camara/crosscheck.json overlay/inventories/federal/camara/
COPY overlay/inventories/sapl/al/report.json overlay/inventories/sapl/al/report.json
COPY overlay/inventories/sapl/ac/report.json overlay/inventories/sapl/ac/report.json
COPY overlay/inventories/sapl/ro/report.json overlay/inventories/sapl/ro/report.json
COPY overlay/inventories/sp_estadual/coverage-4141571c.json overlay/inventories/sp_estadual/coverage-4141571c.json
COPY overlay/contracts/normalized-document.schema.json overlay/contracts/normalized-document.schema.json
ENV CC=clang CXX=clang++ CARGO_PROFILE_DEV_DEBUG=0 CARGO_BUILD_JOBS=4 JL_OVERLAY=1
ARG JL_JUDICIARY=0
RUN cargo build --locked -p lj-ingest -p lj-server

FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir jsonschema==4.25.1 PyYAML==6.0.3
COPY --from=build /work/target/debug/lj-ingest /work/target/debug/lj-server /usr/local/bin/
WORKDIR /repo
COPY overlay overlay
COPY packages/lj-norm/data/legal_aliases.json /repo/packages/lj-norm/data/legal_aliases.json
ARG JL_JUDICIARY=0
ENV JL_JUDICIARY=${JL_JUDICIARY}
RUN test "$JL_JUDICIARY" = 0 || { echo "Use the parked judiciary branch for JL_JUDICIARY=1" >&2; exit 2; }
