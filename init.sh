#!/bin/sh
# Builds the kernel build image and starts the build container. Then
# builds the kernel, the drivers and the initramfs with build-kernel.sh and
# build-rootfs.sh. ARCH selects the architecture, see arch.sh.
# The build output and the ccache live in named volumes, so they survive
# container restarts, container removal and image rebuilds.
# Running it again is safe. After a change of the image or the volumes,
# remove the container first:
#
#     docker rm -f rtl8xxxu-build

set -eu

cd "$(dirname "$0")"

IMAGE=rtl8xxxu-build
CONTAINER=rtl8xxxu-build

# local.conf may set LINUX_SRC, see local.conf.example.
if [ -f local.conf ]; then
    . ./local.conf
fi
LINUX_SRC=${LINUX_SRC:-$HOME/src/linux}

# Docker creates a missing bind mount source as an empty directory.
if [ ! -f "$LINUX_SRC/Makefile" ]; then
    echo "No Linux source in $LINUX_SRC. Set LINUX_SRC in local.conf." >&2
    exit 1
fi

docker build -t "$IMAGE" docker

docker volume create rtl8xxxu-build >/dev/null
docker volume create rtl8xxxu-build-amd64 >/dev/null
docker volume create rtl8xxxu-build-ppc64 >/dev/null
docker volume create rtl8xxxu-ccache >/dev/null

state=$(docker inspect -f '{{.State.Status}}' "$CONTAINER" 2>/dev/null || true)
case "$state" in
    running)
        echo "Container $CONTAINER is already running."
        ;;
    "")
        docker run -d --name "$CONTAINER" \
            -v "$LINUX_SRC":/src/linux:ro \
            -v "$PWD":/work \
            -v rtl8xxxu-build:/build \
            -v rtl8xxxu-build-amd64:/build-amd64 \
            -v rtl8xxxu-build-ppc64:/build-ppc64 \
            -v rtl8xxxu-ccache:/ccache \
            "$IMAGE" sleep infinity >/dev/null
        echo "Started container $CONTAINER."
        ;;
    *)
        docker start "$CONTAINER" >/dev/null
        echo "Restarted container $CONTAINER."
        ;;
esac

./build-kernel.sh
./build-rootfs.sh
