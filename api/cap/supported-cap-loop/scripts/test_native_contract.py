"""Exercise native hub contracts against temporary data; no hardware commands."""
import json
import os
import sys

import numpy as np
import pytest

from hub_backend import require_calibration

if os.environ.get('WETROBO_HUB_ROOT'):
    sys.path.insert(0,os.environ['WETROBO_HUB_ROOT'])
vision=pytest.importorskip('hub.vision',reason='Set WETROBO_HUB_ROOT for native contract tests')


@pytest.mark.parametrize('accepted',[True,False])
def test_real_calibration_transform_contract(tmp_path,monkeypatch,accepted):
    monkeypatch.setattr(vision,'CALIBRATION',tmp_path)
    (tmp_path/'test-camera.json').write_text(json.dumps({
        'accepted':accepted,'T_robot_camera':np.eye(4).tolist(),'reason':'test fixture'}))
    if accepted:
        result=require_calibration(vision,'test-camera')
        assert result.shape==(1,3) and np.array_equal(result,[[0.,0.,0.]])
    else:
        with pytest.raises(PermissionError,match='not accepted'):
            require_calibration(vision,'test-camera')
