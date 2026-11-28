#!/bin/sh
# Builds the arm64 kernel in the build container and copies it to out/Image.
# Also builds the rtl8xxxu module with build-driver.sh.
# Run setup.sh first.

set -eu

cd "$(dirname "$0")"
mkdir -p out

docker exec -i rtl8xxxu-build sh -eu <<'SCRIPT'
# Every make call uses the same CC. A different CC would change the config.
mk() {
    make -C /src/linux O=/build CC="ccache gcc" HOSTCC="ccache gcc" \
        LOCALVERSION= "$@"
}

mk defconfig
cd /src/linux
scripts/kconfig/merge_config.sh -m -O /build /build/.config /work/kernel.config
mk olddefconfig

# merge_config.sh only warns about options that did not stick.
missing=$(grep -E '^(CONFIG_|# CONFIG_)' /work/kernel.config | while read -r line; do
    grep -qxF "$line" /build/.config || echo "$line"
done)
if [ -n "$missing" ]; then
    echo "Options missing in .config:"
    echo "$missing"
    exit 1
fi

mk -j"$(nproc)" Image
cp /build/arch/arm64/boot/Image /work/out/Image
ccache -s
SCRIPT

echo "Kernel: out/Image"

./build-driver.sh
