#!/usr/bin/env bash
# Restart hung candleLight USB-CAN adapters without unplugging them (firstbench, 2026-12-11).
#
# A USB reset (usbreset) re-enumerates an adapter but does not restart its chip, so one whose CAN side hung
# (19:12:53, arm1-3: nothing received, frames stuck unsent, no error reported) stays hung. DFU detach restarts the
# chip into the STM32 ROM bootloader; DfuSe "leave" then starts the adapter's own firmware again: the same as a power
# cycle. The udev rule /etc/udev/rules.d/80-wetrobo-can.rules brings the interface up at 1 Mbit/s when it reappears,
# and coned (found by the adapter's serial) restarts the arm's server.
#
#   sudo apt-get install -y dfu-util                           (once)
#   sudo bash admin/site/restart_can_adapters.sh 1-4.4               one adapter, by its USB port path
#   sudo bash admin/site/restart_can_adapters.sh 1-5.4.4.3 1-5.4.4.4
#
# Port paths: ip -details link show type can | grep -o 'parentdev [^ ]*'   (parentdev 1-4.4:1.0 -> 1-4.4)
set -u
[ "$(id -u)" = 0 ] || { echo "run it with sudo"; exit 1; }
command -v dfu-util >/dev/null || { echo "dfu-util is not installed: sudo apt-get install -y dfu-util"; exit 1; }
[ $# -gt 0 ] || { echo "give the USB port path of each adapter, e.g. 1-4.4"; exit 1; }

id_of() { echo "$(cat /sys/bus/usb/devices/$1/idVendor 2>/dev/null):$(cat /sys/bus/usb/devices/$1/idProduct 2>/dev/null)"; }
wait_for() {                                   # port, vid:pid, seconds
  local i
  for i in $(seq 1 $(( $3 * 2 ))); do [ "$(id_of "$1")" = "$2" ] && return 0; sleep 0.5; done
  return 1
}

for p in "$@"; do
  echo "== $p: $(id_of "$p") serial $(cat /sys/bus/usb/devices/$p/serial 2>/dev/null)"
  case "$(id_of "$p")" in
    1d50:606f|0483:df11) ;;
    *) echo "   not a candleLight adapter or its bootloader; skipped"; continue ;;
  esac
  if [ "$(id_of "$p")" = "1d50:606f" ]; then
    dfu-util -p "$p" -d 1d50:606f -e 2>&1 | tail -2
    if ! wait_for "$p" 0483:df11 10; then
      echo "   did not enter the bootloader (now $(id_of "$p")); next adapter"
      continue
    fi
    echo "   in the bootloader: the chip has restarted"
  fi
  out="/tmp/candlelight-${p}.bin"
  rm -f "$out"
  dfu-util -p "$p" -d 0483:df11 -a 0 -s 0x08000000:leave -U "$out" -Z 4 2>&1 | tail -2    # read 4 bytes, then start
  rm -f "$out"
  if wait_for "$p" 1d50:606f 15; then
    sleep 3
    ifc=$(ls "/sys/bus/usb/devices/$p/$p:1.0/net" 2>/dev/null | head -1)
    echo "   back: $(id_of "$p"), interface ${ifc:-?} $(cat "/sys/class/net/${ifc:-none}/operstate" 2>/dev/null)"
  else
    echo "   NOT back yet (now $(id_of "$p"))"
  fi
done
