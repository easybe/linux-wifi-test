# Driver settings, sourced by build-driver.sh and run-vm.sh.
# Also sources arch.sh.
#
# DRIVER selects the driver under test:
#
# - rtl8xxxu (default)
# - rtl8192cu, the rtlwifi driver for RTL8192CU and RTL8188CU
# - ath9k_htc, for the AR9271 adapters of the client and the sniffer VM
#
# DRIVER_DIR is the driver's directory in the Linux tree.
# DRIVER_MODULES lists the modules relative to DRIVER_DIR, in load order.
# DRIVER_IDS is the source file with the driver's USB device table.

. ./arch.sh

DRIVER=${DRIVER:-rtl8xxxu}

case $DRIVER in
rtl8xxxu)
    DRIVER_DIR=drivers/net/wireless/realtek/rtl8xxxu
    DRIVER_MODULES=rtl8xxxu.ko
    DRIVER_IDS=$DRIVER_DIR/core.c
    ;;
rtl8192cu)
    DRIVER_DIR=drivers/net/wireless/realtek/rtlwifi
    DRIVER_MODULES="rtlwifi.ko rtl_usb.ko rtl8192c/rtl8192c-common.ko rtl8192cu/rtl8192cu.ko"
    DRIVER_IDS=$DRIVER_DIR/rtl8192cu/sw.c
    ;;
ath9k_htc)
    DRIVER_DIR=drivers/net/wireless/ath
    DRIVER_MODULES="ath.ko ath9k/ath9k_hw.ko ath9k/ath9k_common.ko ath9k/ath9k_htc.ko"
    DRIVER_IDS=$DRIVER_DIR/ath9k/hif_usb.c
    ;;
*)
    echo "Unknown driver $DRIVER. Use rtl8xxxu, rtl8192cu or ath9k_htc." >&2
    exit 1
    ;;
esac

# The archive from build-driver.sh. COMMIT selects the driver of another
# Linux commit.
COMMIT=${COMMIT:-}
DRIVER_ARCHIVE=$OUT/$DRIVER${COMMIT:+-$COMMIT}.cpio.gz
