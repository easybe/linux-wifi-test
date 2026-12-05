# Image for building the Linux kernel for arm64, amd64 and ppc64.
FROM debian:trixie

# The kernels of the other architectures need a cross compiler.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bc bison build-essential ca-certificates ccache cpio flex \
        gcc-powerpc-linux-gnu git kmod libelf-dev libssl-dev python3 rsync \
        xz-utils \
    && case $(dpkg --print-architecture) in \
        arm64) cross=gcc-x86-64-linux-gnu ;; \
        *) cross=gcc-aarch64-linux-gnu ;; \
    esac \
    && apt-get install -y --no-install-recommends "$cross" \
    && rm -rf /var/lib/apt/lists/*

ENV CCACHE_DIR=/ccache \
    CCACHE_MAXSIZE=10G

WORKDIR /work
