"""Robot-free distinction between denied transport and RPC failure."""
from contextlib import nullcontext
import errno

from inspect_connection import inspect_connection


def test_denied_transport_does_not_attempt_rpc():
    calls = []
    def denied(*args, **kwargs):
        raise PermissionError(errno.EPERM, 'Operation not permitted')
    result = inspect_connection(port=8081, connect=denied,
                                read_state=lambda: calls.append('rpc'))
    assert result['status'] == 'transport_error'
    assert result['stages']['tcp']['errno'] == errno.EPERM
    assert calls == []


def test_rpc_failure_is_distinguished_after_tcp_connects():
    def failed():
        raise TimeoutError('read timed out')
    result = inspect_connection(port=8081, connect=lambda *a, **k: nullcontext(),
                                read_state=failed)
    assert result['status'] == 'rpc_error'
    assert result['stages']['tcp']['status'] == 'connected'


def test_success_returns_actual_reader_result():
    result = inspect_connection(port=8081, connect=lambda *a, **k: nullcontext(),
                                read_state=lambda: [1., 2.])
    assert result['status'] == 'read_succeeded'
    assert result['stages']['rpc']['q_rad'] == [1., 2.]
