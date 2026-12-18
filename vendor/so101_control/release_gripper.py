"""Release only the empty gripper for the user-requested manual check.

Requires the STOP marker and exclusive bus access. Leaves STOP in place and
does not re-enable any motor. All other motors remain enabled and holding.
"""
import fcntl
import json
import time

import guarded_so101 as g
from coherent_telemetry import read_feedback
from control_policy import make_robot_config

lock=(g.ROOT/'arm.lock').open('a+')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
if not (g.ROOT/'STOP').exists():
    raise RuntimeError('STOP marker required before manual gripper check')
robot=g.SOFollower(make_robot_config(port=g.PORT,id='my_awesome_follower_arm',
    use_degrees=True,disable_torque_on_disconnect=False,cameras={}))
bus=robot.bus
g.install_strict_reads(bus)
report={'unix_s':time.time(),'purpose':'User requested gripper-only torque release for manual movement check',
        'protection_registers_changed':False}
try:
    bus.connect()
    report['before']=read_feedback(bus)
    before=g.read_many(bus,'Torque_Enable')
    goals=g.read_many(bus,'Goal_Position')
    if any(before[n]!=1 for n in g.NAMES[:-1]):
        raise RuntimeError('Other joints must already be enabled and holding')
    bus.write('Torque_Enable','gripper',0,normalize=False)
    after=g.read_many(bus,'Torque_Enable')
    if after['gripper']!=0 or any(after[n]!=before[n] for n in g.NAMES[:-1]):
        raise RuntimeError('Torque readback did not match gripper-only release')
    if g.read_many(bus,'Goal_Position')!=goals:
        raise RuntimeError('Holding goals changed unexpectedly')
    report.update(result='gripper torque off; all five arm joints remain enabled',
                  torque_enable=after,after=read_feedback(bus),holding_goals=goals)
except BaseException as exc:
    report['error']=str(exc)
    raise
finally:
    if bus.is_connected:bus.disconnect(disable_torque=False)
    path=g.ROOT/f'gripper-release-{time.time_ns()}.json'
    path.write_text(json.dumps(report,indent=2))
    print(json.dumps({'report':str(path),'result':report.get('result'),'error':report.get('error'),
                      'torque_enable':report.get('torque_enable')}),flush=True)
    fcntl.flock(lock,fcntl.LOCK_UN)
    lock.close()
