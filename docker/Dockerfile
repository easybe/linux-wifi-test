# Image for building the Linux kernel for arm64 and ppc64.
FROM debian:trixie

# On a host other than arm64, the arm64 kernel needs a cross compiler.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bc bison build-essential ca-certificates ccache cpio flex \
        gcc-powerpc-linux-gnu git kmod libelf-dev libssl-dev python3 rsync \
        xz-utils \
    && if [ "$(dpkg --print-architecture)" != arm64 ]; then \
        apt-get install -y --no-install-recommends gcc-aarch64-linux-gnu; \
    fi \
    && rm -rf /var/lib/apt/lists/*

ENV CCACHE_DIR=/ccache \
    CCACHE_MAXSIZE=10G

WORKDIR /work
