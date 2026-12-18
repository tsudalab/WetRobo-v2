from hub.motion import Arm
import numpy as np, time

arm = Arm("arm1")
arm.go_zero()
start = arm.ee().copy()
print("start ee (m):", start)

res = arm.move_by(0, 0, 0.050)
print("commanded move_by(0,0,+0.050); residual:", res)
up = arm.ee()
print("ee after raise (m):", up)
time.sleep(2.0)
arm.hold()
print("ee after 2 s hold (m):", arm.ee())

res2 = arm.move_by(0, 0, -0.050)
print("commanded move_by(0,0,-0.050); residual:", res2)
end = arm.ee()
print("ee after lower (m):", end)

print("raise delta (mm):", (up - start) * 1000)
print("return delta (mm):", (end - up) * 1000)
print("net delta (mm):", (end - start) * 1000)