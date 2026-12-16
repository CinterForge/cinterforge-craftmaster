"""Offline Discord contract tests; never use actual accounts or credentials."""
import copy
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from lifecycle import discord_lobby as dl, deployment as dep

CFG = dict(application_id='1', guild_id='2', channel_id='3', lobby_id='4', bot_token='fixture-secret')


def member(uid, roles=(), **extra):
    return {'user': {'id': str(uid), 'bot': extra.pop('bot', False)}, 'roles': list(map(str, roles)), **extra}


class API:
    def __init__(self):
        self.routes = {
            '/oauth2/applications/@me': {'id': '1'},
            '/guilds/2': {'id': '2', 'name': dl.SERVER, 'owner_id': '10'},
            '/channels/3': {'id': '3', 'guild_id': '2', 'name': dl.CHANNEL, 'type': 0, 'permission_overwrites': []},
            '/guilds/2/roles': [{'id': '2', 'name': '@everyone', 'permissions': str(dl.TEXT)},
                                {'id': '5', 'name': 'Admins', 'permissions': str(dl.ADMIN)},
                                {'id': '6', 'name': 'Contributors', 'permissions': '0'}],
            '/guilds/2/members?limit=1000&after=0': [member(10), member(11,[5]), member(12,[6]), member(13), member(14,[6],bot=True)],
            '/lobbies/4': {'id': '4', 'application_id': '1', 'metadata': {'name':dl.NAME,'cinterforge_purpose':'world_comms','guild_id':'2','channel_id':'3'},
                           'linked_channel':{'id':'3'}, 'members':[{'id':'10','flags':1},{'id':'12','flags':1,'metadata':{'keep':'yes'}},{'id':'13','flags':0},{'id':'99','flags':0}]}}
        self.writes = []

    def request(self, method, route, body=None):
        if method == 'GET':
            return copy.deepcopy(self.routes[route])
        self.writes.append((method,route,body))
        uid = route.rsplit('/',1)[-1]
        lobby = self.routes['/lobbies/4']['members']
        lobby[:] = [m for m in lobby if m['id']!=uid]
        if method == 'PUT': lobby.append({'id':uid, **body})


def test_reconcile_exact_policy_and_idempotency():
    api=API()
    assert dl.reconcile(api, CFG) == (3,2,2,True,True)
    assert api.writes == [('DELETE','/lobbies/4/members/13',None),('DELETE','/lobbies/4/members/99',None),
                          ('PUT','/lobbies/4/members/11',{'flags':1}),('PUT','/lobbies/4/members/12',{'flags':0,'metadata':{'keep':'yes'}})]
    api.writes.clear()
    assert dl.reconcile(api,CFG)==(3,0,0,True,True)
    assert not api.writes
    # Role demotion revokes access, even if the user is still a guild member.
    api.routes['/guilds/2/members?limit=1000&after=0'][2]['roles']=[]
    assert dl.reconcile(api,CFG)==(2,0,1,True,True)
    assert api.writes==[('DELETE','/lobbies/4/members/12',None)]


@pytest.mark.parametrize('overwrites',[
    [{'id':'2','type':0,'allow':'0','deny':str(1<<10)}],
    [{'id':'6','type':0,'allow':'0','deny':str(1<<11)}],
    [{'id':'6','type':0,'allow':str(dl.TEXT),'deny':'0'}, {'id':'12','type':1,'allow':'0','deny':str(1<<16)}],
])
def test_contributors_cannot_bypass_channel_permission(overwrites):
    api=API();api.routes['/channels/3']['permission_overwrites']=overwrites
    assert dl.reconcile(api,CFG)[0]==2
    assert ('DELETE','/lobbies/4/members/12',None) in api.writes


def test_role_override_allows_channel_when_everyone_denied():
    api=API();api.routes['/channels/3']['permission_overwrites']=[{'id':'2','type':0,'allow':'0','deny':str(dl.TEXT)}, {'id':'6','type':0,'allow':str(dl.TEXT),'deny':'0'}]
    assert dl.reconcile(api,CFG)[0]==3


@pytest.mark.parametrize('extra',[{'pending':True}, {'communication_disabled_until':'2099-01-01T00:00:00Z'}])
def test_contributor_pending_or_timed_out(extra):
    api=API();api.routes['/guilds/2/members?limit=1000&after=0'][2].update(extra)
    assert dl.reconcile(api,CFG)[0]==2


def test_removed_role_revokes_non_admin():
    api=API();api.routes['/guilds/2/roles'].pop();api.routes['/guilds/2/members?limit=1000&after=0'][2]['roles']=[];api.routes['/guilds/2/members?limit=1000&after=0'][4]['roles']=[]
    assert dl.reconcile(api,CFG)==(2,1,3,False,True)


@pytest.mark.parametrize('route,key,value',[
    ('/lobbies/4','linked_channel',{'id':'22'}),('/lobbies/4','application_id','99'),
    ('/lobbies/4','metadata',{}),('/channels/3','nsfw',True),('/guilds/2','name','Wrong guild'),
    ('/oauth2/applications/@me','id','99'),('/guilds/2','owner_id','99')])
def test_refuse_wrong_target_before_any_write(route,key,value):
    api=API();api.routes[route][key]=value
    with pytest.raises(ValueError): dl.reconcile(api,CFG)
    assert not api.writes


def test_unlinked_lobby_still_authorizes_without_linking():
    api=API();api.routes['/lobbies/4']['linked_channel']=None
    assert dl.reconcile(api,CFG)==(3,2,2,True,False)
    assert all('/members/' in r for _,r,_ in api.writes)


def test_ambiguous_role_and_incomplete_snapshot_do_not_mutate():
    api=API();api.routes['/guilds/2/roles'].append({'id':'7','name':'contributors','permissions':'0'})
    with pytest.raises(ValueError,match='ambiguous'): dl.reconcile(api,CFG)
    assert not api.writes
    api=API();api.routes['/guilds/2/members?limit=1000&after=0'].append(member(12,[6]))
    with pytest.raises(ValueError,match='duplicate'): dl.reconcile(api,CFG)
    assert not api.writes


def test_paginated_snapshot_and_second_page_failure():
    api=API();first=[member(i) for i in range(10,1010)];api.routes['/guilds/2/members?limit=1000&after=0']=first
    api.routes['/guilds/2/members?limit=1000&after=1009']=[member(1010,[6])]
    assert dl.reconcile(api,CFG)[0]==2
    assert ('PUT','/lobbies/4/members/1010',{'flags':0}) in api.writes
    api=API();api.routes['/guilds/2/members?limit=1000&after=0']=first
    with pytest.raises(KeyError): dl.reconcile(api,CFG)
    assert not api.writes


def test_publisher_uses_existing_receipt_and_only_bot_secret(tmp_path,monkeypatch):
    repo=tmp_path/'craftmaster';repo.mkdir();builds=tmp_path/'Builds';receipts=builds/'Discord/Lobbies';receipts.mkdir(parents=True)
    path=tmp_path/'cfdev.json';monkeypatch.setenv('CINTERFORGE_CFDEV_CONFIG',str(path))
    path.write_text(json.dumps({'providers':{'discord_dev':{'enabled':False,'env':{'CINTERFORGE_DISCORD_DEV_CLIENT_ID':'1','CINTERFORGE_DISCORD_DEV_BOT_TOKEN':'fixture-secret','CINTERFORGE_DISCORD_DEV_CLIENT_SECRET':'never-transfer'}}}}))
    assert dl.publisher_config(repo,builds,path) is None
    # An absent optional lobby must not prevent deployment; invalid receipts still fail.
    (receipts/'1-3.json').write_text('{}')
    with pytest.raises(ValueError,match='Invalid existing Discord lobby receipt'):
        dl.publisher_config(repo,builds,path)
    (receipts/'1-3.json').write_text(json.dumps({k:v for k,v in CFG.items() if k!='bot_token'}))
    assert dl.publisher_config(repo,builds,path)==CFG
    (receipts/'1-8.json').write_text(json.dumps({**{k:v for k,v in CFG.items() if k!='bot_token'},'channel_id':'8'}))
    with pytest.raises(ValueError,match='exactly one'): dl.publisher_config(repo,builds,path)


def test_remote_publish_reads_private_envelope_and_removes_file(tmp_path,monkeypatch):
    cfg={'installRoot':str(tmp_path),'dataRoot':str(tmp_path)};auth=tmp_path/'auth';archive=tmp_path/'archive';archive.touch()
    verifier={'salt':'a'*64,'digest':'b'*64};auth.write_text(json.dumps({'adminVerifier':verifier,'discordLobby':CFG}))
    monkeypatch.setattr(dep.os,'geteuid',lambda:0);monkeypatch.setattr(dep,'_identity',lambda *a,**k:None);monkeypatch.setattr(dep,'_require_idle',lambda:None)
    monkeypatch.setattr(dep,'_incoming',lambda cfg,name,digest:auth if name=='auth' else archive)
    from contextlib import nullcontext
    monkeypatch.setattr(dep,'_provision_https',lambda _:nullcontext());publish=Mock();monkeypatch.setattr(dep,'_publish',publish)
    dep.remote('publish',cfg,['archive','checksum','auth','checksum'])
    publish.assert_called_once_with({**cfg,'adminHttpsProxy':True},archive,'checksum',verifier,discord=CFG)
    assert not auth.exists()
    assert 'bot_token' not in publish.call_args.args[0]
