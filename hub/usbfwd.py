"""Forward a TCP port on this machine to a TCP port on an iPhone over its USB cable (usbmuxd), like iproxy.

    python3 hub/usbfwd.py --udid 00008101-0000000000000001 --device-port 8081 --local-port 18091 [--probe]

--probe connects once and reports whether something on the phone answers that port. No Wi-Fi is used, and the
forwarded port listens on 127.0.0.1 only. firstbench, 2026-12-01: the microscope iPhone (an iPhone 11, no LiDAR)
streams its back camera with the IP Camera Lite app; hub/camd.py runs `serve` in a thread for a camera registered
with "usb_forward" (iproxy is not installed, and installing it needs root).
"""
import argparse, plistlib, socket, struct, threading, sys

MUX = "/var/run/usbmuxd"

def mux_request(sock, payload: dict, tag: int) -> dict:
    body = plistlib.dumps(payload)
    sock.sendall(struct.pack("<IIII", 16 + len(body), 1, 8, tag) + body)
    head = b""
    while len(head) < 16:
        part = sock.recv(16 - len(head))
        if not part:
            raise ConnectionError("usbmuxd closed the connection")
        head += part
    length = struct.unpack("<IIII", head)[0]
    data = b""
    while len(data) < length - 16:
        data += sock.recv(length - 16 - len(data))
    return plistlib.loads(data)

def device_id(udid: str) -> int:
    s = socket.socket(socket.AF_UNIX); s.connect(MUX)
    try:
        reply = mux_request(s, {"MessageType": "ListDevices", "ClientVersionString": "usbfwd", "ProgName": "usbfwd"}, 1)
    finally:
        s.close()
    wanted = udid.replace("-", "").upper()
    for d in reply.get("DeviceList", []):
        p = d.get("Properties", {})
        if p.get("SerialNumber", "").replace("-", "").upper() == wanted and p.get("ConnectionType") == "USB":
            return d["DeviceID"]
    raise ConnectionRefusedError(f"iPhone {udid} is not connected over USB")

def connect(dev: int, port: int) -> socket.socket:
    s = socket.socket(socket.AF_UNIX); s.connect(MUX)
    reply = mux_request(s, {"MessageType": "Connect", "ClientVersionString": "usbfwd", "ProgName": "usbfwd",
                            "DeviceID": dev, "PortNumber": socket.htons(port)}, 2)
    if reply.get("Number") != 0:
        s.close()
        raise ConnectionRefusedError(f"nothing answers port {port} on the phone (usbmuxd result {reply.get('Number')})")
    return s

def pipe(a, b):
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    finally:
        for x in (a, b):
            try:
                x.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

def serve(udid: str, device_port: int, local_port: int, log=print) -> None:
    """Accept on 127.0.0.1:local_port for ever and pipe each connection to the phone's port over USB."""
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", local_port)); srv.listen(8)
    log(f"127.0.0.1:{srv.getsockname()[1]} -> {udid} port {device_port} over USB")
    while True:
        c, _ = srv.accept()
        try:
            r = connect(device_id(udid), device_port)
        except (ConnectionRefusedError, OSError) as exc:
            log(str(exc)); c.close(); continue
        threading.Thread(target=pipe, args=(c, r), daemon=True).start()
        threading.Thread(target=pipe, args=(r, c), daemon=True).start()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--udid", required=True); ap.add_argument("--device-port", type=int, required=True)
    ap.add_argument("--local-port", type=int, default=0); ap.add_argument("--probe", action="store_true")
    a = ap.parse_args()
    dev = device_id(a.udid)
    if a.probe:
        try:
            connect(dev, a.device_port).close(); print(f"port {a.device_port} on the phone answers"); return 0
        except ConnectionRefusedError as exc:
            print(exc); return 1
    serve(a.udid, a.device_port, a.local_port, log=lambda m: print(m, flush=True))


if __name__ == "__main__":
    sys.exit(main())
