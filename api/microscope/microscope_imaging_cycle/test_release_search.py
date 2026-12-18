"""Test the shared release/search handler with no lease, robot or git writes.

2026-10-28: exercise ordering and partial failure, not physical qualification.
PYTHONPATH must include the hub root.
"""
import pytest
from hub import mcp_server


def test_release_precedes_existing_catalog_search(monkeypatch):
    calls = []
    monkeypatch.setattr(mcp_server, '_release_arm',
                        lambda args: calls.append(('release', args['arm'])) or {'released': True})
    monkeypatch.setattr(mcp_server, 'tool_find_api',
                        lambda args: calls.append(('search', args)) or {'results': [{'name': 'imaging'}]})
    result = mcp_server.tool_release_arm({'arm': 'test-arm', 'token': 'not-a-real-token',
        'find_api_query': 'imaging cycle', 'find_api_limit': 3})
    assert calls == [('release', 'test-arm'), ('search', {'query': 'imaging cycle', 'limit': 3})]
    assert result['released'] is True
    assert result['api_search']['results'][0]['name'] == 'imaging'


def test_search_failure_retains_successful_release(monkeypatch):
    monkeypatch.setattr(mcp_server, '_release_arm', lambda args: {'released': True})
    def failed(args):
        raise OSError('catalog unavailable')
    monkeypatch.setattr(mcp_server, 'tool_find_api', failed)
    result = mcp_server.tool_release_arm({'arm': 'test-arm', 'find_api_query': 'next'})
    assert result['released'] is True
    assert result['api_search_error'] == 'OSError: catalog unavailable'


def test_release_failure_never_runs_search(monkeypatch):
    def failed(args):
        raise RuntimeError('another owner')
    monkeypatch.setattr(mcp_server, '_release_arm', failed)
    monkeypatch.setattr(mcp_server, 'tool_find_api', lambda args: pytest.fail('search after failed release'))
    with pytest.raises(RuntimeError, match='another owner'):
        mcp_server.tool_release_arm({'arm': 'test-arm', 'find_api_query': 'next'})


def test_plain_release_remains_compatible(monkeypatch):
    monkeypatch.setattr(mcp_server, '_release_arm', lambda args: {'released': False})
    monkeypatch.setattr(mcp_server, 'tool_find_api', lambda args: pytest.fail('unrequested search'))
    assert mcp_server.tool_release_arm({'arm': 'test-arm'}) == {'released': False}
