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
