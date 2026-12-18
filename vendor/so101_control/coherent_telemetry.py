"""One validated STS feedback block per motor, including status and temperature."""
import time
from strict_telemetry import TelemetryIntegrityError

FIELDS = {
    'Present_Position': (0, 2), 'Present_Velocity': (2, 2),
    'Present_Load': (4, 2), 'Present_Voltage': (6, 1),
    'Present_Temperature': (7, 1), 'Status': (9, 1),
    'Moving': (10, 1), 'Feedback_Goal_Position': (11, 2),
    'Present_Current': (13, 2),
}


def read_feedback(bus):
    started = time.monotonic()
    raw = {field: {} for field in FIELDS}
    for name, motor in bus.motors.items():
        payload, comm, error = bus.packet_handler.readTxRx(bus.port_handler, motor.id, 56, 15)
        if comm != 0 or error != 0 or len(payload) != 15:
            raise TelemetryIntegrityError(
                f'Invalid feedback block from {name}: comm={comm}, error={error}',
                packet=list(payload), expected=(motor.id, 15))
        for field, (offset, size) in FIELDS.items():
            raw[field][motor.id] = int.from_bytes(bytes(payload[offset:offset+size]), 'little')
    result = {}
    for field, values in raw.items():
        decoder_field = 'Goal_Position' if field == 'Feedback_Goal_Position' else field
        decoded = bus._decode_sign(decoder_field, values)
        result[field] = {bus._id_to_name(motor_id): value for motor_id, value in decoded.items()}
    if time.monotonic() - started > 0.20:
        raise TelemetryIntegrityError('Feedback acquisition exceeded 200 ms')
    return result
