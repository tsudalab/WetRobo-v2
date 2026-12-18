"""Read-only check of temperature via both individual and block reads."""
import argparse,fcntl,json,time
import guarded_so101 as g
from control_policy import make_robot_config
from coherent_telemetry import read_feedback

p=argparse.ArgumentParser()
p.add_argument('--count',type=int,default=40)
p.add_argument('--period',type=float,default=.25)
args=p.parse_args()
if not 1 <= args.count <= 1000 or not .02 <= args.period <= 1:
    raise ValueError('Invalid diagnostic sampling request')
lock=(g.ROOT/'arm.lock').open('a+')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
robot=g.SOFollower(make_robot_config(port=g.PORT,id='my_awesome_follower_arm',use_degrees=True,disable_torque_on_disconnect=False,cameras={}))
bus=robot.bus
g.install_strict_reads(bus)
report={'unix_s':time.time(),'writes':False,'samples':[],'packets':[],
        'requested_count':args.count,'requested_period_s':args.period}
original_rx=bus.packet_handler.rxPacket

def record_rx(port):
    packet,comm=original_rx(port)
    report['packets'].append({'t':time.time(),'packet':list(packet),'comm':comm})
    return packet,comm

bus.packet_handler.rxPacket=record_rx
try:
    bus.connect()
    for i in range(args.count):
        tick=time.monotonic()
        block=read_feedback(bus)
        direct={n:bus.read('Present_Temperature',n,normalize=False) for n in g.NAMES}
        report['samples'].append({'unix_s':time.time(),'block':block,'direct_temperature':direct})
        if i%max(10,args.count//4)==0: print(json.dumps({'block_temperature':block['Present_Temperature'],'direct_temperature':direct,'status':block['Status']}),flush=True)
        time.sleep(max(0,args.period-(time.monotonic()-tick)))
finally:
    if bus.is_connected:bus.disconnect(disable_torque=False)
    path=g.ROOT/f'telemetry-readonly-{time.time_ns()}.json';path.write_text(json.dumps(report,indent=2))
    print(json.dumps({'report':str(path),'sample_count':len(report['samples'])}),flush=True)
    fcntl.flock(lock,fcntl.LOCK_UN);lock.close()
