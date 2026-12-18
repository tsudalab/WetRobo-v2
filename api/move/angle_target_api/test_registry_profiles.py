"""Verify real arm selection cannot be shadowed by templates, 2026-10-21.

Read-only registry tests; imports no motion client and never acquires a lease.
"""
import importlib.util
import json
from pathlib import Path
import pytest

HUB = Path(__import__('os').environ.get('WETROBO_HUB_ROOT') or next(p for p in Path(__file__).resolve().parents if (p / 'hub' / 'registry.py').is_file()))   # the hub, wherever this file sits in it
spec = importlib.util.spec_from_file_location('registry_under_test', HUB/'hub/registry.py')
registry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(registry)


def write_profile(root, filename, **fields):
    (root/'site'/'arms').mkdir(parents=True, exist_ok=True)       # where the hub keeps arm profiles (site/arms)
    (root/'site'/'arms'/filename).write_text(json.dumps(fields))


def test_example_does_not_replace_piper(tmp_path, monkeypatch):
    write_profile(tmp_path, 'arm1.json', name='arm1', rpc_port=8081)
    write_profile(tmp_path, 'so101.example.json', name='arm1', driver='so101')
    monkeypatch.setattr(registry, 'ROOT', tmp_path)
    monkeypatch.setattr(registry, 'devices', lambda: {'cameras': {'test-camera': {}}})
    assert registry.arms() == [dict(name='arm1', rpc_port=8081, cameras=['test-camera'])]


def test_installed_so101_is_still_supported(tmp_path, monkeypatch):
    write_profile(tmp_path, 'arm1.json', name='arm1', driver='so101')
    monkeypatch.setattr(registry, 'ROOT', tmp_path)
    assert registry.arms()[0]['driver'] == 'so101'


def test_duplicate_real_profiles_fail_closed(tmp_path, monkeypatch):
    write_profile(tmp_path, 'arm1.json', name='arm1', rpc_port=8081)
    write_profile(tmp_path, 'other.json', name='arm1', driver='so101')
    monkeypatch.setattr(registry, 'ROOT', tmp_path)
    with pytest.raises(ValueError, match='Duplicate arm name'):
        registry.arms()
