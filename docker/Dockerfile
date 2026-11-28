# Image for building the arm64 Linux kernel.
FROM debian:trixie

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bc bison build-essential ca-certificates ccache cpio flex git kmod \
        libelf-dev libssl-dev python3 rsync xz-utils \
    && rm -rf /var/lib/apt/lists/*

ENV CCACHE_DIR=/ccache \
    CCACHE_MAXSIZE=10G

WORKDIR /work
