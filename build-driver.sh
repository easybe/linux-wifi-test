#!/bin/sh
# Builds only the rtl8xxxu module and packs it into an archive in out/.
# run-vm.sh appends this archive to the initramfs, so a driver change
# needs neither a kernel nor a rootfs rebuild.
# Run build-kernel.sh once before.
#
# Without arguments, it builds the driver of the Linux working tree into
# out/rtl8xxxu.cpio.gz. With a commit, it builds the driver of that commit
# into out/rtl8xxxu-COMMIT.cpio.gz, e.g. to compare driver versions:
#
#     ./build-driver.sh 7cd8495c0f16
#     DRIVER=out/rtl8xxxu-7cd8495c0f16.cpio.gz ./run-test.sh
#
# The other files of the Linux tree are taken from the working tree in
# both cases.

set -eu

cd "$(dirname "$0")"
mkdir -p out

commit=${1:-}
if [ -n "$commit" ]; then
    archive=out/rtl8xxxu-$commit.cpio.gz
else
    archive=out/rtl8xxxu.cpio.gz
fi

docker exec -i -e COMMIT="$commit" -e ARCHIVE="/work/$archive" \
    rtl8xxxu-build sh -eu <<'SCRIPT'
dir=drivers/net/wireless/realtek/rtl8xxxu
mk() {
    make -C /src/linux O=/build CC="ccache gcc" HOSTCC="ccache gcc" \
        LOCALVERSION= -j"$(nproc)" "$@"
}

staging=$(mktemp -d)
mkdir -p "$staging/lib/modules"

if [ -n "$COMMIT" ]; then
    # Builds the driver of the commit as an external module.
    src=$(mktemp -d)
    git -c safe.directory='*' -C /src/linux archive "$COMMIT" "$dir" \
        | tar -x -C "$src"
    mk M="$src/$dir" modules
    cp "$src/$dir/rtl8xxxu.ko" "$staging/lib/modules/"
    rm -rf "$src"
else
    mk "$dir/rtl8xxxu.ko"
    cp "/build/$dir/rtl8xxxu.ko" "$staging/lib/modules/"
fi

cd "$staging"
find . | cpio -o -H newc --quiet | gzip > "$ARCHIVE"
rm -rf "$staging"
SCRIPT

echo "Driver: $archive"
