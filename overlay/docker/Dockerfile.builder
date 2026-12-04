FROM ubuntu:24.04
SHELL ["/bin/bash", "-euo", "pipefail", "-c"]
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl git build-essential pkg-config libssl-dev clang cmake \
    python3 fontconfig brotli unzip xz-utils perl libclang-dev \
    && rm -rf /var/lib/apt/lists/*
# Binaryen 108 fixes the externref table at its initial size under -Oz.
# wasm-bindgen grows that table when the browser starts hydration.
RUN arch="$(uname -m)"; \
    case "$arch" in \
      aarch64) digest=9dee1c7735f4aaff2a18bd62b6087147f49dff66e709de436ffa7560a208c4df ;; \
      x86_64) digest=1d36402f83ccef82f7d53ed5cc4a1f55b73b4e9e141e469397cdcdc33d46f6dd ;; \
      *) exit 1 ;; \
    esac; \
    archive="binaryen-version_134.a-$arch-linux.tar.gz"; \
    curl -fLsS "https://github.com/WebAssembly/binaryen/releases/download/version_134.a/$archive" -o /tmp/binaryen.tgz; \
    echo "$digest  /tmp/binaryen.tgz" | sha256sum -c -; \
    tar -xzf /tmp/binaryen.tgz -C /usr/local/bin --strip-components=2 binaryen-version_134.a/bin/wasm-opt; \
    rm /tmp/binaryen.tgz
ENV PATH=/root/.cargo/bin:/root/.local/bin:$PATH
RUN curl -fsSL https://sh.rustup.rs | sh -s -- -y --default-toolchain none
RUN curl -fsSL https://mise.run | MISE_VERSION=v2026.12.2 sh
RUN triple="$(uname -m)-unknown-linux-musl"; \
    curl -fsSL "https://github.com/leptos-rs/cargo-leptos/releases/download/v0.3.11/cargo-leptos-$triple.tar.gz" \
    | tar -xz --strip-components=1 -C /usr/local/bin --wildcards '*/cargo-leptos'
RUN triple="$(uname -m)-unknown-linux-musl"; \
    curl -fsSL "https://github.com/wasm-bindgen/wasm-bindgen/releases/download/0.2.128/wasm-bindgen-0.2.128-$triple.tar.gz" \
    | tar -xz --strip-components=1 -C /usr/local/bin --wildcards '*/wasm-bindgen'
WORKDIR /src
