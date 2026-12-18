"""Persisted SO-101 action policy shared by operational and diagnostic runners."""
import json
from pathlib import Path

from lerobot.robots.so_follower.config_so_follower import SOFollowerRobotConfig

POLICY_PATH = Path(__file__).with_name('control_policy.json')


def read_policy():
    return json.loads(POLICY_PATH.read_text())


def make_robot_config(**kwargs):
    policy = read_policy()
    return SOFollowerRobotConfig(max_relative_target=policy['max_relative_target'], **kwargs)
