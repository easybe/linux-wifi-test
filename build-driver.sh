#!/bin/sh
# Builds only the driver modules and packs them into an archive in out/.
# run-vm.sh appends this archive to the initramfs, so a driver change
# needs neither a kernel nor a rootfs rebuild.
# Run build-kernel.sh once before.
#
# DRIVER selects the driver, see driver.sh. Without arguments, it builds
# the driver of the Linux working tree into out/ARCH/DRIVER.cpio.gz. With
# a commit, it builds the driver of that commit into
# out/ARCH/DRIVER-COMMIT.cpio.gz, e.g. to compare driver versions:
#
#     ./build-driver.sh 7cd8495c0f16
#     COMMIT=7cd8495c0f16 uv run pytest
#
# The other files of the Linux tree are taken from the working tree in
# both cases.

set -eu

cd "$(dirname "$0")"
COMMIT=${1:-${COMMIT:-}}
. ./driver.sh
mkdir -p "$OUT"

docker exec -i -e COMMIT="$COMMIT" -e ARCHIVE="/work/$DRIVER_ARCHIVE" \
    -e DIR="$DRIVER_DIR" -e MODULES="$DRIVER_MODULES" \
    -e KERNEL_ARCH="$KERNEL_ARCH" -e CROSS_COMPILE="$CROSS_COMPILE" \
    -e BUILD_DIR="$BUILD_DIR" \
    rtl8xxxu-build sh -eu <<'SCRIPT'
mk() {
    make -C /src/linux O="$BUILD_DIR" ARCH="$KERNEL_ARCH" \
        CROSS_COMPILE="$CROSS_COMPILE" CC="ccache ${CROSS_COMPILE}gcc" \
        HOSTCC="ccache gcc" LOCALVERSION= -j"$(nproc)" "$@"
}

staging=$(mktemp -d)
mkdir -p "$staging/lib/modules"

if [ -n "$COMMIT" ]; then
    # Builds the driver of the commit as an external module.
    src=$(mktemp -d)
    git -c safe.directory='*' -C /src/linux archive "$COMMIT" "$DIR" \
        | tar -x -C "$src"
    mk M="$src/$DIR" modules
    out=$src/$DIR
else
    targets=
    for m in $MODULES; do
        targets="$targets $DIR/$m"
    done
    mk $targets
    out=$BUILD_DIR/$DIR
fi

# init loads the modules in the order of lib/modules/load.
for m in $MODULES; do
    cp "$out/$m" "$staging/lib/modules/"
    basename "$m" >> "$staging/lib/modules/load"
done
if [ -n "$COMMIT" ]; then
    rm -rf "$src"
fi

cd "$staging"
find . | cpio -o -H newc --quiet | gzip > "$ARCHIVE"
rm -rf "$staging"
SCRIPT

echo "Driver: $DRIVER_ARCHIVE"
