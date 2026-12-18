"""Read-only, strict-feedback and configuration snapshot; valid with STOP set."""
from dataclasses import asdict
import fcntl
import json
import time

import guarded_so101 as g
import bounded_servo_tuning as tuning
from coherent_telemetry import read_feedback
from control_policy import make_robot_config

lock=(g.ROOT/'arm.lock').open('a+')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
robot=g.SOFollower(make_robot_config(port=g.PORT,id='my_awesome_follower_arm',
    use_degrees=True,disable_torque_on_disconnect=False,cameras={}))
bus=robot.bus
g.install_strict_reads(bus)
tuning.add_registers(bus)
report={'unix_s':time.time(),'writes':False,'STOP_present':(g.ROOT/'STOP').exists()}
try:
    bus.connect()
    report['feedback']=read_feedback(bus)
    report['registers']={}
    for reg in ['Torque_Enable','Goal_Position','P_Coefficient','D_Coefficient',
                'I_Coefficient','Integral_Limit','Goal_Velocity','Acceleration',
                'Operating_Mode','Lock','Phase','Torque_Limit','Max_Torque_Limit',
                'Protection_Current','Overload_Torque','Protection_Time',
                'Unloading_Condition','Max_Temperature_Limit','Min_Voltage_Limit',
                'Max_Voltage_Limit']:
        report['registers'][reg]=g.read_many(bus,reg)
    report['actual_calibration']={n:asdict(c) for n,c in bus.read_calibration().items()}
    report['calibration_matches']=bus.is_calibrated
    report['normalized_position']=bus.sync_read('Present_Position')
    report['result']='read-only snapshot completed'
except BaseException as exc:
    report.update(result='read-only snapshot failed',error=str(exc))
    raise
finally:
    if bus.is_connected:bus.disconnect(disable_torque=False)
    path=g.ROOT/f'state-readonly-{time.time_ns()}.json'
    path.write_text(json.dumps(report,indent=2))
    print(json.dumps({'report':str(path),**report}),flush=True)
    fcntl.flock(lock,fcntl.LOCK_UN)
    lock.close()
