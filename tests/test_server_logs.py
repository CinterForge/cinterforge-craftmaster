"""Actual HTTP log viewing during a managed operation; no real world writes."""
import http.client
import json
from unittest.mock import Mock
from data.preview import TestPreview as Preview
from lifecycle import driver, server_logs


def test_capture_and_bounded_tail(tmp_path):
    with server_logs.capture(tmp_path) as path:
        print('CraftMaster startup')
        assert server_logs.tail(path)['text'] == 'CraftMaster startup\n'
    path.write_bytes(b'old\n' * server_logs.MAX_BYTES + b'newest\n')
    result = server_logs.tail(path)
    assert result['truncated'] and result['text'].endswith('newest\n')
    assert len(result['text'].encode()) <= server_logs.MAX_BYTES
    alias = tmp_path/'alias.log'
    alias.symlink_to(path)
    assert not server_logs.tail(alias)['available']
    assert not server_logs.tail(None)['available']


def test_management_log_routes_during_operation(tmp_path):
    manager = Mock(); manager._world_settings.return_value = {}
    manager._log_path.return_value = tmp_path/'bedrock.log'
    manager.install_log = tmp_path/'install.log'
    control = driver.CraftMasterManagement('linux', tmp_path/'bin', tmp_path, manager)
    control.service_log = tmp_path/'management.log'; control.service_log.write_text('Starting Bedrock\n')
    manager._log_path.return_value.write_text('Server started.\n<script>bad()</script>')
    manager.install_log.write_text('Installing provider\n')
    control.java_log = tmp_path/'java.log'; control.java_log.write_text('Java ready\n')
    control.display = Mock(log=tmp_path/'display.log'); control.display.log.write_text('Display ready\n')
    def get(view, url):
        conn = http.client.HTTPConnection('127.0.0.1', view.server.server_port, timeout=3)
        try:
            conn.request('GET', url); response = conn.getresponse()
            return response.status, response.getheader('Cache-Control'), response.read()
        finally: conn.close()
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=control) as view:
        with control.lock:
            status, cache, html = get(view,'/admin/')
            assert status == 200 and b'id="server-log-link"' in html and b'target="_blank"' in html
            assert html.index(b'class="admin-panel"') < html.index(b'id="server-log-link"') < html.index(b'</aside>')
            status, cache, html = get(view,'/server-log/')
            assert status == 200 and cache == 'no-store' and b'out.textContent=text' in html
            for name, text in [('management','Starting Bedrock'),('java','Java ready'),('bedrock','Server started.'),('bedrock-install','Installing provider'),('display','Display ready')]:
                status, cache, data = get(view,'/api/craftmaster/logs?source='+name)
                assert status==200 and cache=='no-store' and text in json.loads(data)['text']
            manager._log_path.return_value.write_text('New line\n')
            assert json.loads(get(view,'/api/craftmaster/logs?source=bedrock')[2])['text']=='New line\n'
            for query in ('source=../etc/passwd','source=java&source=bedrock','source=java&path=/etc/passwd',''):
                assert get(view,'/api/craftmaster/logs?'+query)[0]==400
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True) as view:
        assert b'server-log-link' not in get(view,'/')[2]
        assert get(view,'/server-log/')[0]==404
        assert get(view,'/api/craftmaster/logs?source=java')[0]==404


def test_bedrock_prelaunch_failure_is_visible_in_live_console(tmp_path, monkeypatch):
    import pytest
    manager = Mock(); manager._world_settings.return_value = {}
    manager.status.return_value = {'running': False}
    path = tmp_path/'bedrock.log'; path.write_text('OLD RUN: Server started.\n')
    manager._log_path.return_value = path
    control = driver.CraftMasterManagement('linux', tmp_path/'bin', tmp_path, manager)
    def fail(target):
        assert control.bedrock_status() == 'starting'
        report = control.server_logs('bedrock')
        assert report['startup_stage'] == 'Verifying Server RuntimeEnv'
        assert 'Start requested: Candlewood' in report['text']
        assert 'OLD RUN' not in report['text']
        raise RuntimeError('RuntimeEnv fixture missing')
    monkeypatch.setattr(driver, 'verified_runtime_env', fail)
    with pytest.raises(RuntimeError, match='RuntimeEnv fixture missing'):
        control.start_bedrock({'id':'world','name':'Candlewood','edition':'java','path':str(tmp_path)})
    log = control.server_logs('bedrock')
    assert log['startup_stage'] is None
    assert 'RuntimeEnv fixture missing' in log['startup_error']
    assert 'START FAILED' in log['text']
    assert 'OLD RUN' not in log['text'] and 'OLD RUN' in path.read_text()
    assert control.bedrock_status() == 'stopped'
    manager.start.assert_not_called()
    assert control.bedrock_key is None


def test_bedrock_launch_progress_and_retry(tmp_path, monkeypatch):
    manager = Mock(); manager._world_settings.return_value = {}
    manager.status.return_value = {'running': False}
    path = tmp_path/'bedrock.log'; manager._log_path.return_value = path
    control = driver.CraftMasterManagement('linux', tmp_path/'bin', tmp_path, manager)
    control.players = Mock()
    monkeypatch.setattr(driver, 'verified_runtime_env', lambda target: tmp_path/'runtime.zip')
    monkeypatch.setattr(driver, 'bedrock_startup_commands', lambda source: ('gamerule spawnradius 0',))
    def prepare(*args, report, **kwargs):
        report('Preparing direct Linux world reference')
        assert 'Preparing direct Linux world reference' in control.server_logs('bedrock')['text']
        return {'converted_terminals': []}
    monkeypatch.setattr(driver, 'prepare_bedrock_world', prepare)
    display = Mock(); monkeypatch.setattr(driver, 'HostedDisplay', lambda *args: display)
    def fail(): raise RuntimeError('Endstone fixture failure')
    manager.start.side_effect = fail
    import pytest
    row = {'id':'world','name':'Candlewood','edition':'bedrock','path':str(tmp_path)}
    with pytest.raises(RuntimeError, match='Endstone fixture failure'):
        control.start_bedrock(row)
    assert 'Launching native Bedrock server' in control.server_logs('bedrock')['startup_error']
    display.close.assert_called_once()
    assert control.bedrock_key is None
    manager.start.side_effect = None
    def ready(manager, commands):
        with path.open('a') as stream: stream.write('Server started.\n')
    monkeypatch.setattr(driver, 'enforce_bedrock_startup', ready)
    control.start_bedrock(row)
    log = control.server_logs('bedrock')
    assert log['startup_error'] is None and log['startup_stage'] is None
    assert 'Server started.' in log['text'] and 'START FAILED' not in log['text']
    assert 'START FAILED' in path.read_text()


def test_log_append_preserves_native_output_and_rejects_symlink(tmp_path):
    import pytest
    path = tmp_path/'bedrock.log'; path.write_text('old\n')
    offset = server_logs.append(path, 'new launch')
    assert offset == len(b'old\n')
    assert server_logs.tail(path, since=offset)['text'].endswith('new launch\n')
    assert not server_logs.tail(path, since=offset)['truncated']
    alias = tmp_path/'alias.log'; alias.symlink_to(path)
    with pytest.raises(OSError, match='Linked'): server_logs.append(alias, 'no')
