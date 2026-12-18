"""Rollout package for robot policy control and data collection.

partnerlab's copy (2026-11-07): the Piper policy controller is loaded only when asked for, so the
scene modules (scene_volume, semantic_scene_pipeline, ...) import without firstbench's hardware
layer (the repository's robot/ package and the Piper SDK), which this bench does not have.
"""

__all__ = ['PolicyController']


def __getattr__(name):
    if name == 'PolicyController':
        from .controller import PolicyController
        return PolicyController
    raise AttributeError(name)
