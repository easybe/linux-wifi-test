# Builds the VM initramfs from Alpine Linux.
# Build it with build-rootfs.sh.
FROM alpine:3.22 AS rootfs

RUN apk add --no-cache \
        dnsmasq hostapd iperf3 iproute2 iw linux-firmware-ath9k_htc \
        linux-firmware-rtlwifi tcpdump wireless-regdb

COPY init stop /
COPY hostapd.conf /etc/hostapd/hostapd.conf
RUN chmod 755 /init /stop

FROM alpine:3.22 AS pack

RUN apk add --no-cache cpio gzip
COPY --from=rootfs / /rootfs
RUN cd /rootfs \
    && rm -rf .dockerenv \
    && find . -print0 | cpio --null -o -H newc --quiet | gzip -6 > /initramfs.cpio.gz

FROM scratch
COPY --from=pack /initramfs.cpio.gz /
