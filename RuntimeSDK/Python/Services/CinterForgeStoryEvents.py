"""Trusted synchronous JavaScript event worker for either Minecraft edition.

The owner supplies verified source loading, safe file resolution and its native
admission allowlist. This service never starts Minecraft or commits inventory.
"""
import json
from pathlib import Path

class StoryEventWorker:
    """One persistent V8 context per Story/edition host, atomically replaced on reload."""
    def __init__(self, project, *, sources, revision, dialogs, regular, allowed_events, dialog_folder):
        self.project = Path(project)
        self.sources = sources
        self.source_revision = revision
        self.dialog_service = dialogs
        self.regular = regular
        self.dialog_folder = dialog_folder
        self.allowed_events = frozenset(allowed_events)
        self.host = self.ctx = None
        self.revision = None
        self.reload()

    def reload(self):
        from py_mini_racer import mini_racer
        sources = self.sources(self.project)
        definitions = self.dialog_service.dialog_sources(self.project, regular=self.regular, folder=self.dialog_folder)
        revision = self.source_revision({**sources, **definitions})
        if revision == self.revision:
            return {'revision':revision, 'changed':False}
        host = mini_racer()
        ctx = host.__enter__()
        try:
            for relative, source in sources.items():
                try:
                    ctx.eval(source+'\n//# sourceURL='+relative, timeout_sec=2)
                except Exception as error:
                    raise ValueError(relative+': '+str(error)) from error
            if ctx.eval('typeof CinterMinecraftAPI.RunCommand === \"function\" && typeof CinterForgeStory.PerformAction === \"function\" && typeof CinterForgeScoreboard.SetLine === \"function\"', timeout_sec=2) is not True:
                raise ValueError('Legacy Story SDK objects replace shared methods; migrate to game callback assignments')
            handlers = json.loads(ctx.eval('__CinterForgeValidateSDK()', timeout_sec=2))
        except Exception as error:
            host.__exit__(None,None,None)
            raise RuntimeError(str(error)) from error
        old = self.host
        self.host, self.ctx, self.revision = host, ctx, revision
        self.dialogs = definitions
        self.event_handlers = handlers
        if old is not None:
            old.__exit__(None,None,None)
        return {'revision':revision, 'changed':True}

    def view(self):
        return {'event_handlers':self.event_handlers, 'revision':self.revision}

    def request(self, action, payload):
        if action == 'reload':
            return self.reload()
        if action == 'dialog-definition':
            name = self.dialog_service.dialog_path(payload.get('name'))
            if name not in self.dialogs:
                raise ValueError('Unknown authored dialog: ' + name)
            return json.loads(self.dialogs[name])
        if action not in ('event', 'native-event') or not isinstance(payload, dict) or payload.get('type') not in self.allowed_events:
            raise ValueError('Unknown Story event')
        expected = None
        if action == 'native-event':
            expected = 'PerformAction' if payload['type']=='custom' else None
            if expected is None or not payload.get('player'):
                raise ValueError('Invalid native action event')
        snapshot = payload.get('_snapshot')
        data = json.dumps({k:v for k,v in payload.items() if k != '_snapshot'}, ensure_ascii=True, allow_nan=False)
        if len(data) > 64 * 1024:
            raise ValueError('Story event payload is too large')
        try:
            expression = '__CinterForgeDispatch('+data+','+json.dumps(snapshot, ensure_ascii=True, allow_nan=False)+','+json.dumps(expected)+')'
            return json.loads(self.ctx.eval(expression, timeout_sec=2))
        except Exception as error:
            raise RuntimeError('SDK event '+payload['type']+' failed: '+str(error)) from error

    def close(self):
        if self.host is not None:
            host, self.host = self.host, None
            self.ctx = None
            host.__exit__(None,None,None)


