"""Profile restoration tests for one-shot commissioning, 2026-10-12."""
import json
from pathlib import Path
import tempfile
import pytest

from commission_once import temporary_profile


@pytest.mark.parametrize('fail', [False, True])
def test_original_profile_restored_on_success_or_refusal(fail):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory); path = root/'arm.json'
        original = b'{"driven_joints":[0,1,2,3,4]}\n'
        path.write_bytes(original)
        try:
            with temporary_profile(path, {'driven_joints':list(range(6))}, root):
                assert 5 in json.loads(path.read_text())['driven_joints']
                if fail:
                    raise ValueError('mock motion refused')
        except ValueError:
            assert fail
        assert path.read_bytes() == original
