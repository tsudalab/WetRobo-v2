"""No-arm refresh ordering and independent-provenance tests, 2026-10-24."""
import json
from pathlib import Path
import pytest
from probe_image_goal import refresh_reference, validated_reference


def test_explicit_task_tolerance_preserves_original_evidence_and_ancestry(tmp_path):
    parent = dict(motion_rank=3, rows=[{'prediction_error_px': .63}], holdout_last=True,
                  baseline_sha256='same', selection={'anchor':'same'}, jacobian_px_per_m=[[1,0,0],[0,1,0]])
    path = tmp_path/'parent.json'
    path.write_text(json.dumps(parent))
    current = dict(parent, rows=[{'prediction_error_px': 2.48}], holdout_last=False, fixed_fit=str(path))
    with pytest.raises(RuntimeError):
        validated_reference(current)
    assert validated_reference(current, max_prediction_error_px=3.) == parent
    assert current['rows'][0]['prediction_error_px'] == 2.48
    current['baseline_sha256'] = 'changed'
    with pytest.raises(RuntimeError, match='provenance'):
        validated_reference(current, max_prediction_error_px=3.)


@pytest.mark.parametrize('error', [1., 3.])
def test_refresh_reuses_fit_and_never_dispatches(tmp_path, error):
    prior = tmp_path/'prior'
    prior.mkdir()
    (prior/'report.json').write_text(json.dumps({'after':{'arm':'other_arm'},'camera':'other_camera'}))
    original = dict(baseline=str(prior), baseline_sha256='baseline_hash', selection={'anchor':'reviewed'},
        motion_rank=3, rows=[{'capture':str(prior),'prediction_error_px':1.}],
        jacobian_px_per_m=[[1,0,0],[0,1,0]], holdout_last=True, tracking_model='affine')
    fit = tmp_path/'fit.json'
    fit.write_text(json.dumps(original))
    calls = []
    def capture(args):
        calls.append('capture')
        assert args.arm == 'other_arm' and args.camera == 'other_camera'
    def track(args):
        calls.append('track')
        assert args.fixed_fit == fit
        assert args.samples == [prior, tmp_path/'refresh/current']
        assert args.affine and not args.holdout_last
        new = dict(original, fixed_fit=str(fit), holdout_last=False,
            rows=original['rows']+[{'capture':str(args.samples[-1]),'prediction_error_px':error}])
        args.output.mkdir()
        (args.output/'report.json').write_text(json.dumps(new))
    if error > 2:
        with pytest.raises(RuntimeError, match='independently validated'):
            refresh_reference(hub_root=tmp_path,fit_path=fit,output=tmp_path/'refresh',capture_api=capture,track_api=track)
    else:
        result=refresh_reference(hub_root=tmp_path,fit_path=fit,output=tmp_path/'refresh',capture_api=capture,track_api=track)
        assert result == tmp_path/'refresh/tracked/report.json'
    assert calls == ['capture','track']
    assert json.loads(fit.read_text()) == original
