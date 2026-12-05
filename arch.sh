# Architecture settings, sourced by the build and run scripts.
#
# ARCH selects the Debian architecture of the VM:
#
# - arm64, 64-bit Arm
# - amd64, 64-bit x86
# - ppc64, big-endian 64-bit PowerPC
#
# The default is the architecture of the host. A VM of the host's
# architecture runs at native speed with HVF on macOS and with KVM on
# Linux. QEMU emulates every other VM, which is much slower. The ppc64 VM
# tests the driver on a big-endian CPU.
#
# local.conf may set ARCH, see local.conf.example.
#
# The build output of each architecture is in its own directory, BUILD_DIR
# in the build container and OUT on the host.

if [ -f local.conf ]; then
    . ./local.conf
fi

# The build container has the architecture of the host.
case $(uname -m) in
arm64 | aarch64) HOST_ARCH=arm64 ;;
x86_64 | amd64) HOST_ARCH=amd64 ;;
*) HOST_ARCH= ;;
esac

ARCH=${ARCH:-$HOST_ARCH}

if [ -z "$ARCH" ]; then
    echo "Unknown host architecture $(uname -m). Set ARCH." >&2
    exit 1
fi

# Uses the hypervisor of the host for a VM of the host's architecture.
ACCEL=
if [ "$ARCH" = "$HOST_ARCH" ]; then
    if [ "$(uname -s)" = Darwin ]; then
        ACCEL=hvf
    elif [ -w /dev/kvm ]; then
        ACCEL=kvm
    fi
fi

case $ARCH in
arm64)
    KERNEL_ARCH=arm64
    CROSS_COMPILE=aarch64-linux-gnu-
    KERNEL_DEFCONFIG=defconfig
    KERNEL_TARGET=Image
    KERNEL_FILE=arch/arm64/boot/Image
    BUILD_DIR=/build
    QEMU_SYSTEM=qemu-system-aarch64
    QEMU_MACHINE="-M virt"
    CONSOLE=ttyAMA0
    VIRTIO_SERIAL=virtio-serial-device
    # The console of the virtio serial device.
    STATIONS_CONSOLE=hvc0
    ;;
amd64)
    KERNEL_ARCH=x86_64
    CROSS_COMPILE=x86_64-linux-gnu-
    KERNEL_DEFCONFIG=x86_64_defconfig
    KERNEL_TARGET=bzImage
    KERNEL_FILE=arch/x86/boot/bzImage
    BUILD_DIR=/build-amd64
    QEMU_SYSTEM=qemu-system-x86_64
    QEMU_MACHINE="-M q35"
    CONSOLE=ttyS0
    VIRTIO_SERIAL=virtio-serial-pci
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
    QEMU_MACHINE="-M pseries"
    CONSOLE=hvc0
    VIRTIO_SERIAL=virtio-serial-pci
    # hvc0 is the console of the pseries machine.
    STATIONS_CONSOLE=hvc1
    ;;
*)
    echo "Unknown architecture $ARCH. Use arm64, amd64 or ppc64." >&2
    exit 1
    ;;
esac

# The native compiler of the build container builds for the host.
if [ "$ARCH" = "$HOST_ARCH" ]; then
    CROSS_COMPILE=
fi

if [ -n "$ACCEL" ]; then
    QEMU_MACHINE="$QEMU_MACHINE -accel $ACCEL -cpu host"
elif [ "$ARCH" = ppc64 ]; then
    QEMU_MACHINE="$QEMU_MACHINE -accel tcg -cpu power9"
else
    QEMU_MACHINE="$QEMU_MACHINE -accel tcg -cpu max"
fi

OUT=out/$ARCH
KERNEL_IMAGE=$OUT/${KERNEL_FILE##*/}
