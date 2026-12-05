# Builds the VM initramfs from Debian packages.
# Build it with build-rootfs.sh.
#
# ARCH is the Debian architecture of the VM. The ppc64 packages come from
# the ports archive, the others from Debian's main archive.
#
# mmdebstrap only unpacks the packages. It cannot run their maintainer
# scripts without emulating the target, so the RUN step below sets up
# what they would. init installs the busybox applets at boot.
ARG ARCH

FROM debian:trixie AS firmware

# The firmware packages are architecture independent. firmware-realtek is
# in the non-free-firmware component, which the ports archive lacks.
RUN sed -i 's/^Components: main$/Components: main non-free-firmware/' \
        /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && cd /tmp \
    && apt-get download firmware-ath9k-htc firmware-realtek \
    && for p in *.deb; do dpkg -x "$p" /tmp/pkg; done \
    && mkdir /firmware \
    && cp -a /tmp/pkg/usr/lib/firmware/rtlwifi \
        /tmp/pkg/usr/lib/firmware/ath9k_htc /firmware/ \
    && rm -rf /tmp/*.deb /tmp/pkg /var/lib/apt/lists/*

FROM debian:trixie AS rootfs
ARG ARCH

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        debian-ports-archive-keyring mmdebstrap \
    && rm -rf /var/lib/apt/lists/*

# The shell of busybox-static runs its own applets before the commands in
# PATH, e.g. its ping instead of the one of iputils-ping. The shell of
# busybox does not.
RUN case $ARCH in \
    ppc64) \
        set -- \
            --keyring=/usr/share/keyrings/debian-ports-archive-keyring.gpg \
            unstable /rootfs \
            "deb http://deb.debian.org/debian-ports unstable main" \
            "deb http://deb.debian.org/debian-ports unreleased main" \
        ;; \
    *) \
        set -- trixie /rootfs http://deb.debian.org/debian \
        ;; \
    esac \
    && mmdebstrap --variant=extract --architectures="$ARCH" \
        --include=busybox,hostapd,iperf3,iproute2,iputils-ping,iw,kmod,tcpdump,usb.ids,wireless-regdb,wpasupplicant \
        "$@"

# /lib is a directory, as the driver archive of build-driver.sh has one.
# The kernel would replace a symlink with it when unpacking the initrd.
# Its entries link to /usr/lib, e.g. the dynamic loader of arm64.
#
# The kernel only accepts the regulatory database signed with the key of
# the upstream wireless-regdb. Debian's own copy is signed with Debian's
# key. Without a valid database, channels 12 and 13 are not allowed for
# an AP.
RUN cd /rootfs \
    && for d in bin sbin lib lib64; do \
        if [ -d "$d" ] && [ ! -L "$d" ]; then \
            mkdir -p "usr/$d" && cp -a "$d/." "usr/$d/" && rm -rf "$d"; \
        fi; \
    done \
    && for d in bin sbin lib64; do ln -sfn "usr/$d" "$d"; done \
    && rm -f lib && mkdir -p lib usr/lib/firmware \
    && for f in usr/lib/*; do ln -s "../$f" lib/; done \
    && mkdir -p proc run sys var \
    && ln -sfn ../run var/run \
    && ln -sf busybox usr/bin/sh \
    && ln -s regulatory.db-upstream usr/lib/firmware/regulatory.db \
    && ln -s regulatory.db.p7s-upstream usr/lib/firmware/regulatory.db.p7s \
    && echo 'root:x:0:0:root:/root:/bin/sh' > etc/passwd \
    && echo 'nobody:x:65534:65534:nobody:/nonexistent:/bin/false' >> etc/passwd \
    && echo 'root:x:0:' > etc/group \
    && echo 'nogroup:x:65534:' >> etc/group \
    && rm -rf usr/share/doc usr/share/man usr/share/locale var/cache/apt \
        var/lib/apt/lists usr/lib/*/gconv

COPY --from=firmware /firmware/ /rootfs/usr/lib/firmware/
COPY init stop hostapd-start sta-join adapter-info /rootfs/
COPY hostapd.conf /rootfs/etc/hostapd/hostapd.conf
RUN chmod 755 /rootfs/init /rootfs/stop /rootfs/hostapd-start \
    /rootfs/sta-join /rootfs/adapter-info

FROM debian:trixie AS pack

RUN apt-get update \
    && apt-get install -y --no-install-recommends cpio \
    && rm -rf /var/lib/apt/lists/*
COPY --from=rootfs /rootfs /rootfs
RUN cd /rootfs \
    && find . -print0 | cpio --null -o -H newc --quiet | gzip -6 > /initramfs.cpio.gz

FROM scratch
COPY --from=pack /initramfs.cpio.gz /
