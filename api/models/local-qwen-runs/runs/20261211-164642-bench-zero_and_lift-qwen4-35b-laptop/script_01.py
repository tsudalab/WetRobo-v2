from hub.motion import Arm
import numpy as np, time

arm = Arm("arm1")
arm.go_zero()
print("after go_zero, ee =", arm.ee())
start = arm.ee().copy()

res = arm.move_by(0, 0, 0.050)
print("commanded +50 mm along down-axis? -> move_by(0,0,0.050); residual:", res)
up = arm.ee()
print("ee after raise:", up)
time.sleep(2.0)
arm.hold()
print("ee after 2 s hold:", arm.ee())

res2 = arm.move_by(0, 0, -0.050)
print("commanded -50 mm; residual:", res2)
end = arm.ee()
print("ee after lower:", end)

print("start:", start)
print("raised:", up)
print("end:", end)
print("raise delta (mm):", (up - start) * 1000)
print("return delta (mm):", (end - up) * 1000)
print("net delta (mm):", (end - start) * 1000)