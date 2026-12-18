import unittest
from types import SimpleNamespace

from scservo_sdk.group_sync_read import GroupSyncRead
from scservo_sdk.protocol_packet_handler import protocol_packet_handler
from scservo_sdk.scservo_def import COMM_SUCCESS, COMM_RX_CORRUPT

from strict_telemetry import install_strict_reads, TelemetryIntegrityError


def handler_for(packet, comm=COMM_SUCCESS):
    handler = protocol_packet_handler()
    handler.rxPacket = lambda port: (packet, comm)
    bus = SimpleNamespace(packet_handler=handler)
    install_strict_reads(bus)
    return handler


class ReadValidationTests(unittest.TestCase):
    def test_valid_temperature(self):
        handler = handler_for([255, 255, 1, 3, 0, 34, 217])
        self.assertEqual(handler.readRx(None, 1, 1), ([34], COMM_SUCCESS, 0))

    def test_ack_cannot_be_misread_as_252_degrees(self):
        handler = handler_for([255, 255, 1, 2, 0, 252])
        with self.assertRaises(TelemetryIntegrityError):
            handler.readRx(None, 1, 1)

    def test_longer_response_not_truncated(self):
        handler = handler_for([255, 255, 1, 4, 0, 64, 4, 182])
        with self.assertRaises(TelemetryIntegrityError):
            handler.readRx(None, 1, 1)

    def test_wrong_id_is_rejected(self):
        handler = handler_for([255, 255, 2, 3, 0, 34, 216])
        with self.assertRaises(TelemetryIntegrityError):
            handler.readRx(None, 1, 1)

    def test_group_read_does_not_discard_overheat_flag(self):
        handler = handler_for([255, 255, 1, 3, 4, 34, 213])
        group = GroupSyncRead(None, handler, 63, 1)
        group.addParam(1)
        with self.assertRaises(TelemetryIntegrityError):
            group.rxPacket()

    def test_transport_error_is_preserved(self):
        handler = handler_for([], COMM_RX_CORRUPT)
        self.assertEqual(handler.readRx(None, 1, 1)[1], COMM_RX_CORRUPT)

    def test_direct_read_also_rejects_missing_payload(self):
        handler = handler_for([255, 255, 1, 2, 0, 252])
        def exchange(port, packet):
            response, comm = handler.rxPacket(port)
            return response, comm, 0
        handler.txRxPacket = exchange
        with self.assertRaises(TelemetryIntegrityError):
            handler.readTxRx(None, 1, 63, 1)


if __name__ == '__main__':
    unittest.main()
