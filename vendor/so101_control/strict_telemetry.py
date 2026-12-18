"""Additional read validation for the locally installed Feetech SDK.

Rejects incomplete/out-of-order status packets and preserves hardware error
bits before the SDK GroupSyncRead can discard them. No retries, writes, fault
clearing or filter that treats bad data as healthy is performed here.
"""
from collections import deque
import time


class TelemetryIntegrityError(RuntimeError):
    def __init__(self, message, *, packet=None, expected=None):
        super().__init__(message)
        self.diagnostic = {'packet': packet, 'expected_read': expected}


def install_strict_reads(bus):
    handler = bus.packet_handler
    if getattr(handler, '_tube_strict_reads_installed', False):
        return
    expected = {'read': None}
    original_rx = handler.rxPacket
    original_read_rx = handler.readRx
    original_read_txrx = handler.readTxRx
    handler._recent_read_packets = deque(maxlen=128)

    def rx_packet(port):
        packet, comm = original_rx(port)
        request = expected['read']
        if request is not None:
            handler._recent_read_packets.append({
                'monotonic_s': time.monotonic(), 'expected_read': request,
                'packet': list(packet or []), 'comm': comm})
        if comm == 0 and request is not None:
            motor_id, payload_length = request
            data = list(packet)
            if (len(data) != payload_length + 6 or len(data) < 6
                or data[2] != motor_id or data[3] != payload_length + 2):
                raise TelemetryIntegrityError(
                    'Servo read response has an unexpected ID or payload length',
                    packet=data, expected=request)
            if data[4] != 0:
                raise TelemetryIntegrityError(
                    f'Servo {motor_id} reported hardware error bits {data[4]}',
                    packet=data, expected=request)
        return packet, comm

    def read_rx(port, motor_id, length):
        previous = expected['read']
        expected['read'] = (motor_id, length)
        try:
            return original_read_rx(port, motor_id, length)
        finally:
            expected['read'] = previous

    def read_txrx(port, motor_id, address, length):
        previous = expected['read']
        expected['read'] = (motor_id, length)
        try:
            return original_read_txrx(port, motor_id, address, length)
        finally:
            expected['read'] = previous

    handler.rxPacket = rx_packet
    handler.readRx = read_rx
    handler.readTxRx = read_txrx
    handler._tube_strict_reads_installed = True
