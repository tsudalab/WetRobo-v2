import argparse
import functools
import time
import numpy as np
import mink
import atexit
from pathlib import Path

from hub.rt.arm import ArmNode
from hub.rt.rpc import RPCServer


def require_initialization(func):
    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        if self.right_only and "left" in func.__name__:
            raise RuntimeError("Left arm is disabled by --right-only")
        if not self._initialized:
            print(f"Warning: {func.__name__} called before ConeE was initialized")
            return None
        return func(self, *args, **kwargs)
    return wrapper


class ConeE:
    def __init__(
        self, base_max_vel=np.array((1.0, 1.0, 1.57)), base_max_accel=np.array((1.0, 1.0, 1.57)), no_arms=False,
        right_only=False, native_right_gripper=False, hold_current=False, can_port="can_right",
        torque_scale=None, gripper_max_mm=None, gripper_effort_mnm=None,
    ):
        self._initialized = False
        self.no_arms = no_arms
        self.right_only = right_only
        self.hold_current = hold_current

        if not self.no_arms:
            _HERE = Path(__file__).parent
            if not self.right_only:
                self.left_arm = ArmNode(
                    can_port="can_left",
                    mjcf_path=(_HERE / "cone-e-description/robot-welded-base-and-lift.mjcf").as_posix(),
                    use_gripper=True,
                )
            self.right_arm = ArmNode(
                can_port=can_port,             # the arm's live CAN interface (hub/coned.py passes it)
                mjcf_path=(_HERE / "cone-e-description/robot-welded-base-and-lift.mjcf").as_posix(),
                is_left_arm=False,
                use_gripper=True,
                native_gripper=native_right_gripper,
                torque_scale=torque_scale,
                gripper_max_travel_um=int(round(gripper_max_mm * 1000)) if gripper_max_mm else None,
                gripper_effort_mNm=int(gripper_effort_mnm) if gripper_effort_mnm else None,
            )

    def init(self):
        if self._initialized:
            print("Warning: ConeE already initialized")
            return

        if not self.no_arms:
            if not self.right_only:
                self.left_arm.init()
            self.right_arm.init(hold_current=True) if self.hold_current else self.right_arm.init()

        self._initialized = True

    # ----------------------------------------------------------------------
    # Base and lift (all disabled)
    # ----------------------------------------------------------------------
    @require_initialization
    def set_base_velocity(self, velocity: np.ndarray):
        print("Warning: set_base_velocity() called but base is disabled")

    @require_initialization
    def set_base_position(self, position: np.ndarray):
        print("Warning: set_base_position() called but base is disabled")

    @require_initialization
    def set_lift_position(self, position: np.ndarray):
        print("Warning: set_lift_position() called but base is disabled")

    @require_initialization
    def get_lift_position(self) -> float:
        print("Warning: get_lift_position() called but base is disabled")
        return 0.0

    # ----------------------------------------------------------------------
    # Left arm
    # ----------------------------------------------------------------------
    @require_initialization
    def set_left_joint_target(
        self, joint_target: np.ndarray, gripper_target: float | None = None, preview_time: float = 0.1
    ):
        self.left_arm.set_joint_target(joint_target, gripper_target, preview_time)

    @require_initialization
    def set_left_ee_target(self, ee_target: mink.SE3, gripper_target: float | None = None, preview_time: float = 0.1):
        self.left_arm.set_ee_target(ee_target, gripper_target, preview_time)

    @require_initialization
    def set_left_gain(self, kp: np.ndarray, kd: np.ndarray):
        self.left_arm.set_gain(kp, kd)

    @require_initialization
    def tuck_left_arm(self):
        self.left_arm.tuck_arms()

    @require_initialization
    def tuck_right_arm(self):
        self.right_arm.tuck_arms()

    @require_initialization
    def open_left_gripper(self):
        self.left_arm.open_gripper()

    @require_initialization
    def open_right_gripper(self):
        self.right_arm.open_gripper()

    @require_initialization
    def close_left_gripper(self):
        self.left_arm.close_gripper()

    @require_initialization
    def close_right_gripper(self):
        self.right_arm.close_gripper()

    @require_initialization
    def home_left_arm(self, gripper_target: float = 1.0):
        self.left_arm.home(gripper_target)

    @require_initialization
    def get_left_ee_pose(self) -> mink.SE3:
        return self.left_arm.get_ee_pose()

    @require_initialization
    def get_left_joint_positions(self) -> np.ndarray:
        return self.left_arm.get_joint_positions()

    @require_initialization
    def get_left_gripper_exact(self) -> float:
        """Get left gripper position as open ratio (0.0=closed, 1.0=open)."""
        if self.left_arm.gripper is not None:
            return self.left_arm.gripper.get_open_ratio()
        return 0.0

    # ----------------------------------------------------------------------
    # Right arm
    # ----------------------------------------------------------------------
    @require_initialization
    def set_right_joint_target(
        self, joint_target: np.ndarray, gripper_target: float | None = None, preview_time: float = 0.1
    ):
        self.right_arm.set_joint_target(joint_target, gripper_target, preview_time)

    @require_initialization
    def set_right_ee_target(self, ee_target: mink.SE3, gripper_target: float | None = None, preview_time: float = 0.1):
        self.right_arm.set_ee_target(ee_target, gripper_target, preview_time)

    @require_initialization
    def set_right_gain(self, kp: np.ndarray, kd: np.ndarray):
        self.right_arm.set_gain(kp, kd)

    @require_initialization
    def home_right_arm(self):
        self.right_arm.home()

    @require_initialization
    def get_right_ee_pose(self) -> mink.SE3:
        return self.right_arm.get_ee_pose()

    @require_initialization
    def get_right_joint_positions(self) -> np.ndarray:
        return self.right_arm.get_joint_positions()

    @require_initialization
    def get_right_joint_torque(self) -> np.ndarray:
        """Read right-arm driver torque estimates in Nm, without commanding motion."""
        return self.right_arm.get_joint_torque()

    @require_initialization
    def get_right_gripper_effort(self) -> int | None:
        """How hard the right gripper squeezes, in 0.001 N m at its motor (None without a native gripper)."""
        return getattr(self.right_arm.gripper, "effort_mNm", None)

    @require_initialization
    def set_right_gripper_effort(self, effort_mNm: float) -> int:
        """Set how hard the right gripper squeezes (0-5000) and apply it at the current target. A smooth tube that
        another arm twists needs about 4000; the default 1000 lets it turn in the fingers."""
        return self.right_arm.gripper.set_effort(effort_mNm)

    def get_right_gripper_exact(self) -> float:
        """Get right gripper position as open ratio (0.0=closed, 1.0=open)."""
        if self.right_arm.gripper is not None:
            return self.right_arm.gripper.get_open_ratio()
        return 0.0

    # ----------------------------------------------------------------------
    # Rest positions (for rollout controller 'h' key)
    # ----------------------------------------------------------------------
    @require_initialization
    def rest_left_arm(self):
        """Move left arm to a safe resting position on the table."""
        self.left_arm.home(gripper_target=1.0)

    @require_initialization
    def rest_right_arm(self):
        """Move right arm to a safe resting position on the table."""
        self.right_arm.home(gripper_target=1.0)

    # ----------------------------------------------------------------------
    # Jacobian (for manipulability calculation)
    # ----------------------------------------------------------------------
    @require_initialization
    def get_left_jacobian(self) -> np.ndarray:
        """Get left arm Jacobian matrix."""
        q = self.left_arm.get_joint_positions()
        self.left_arm.ik_solver.update_configuration(q)
        return self.left_arm.ik_solver.get_jacobian()

    @require_initialization
    def get_right_jacobian(self) -> np.ndarray:
        """Get right arm Jacobian matrix."""
        q = self.right_arm.get_joint_positions()
        self.right_arm.ik_solver.update_configuration(q)
        return self.right_arm.ik_solver.get_jacobian()


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Start a ConeE RPC server so remote clients can teleoperate the robot.")
    parser.add_argument("--host", default="0.0.0.0", help="Host address to bind (default: 0.0.0.0).")
    parser.add_argument("--port", default=8081, type=int, help="Port to listen on (default: 8081).")
    parser.add_argument("--native-right-gripper", action="store_true")
    parser.add_argument("--hold-current", action="store_true", help="Initialize right arm without homing")
    parser.add_argument("--right-only", action="store_true", help="Never construct or access the left arm.")
    parser.add_argument("--can-port", default="can_right", help="CAN interface of the (right) arm (default can_right).")
    parser.add_argument("--gripper-max-mm", type=float, default=None,
                        help="the native gripper's full opening in mm (default 70, the stock gripper; 100 for the 2026 "
                             "grippers, operator 2026-12-01)")
    parser.add_argument("--gripper-effort-mnm", type=int, default=None,
                        help="how hard the native gripper squeezes at start, 0-5000 in 0.001 N m (default 1000); "
                             "set_right_gripper_effort changes it while running")
    parser.add_argument("--torque-scale", default="auto",
                        help="Per-joint feed-forward torque factor for piperlib: 'auto' (from the arm's firmware, "
                             "hub/rt/firmware.py) or six comma-separated numbers.")
    parser.add_argument(
        "--no-arms",
        action="store_true",
        help="Skip initializing the Piper arms. Useful for smoke tests on machines without hardware.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None):
    args = _parse_args(argv)
    torque_scale = None
    if not args.no_arms:
        from hub.rt import firmware
        if args.torque_scale == "auto":
            fw = firmware.read_firmware(args.can_port)
            torque_scale, why = firmware.torque_scale_for(fw)
        else:
            torque_scale, why = firmware.parse_scale(args.torque_scale), "given with --torque-scale"
        print(f"Torque factor for {args.can_port}: {torque_scale} ({why})", flush=True)
    cone = ConeE(no_arms=args.no_arms, right_only=args.right_only, native_right_gripper=args.native_right_gripper,
                 hold_current=args.hold_current, can_port=args.can_port, torque_scale=torque_scale,
                 gripper_max_mm=args.gripper_max_mm, gripper_effort_mnm=args.gripper_effort_mnm)
    rpc_server = RPCServer(cone, args.host, args.port, threaded=False)
    stop_callback = rpc_server.stop
    atexit.register(stop_callback)

    mode_desc = "without arm hardware" if args.no_arms else (
        "with right arm only" if args.right_only else "with full hardware control"
    )
    print(f"ConeE RPC server listening on {args.host}:{args.port} ({mode_desc}).")
    print("Press Ctrl+C to exit.")

    try:
        rpc_server.start()
    except KeyboardInterrupt:
        print("\nKeyboard interrupt received, stopping ConeE RPC server.")
    finally:
        stop_callback()
        if hasattr(atexit, "unregister"):
            atexit.unregister(stop_callback)


if __name__ == "__main__":
    main()
