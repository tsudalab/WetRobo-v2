"""Read-only verification while position-command updates are suspended.

A cold-to-hot single sample is never silently replaced. Keep the event, require
hardware thermal unloading, and require a full second of healthy feedback. An
initially hot motor, rising baseline, repeated hot sample, hardware fault or
communication error fails closed. No position, torque or configuration writes.
"""
import time
import guarded_so101 as g


def confirm_temperature(bus, hardware, calibration, error, previous, events,
                        *, now=time.monotonic, sleep=time.sleep):
    event = {'trigger': str(error), 'trigger_feedback': error.diagnostic,
             'trigger_packets': list(getattr(bus.packet_handler, '_recent_read_packets', [])),
             'checks': [], 'result': 'not confirmed'}
    prior_count = len(events)
    events.append(event)
    if previous is None or prior_count >= 2:
        raise error
    hot = [n for n in g.NAMES if error.diagnostic['Present_Temperature'][n]
           >= hardware['Max_Temperature_Limit'][n]-10]
    if not hot or any(previous['Present_Temperature'][n] > hardware['Max_Temperature_Limit'][n]-20
                      or error.diagnostic['Present_Temperature'][n]-previous['Present_Temperature'][n] < 20
                      for n in hot):
        raise error
    if any(v != 0 for v in error.diagnostic['Status'].values()):
        raise error
    for n in hot:
        if not bus.read('Unloading_Condition', n, normalize=False) & 4:
            raise g.GuardStop('Hardware over-temperature unloading is not enabled')
    start = now()
    while True:
        # Any second high reading or other fault raises immediately. In
        # particular, this is not a retry loop that waits out a real overheat.
        checked = g.health(bus, hardware, calibration)
        direct = {n: bus.read('Present_Temperature', n, normalize=False) for n in hot}
        if any(t >= hardware['Max_Temperature_Limit'][n]-10 for n,t in direct.items()):
            raise g.TemperatureGuardStop('High temperature confirmed by individual register read',
                diagnostic={**checked, 'Present_Temperature':
                            {**checked['Present_Temperature'], **direct}})
        elapsed = now()-start
        event['checks'].append({'elapsed_s': elapsed,
                                'temperature_C': checked['Present_Temperature'],
                                'direct_temperature_C': direct,
                                'status': checked['Status']})
        if elapsed > 1.5:
            raise g.GuardStop('Temperature verification timed out')
        if elapsed >= 1.0 and len(event['checks']) >= 20:
            event.update(result='healthy after read-only pause', elapsed_s=elapsed)
            return checked
        sleep(.05)
