"""Exercise public proxy stop cancellation with simulated RPC, never hardware.

Added 2026-10-24 after hover321 continued sending commands after public stop.
Imports hub.armproxy; the routing loop and lease decisions are the real code.
"""
from pathlib import Path
import pickle
import sys
from unittest.mock import Mock

import pytest

for parent in Path(__file__).resolve().parents:
    if (parent/'hub/armproxy.py').is_file():
        sys.path.insert(0, str(parent))
        break
from hub import armproxy


def request(client, attr, **kwargs):
    return [client, b'', pickle.dumps(dict(req='get', attr=attr, args=[], kwargs=kwargs))]


def run_messages(monkeypatch, messages, *, hold_error=None):
    front, context, backend = Mock(), Mock(), Mock()
    front.recv_multipart.side_effect = messages + [StopIteration]
    context.socket.return_value = front
    backend.call.return_value = armproxy.result('backend result')
    monkeypatch.setattr(armproxy.zmq, 'Context', Mock(return_value=context))
    monkeypatch.setattr(armproxy, 'Backend', Mock(return_value=backend))
    monkeypatch.setattr(armproxy.leases, 'check', lambda arm, token: token == 'own')
    monkeypatch.setattr(armproxy.leases, 'all_leases', lambda: {'test': {'holder':'owner'}})
    monkeypatch.setattr(armproxy.leases, 'connect', Mock())
    monkeypatch.setattr(armproxy.leases, 'log', Mock())
    hold = Mock(return_value={'stopped': True}, side_effect=hold_error)
    monkeypatch.setattr(armproxy, 'hold_now', hold)
    with pytest.raises(StopIteration):
        armproxy.serve({'name':'test','rpc_port':1,'backend_port':2}, 10)
    replies = [pickle.loads(c.args[0][2]) for c in front.send_multipart.call_args_list]
    forwarded = [pickle.loads(c.args[0])['attr'] for c in backend.call.call_args_list]
    return replies, forwarded, hold


@pytest.mark.parametrize('hold_error', [None, RuntimeError('backend unavailable')])
def test_stop_cancels_all_existing_writers_even_if_hold_fails(monkeypatch, hold_error):
    messages = [request(b'a','__auth__', token='own'), request(b'b','__auth__', token='own'),
                request(b'a','set_right_joint_target'), request(b'visitor','__stop__'),
                request(b'a','set_right_joint_target'), request(b'b','set_right_gain'),
                request(b'a','__auth__', token='own'), request(b'a','set_right_joint_target'),
                request(b'a','get_right_joint_positions'), request(b'visitor','__stop__')]
    replies, forwarded, hold = run_messages(monkeypatch, messages, hold_error=hold_error)
    assert forwarded == ['set_right_joint_target', 'get_right_joint_positions']
    for index in (4,5,6,7):
        assert replies[index]['type'] == 'exception'
    assert hold.call_count == 2


def test_new_connection_can_resume_only_with_own_valid_lease(monkeypatch):
    replies, forwarded, _ = run_messages(monkeypatch, [
        request(b'a','__auth__',token='own'), request(b'visitor','__stop__'),
        request(b'b','__auth__',token='wrong'), request(b'b','set_right_gain'),
        request(b'c','__auth__',token='own'), request(b'c','set_right_joint_target'),
        request(b'visitor','__stop__'), request(b'c','set_right_joint_target')])
    assert replies[2]['type'] == replies[3]['type'] == 'exception'
    assert replies[4]['content']['authenticated'] is True
    assert forwarded == ['set_right_joint_target']
    assert replies[7]['type'] == 'exception'


def test_stop_without_authenticated_clients_still_holds(monkeypatch):
    replies, forwarded, hold = run_messages(monkeypatch, [request(b'visitor','__stop__')])
    assert replies[0]['content']['stopped'] is True
    assert not forwarded
    hold.assert_called_once()
