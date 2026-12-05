# Architecture settings, sourced by the build and run scripts.
#
# ARCH selects the architecture of the VM:
#
# - arm64 (default), runs at native speed with HVF on an Apple Silicon Mac
#   and with KVM on an arm64 Linux host. Other hosts emulate it.
# - ppc64, big-endian 64-bit PowerPC, emulated by QEMU
#
# The ppc64 VM tests the driver on a big-endian CPU. It is much slower
# than the arm64 VM, as QEMU emulates every instruction.
#
# The build output of each architecture is in its own directory, BUILD_DIR
# in the build container and OUT on the host.

ARCH=${ARCH:-arm64}

# The build container has the architecture of the host.
case $(uname -m) in
arm64 | aarch64) HOST_ARM64=1 ;;
*) HOST_ARM64= ;;
esac

case $ARCH in
arm64)
    KERNEL_ARCH=arm64
    CROSS_COMPILE=
    [ -n "$HOST_ARM64" ] || CROSS_COMPILE=aarch64-linux-gnu-
    KERNEL_DEFCONFIG=defconfig
    KERNEL_TARGET=Image
    KERNEL_FILE=arch/arm64/boot/Image
    BUILD_DIR=/build
    QEMU_SYSTEM=qemu-system-aarch64
    if [ "$(uname -s)" = Darwin ]; then
        QEMU_MACHINE="-M virt -accel hvf -cpu host"
    elif [ -n "$HOST_ARM64" ] && [ -w /dev/kvm ]; then
        QEMU_MACHINE="-M virt -accel kvm -cpu host"
    else
        QEMU_MACHINE="-M virt -accel tcg -cpu max"
    fi
    CONSOLE=ttyAMA0
    VIRTIO_SERIAL=virtio-serial-device
    # The console of the virtio serial device.
    STATIONS_CONSOLE=hvc0
    ;;
ppc64)
    KERNEL_ARCH=powerpc
    # Debian's 32-bit compiler also builds 64-bit code with -m64. The
    # kernel adds it.
    CROSS_COMPILE=powerpc-linux-gnu-
    KERNEL_DEFCONFIG=ppc64_defconfig
    KERNEL_TARGET=vmlinux
    KERNEL_FILE=vmlinux
    BUILD_DIR=/build-ppc64
    QEMU_SYSTEM=qemu-system-ppc64
    QEMU_MACHINE="-M pseries -cpu power9"
    CONSOLE=hvc0
    VIRTIO_SERIAL=virtio-serial-pci
    # hvc0 is the console of the pseries machine.
    STATIONS_CONSOLE=hvc1
    ;;
*)
    echo "Unknown architecture $ARCH. Use arm64 or ppc64." >&2
    exit 1
    ;;
esac

OUT=out/$ARCH
KERNEL_IMAGE=$OUT/${KERNEL_FILE##*/}
