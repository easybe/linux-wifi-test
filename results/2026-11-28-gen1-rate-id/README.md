# Gen1 rate ID fix with 802.11g clients

Compares the rtl8xxxu driver before and after the AP mode fixes on an
RTL8188CU. The old driver reproduces the low TX throughput described in
c7df1ba492b5 ("wifi: rtl8xxxu: Fix low gen1 TX throughput in AP mode"), but
only with an 802.11g client. With an 802.11n client, both drivers perform the
same.

## Setup

- Adapter: Edimax 0x7392:0x7811, RTL8188CU, 1T1R, USB passthrough to QEMU.
- Kernel: Linux 7.4-rc4 at ba8ac5517654.
- Old driver: rtl8xxxu from 7cd8495c0f16, built as an external module with
  `./build-driver.sh 7cd8495c0f16`.
- New driver: rtl8xxxu from ba8ac5517654. It contains these commits on top of
  the old driver:

      ba8ac5517654 wifi: rtl8xxxu: Fix maximum number of stations in AP mode
      c7df1ba492b5 wifi: rtl8xxxu: Fix low gen1 TX throughput in AP mode
      b7f8ba2c18bb wifi: rtl8xxxu: Fix AIFS being too short
      20f6af6d0435 wifi: rtl8xxxu: Make sure TX rate is reported in AP mode
      d4c92a5ec16f wifi: rtl8xxxu: Add rtl8xxxu_calc_rate_params()
      d275d1095393 wifi: rtl8xxxu: Use macid in rtl8xxxu_fill_txdesc_v1()
      31ecf6b86346 wifi: rtl8xxxu: Use macid in rtl8xxxu_update_rate_mask()

- AP: hostapd, channel 6, no security. `HT=1` runs the AP with 802.11n.
  `HT=0` sets `ieee80211n=0`, so the Mac connects as an 802.11g station.
- Client: the Mac's built-in wifi, signal about -45 dBm.
  The channel is shared with other networks.
- Each run is `DRIVER=... HT=... ./run-test.sh` with 30 s of iperf3 TCP per
  direction. "Mac to VM" means the adapter receives. "VM to Mac" means the
  adapter transmits.
- Three rounds. Each round runs all four combinations in a row.

## Results

Throughput in Mbit/s, iperf3 receiver side.

| Driver | Client | Direction | Round 1 | Round 2 | Round 3 | Mean |
|--------|--------|-----------|--------:|--------:|--------:|-----:|
| old    | 11n    | Mac to VM |    43.8 |    45.9 |    33.1 | 40.9 |
| new    | 11n    | Mac to VM |    48.0 |    46.9 |    38.1 | 44.3 |
| old    | 11n    | VM to Mac |    28.4 |    26.9 |    23.9 | 26.4 |
| new    | 11n    | VM to Mac |    37.9 |    26.1 |    21.6 | 28.5 |
| old    | 11g    | Mac to VM |    7.21 |    8.18 |    6.19 |  7.2 |
| new    | 11g    | Mac to VM |    11.3 |    14.8 |    11.6 | 12.6 |
| old    | 11g    | VM to Mac |   0.594 |   0.629 |   0.559 | 0.59 |
| new    | 11g    | VM to Mac |    17.1 |    18.4 |    15.5 | 17.0 |

Raw data per run is in `<driver>-ht<0|1>-<round>-*`:

- `test.txt` is the test output with the per-second iperf3 intervals.
- `rate-upload.txt` and `rate-download.txt` are the station statistics
  during each transfer.
- `console.log` is the VM console.

## Findings

With an 802.11g client, the old driver transmits at 0.59 Mbit/s. The new
driver reaches 17.0 Mbit/s, about 29 times more. The spread between rounds is
small, so this is not noise. The old driver delivers about 128 KBytes per
second with an empty interval every two or three seconds. iperf3 counts only
0 or 1 TCP retransmits per run, so the link stalls rather than losing
packets.

The Mac to VM direction also improves with an 802.11g client, from 7.2 to
12.6 Mbit/s. The adapter only sends TCP ACKs in this direction, and slow ACKs
limit the Mac's sending rate.

With the old driver and an 802.11g client, `iw station dump` shows the tx
bitrate as "(unknown)". The new driver shows 54.0 MBit/s. The rx bitrate is
48 to 54 MBit/s in both cases, which confirms that the Mac is connected
without HT.

With an 802.11n client, the two drivers show no significant difference. The
spread between rounds (for example 21.6 to 37.9 Mbit/s for the new driver) is
larger than the difference between the means. The tx bitrate is MCS 7 with
both drivers.

This matches the code. The old driver always sets rate ID 0
(`RATR_INX_WIRELESS_NGB`) for gen1 chips. This ID is correct for 802.11n
stations, which is why the fix does not change anything with an 802.11n
client. An 802.11g station needs a different rate ID. That is why earlier
tests with an 802.11n client did not reproduce the issue.

The other commits are not visible in this test. The AIFS fix matters only with
more contention, and the station limit fix only with many clients.

## Adapter crash

After round 1, the adapter stopped responding at 13:26:03, when the test
killed QEMU. macOS cancelled a pending request on the bulk-out endpoint 0x03
and reset the device. The device did not answer `SET_ADDRESS` after the reset:

    AppleUSBXHCICommandRing::setAddress: completed with result code 25
    AppleUSB20HubPort::resetAndCreateDevice: failed to address device, disabling port
    AppleUSBHostPort::disconnect: persistent enumeration failures

The adapter appeared again at 16:14 on a different USB port. The same
pending request was cancelled after an old driver run at 13:23:48, but the
device recovered then. So the crash is not tied to one driver. Rounds 2 and 3
ran after the adapter came back and did not trigger it again.
