"""Live resource endpoint and independent host sampling, no Minecraft writes."""
import http.client
import json
import os
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest
from data.preview import TestPreview as Preview
from lifecycle import host_resources as hr, driver


def test_actual_host_sample(tmp_path):
    monitor=hr.HostResources(tmp_path,lambda:{'java':os.getpid(),'bedrock':0},interval=0)
    first=monitor.snapshot()
    assert first['storage']['total']>0 and first['storage']['available']>=0
    if sys.platform.startswith('linux'):
        assert first['memory']['total']>0
        assert first['memory']['used']+first['memory']['available']==first['memory']['total']
        assert first['servers']['java']['resident']>0
    assert first['cpu']['percent'] is None
    assert first['servers']['bedrock']=={'state':'stopped','resident':0}


def test_cache_cpu_delta_and_tree(monkeypatch,tmp_path):
    monkeypatch.setattr(hr,'_memory',lambda:(1000,350))
    ticks=Mock(side_effect=[(100,200),(130,300)])
    monkeypatch.setattr(hr,'_cpu_ticks',ticks)
    monkeypatch.setattr(hr,'_processes',lambda:{10:(1,100),11:(10,200),12:(11,300),20:(1,400),99:(1,900)})
    monitor=hr.HostResources(tmp_path,lambda:{'java':10,'bedrock':20})
    sample=monitor.snapshot();assert sample['cpu']['percent'] is None
    assert sample['memory']['used']==650
    assert sample['servers']['java']['resident']==600 and sample['servers']['bedrock']['resident']==400
    assert monitor.snapshot() is sample and ticks.call_count==1
    monitor.interval=0
    assert monitor.snapshot()['cpu']['percent']==30


def test_unavailable_is_not_zero(monkeypatch,tmp_path):
    def fail():raise OSError('not readable')
    monkeypatch.setattr(hr,'_memory',fail);monkeypatch.setattr(hr,'_cpu_ticks',fail);monkeypatch.setattr(hr,'_processes',fail)
    data=hr.HostResources(tmp_path/'missing',lambda:{'java':42,'bedrock':None}).snapshot()
    assert data['memory'] is None and data['storage'] is None and data['cpu']['percent'] is None
    assert data['servers']['java']['resident'] is None and data['servers']['bedrock']['resident'] is None
    assert hr._tree_bytes({10:(1,100),11:(10,None)},10) is None


def test_resource_endpoint_and_panel(tmp_path):
    management=Mock();management.resources=hr.HostResources(tmp_path,lambda:{'java':0,'bedrock':0})
    management.inventory.side_effect=AssertionError('Resource polling must not enumerate worlds')
    class ManagedPreview(Preview):
        def hosted_report(self):return hr.add_panel(super().hosted_report())
    with ManagedPreview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True,management=management) as view:
        conn=http.client.HTTPConnection('127.0.0.1',view.server.server_port,timeout=5)
        conn.request('GET','/admin/');res=conn.getresponse();html=res.read();assert res.status==200
        assert b'id="host-resources"' in html and b'/api/craftmaster/resources' in html and b'setInterval(refresh,5000)' in html
        assert html.index(b'class="resource-strip management-only"') < html.index(b'id="host-resources"') < html.index(b'class="report-layout"')
        assert hr.add_panel(html)==html
        assert b'id="host-resources"' in hr.add_panel(b'<div class="summary"></div></body>')
        conn.request('GET','/api/craftmaster/resources');res=conn.getresponse();assert res.status==200
        assert res.getheader('Cache-Control')=='no-store';sample=json.loads(res.read());assert sample['storage']['total']>0
        conn.request('GET','/api/craftmaster/resources');res=conn.getresponse();assert json.loads(res.read())==sample
        conn.close()
    with Preview(tmp_path,'NoAtlas','NoAtlas',browser=False,hosted=True) as view:
        conn=http.client.HTTPConnection('127.0.0.1',view.server.server_port,timeout=5)
        conn.request('GET','/api/craftmaster/resources');res=conn.getresponse();assert res.status==404;res.read();conn.close()


def test_management_pids(tmp_path):
    manager=Mock();manager._world_settings.return_value={};manager._live_session_locked.return_value=(22,True,True);manager._lock=Mock();manager._lock.acquire.return_value=True
    control=driver.CraftMasterManagement('linux',tmp_path/'bin',tmp_path,manager)
    control.java=Mock(pid=12);control.java.poll.return_value=None
    assert control.resource_pids()=={'java':12,'bedrock':22}
    control.target='mac';assert control.resource_pids()=={'java':12,'bedrock':None}
    control.java.poll.return_value=0;manager._live_session_locked.return_value=(None,False,False)
    assert control.resource_pids()=={'java':0,'bedrock':0}
    manager._lock.acquire.return_value=False
    assert control.resource_pids()=={'java':0,'bedrock':None}
