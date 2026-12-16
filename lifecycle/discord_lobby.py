"""Cloud-only synchronization of the existing Companion lobby with Discord roles.

No user OAuth tokens, public provisioning endpoint, lobby creation or channel edits.
The publisher imports only the bot credential and existing lobby receipt.
"""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
import re
import threading
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = 'https://discord.com/api/v10'
NAME = 'minecraft-companion'
SERVER = 'CinterForge Internal'
CHANNEL = 'minecraft-comms'
ROLE = 'contributors'
ADMIN = 1 << 3
TEXT = (1 << 10) | (1 << 11) | (1 << 16)  # view, send, read history
LINK = 1


def snowflake(value):
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        raise ValueError('Invalid Discord ID')
    value = str(value)
    if not re.fullmatch(r'[1-9][0-9]{0,19}', value) or int(value) >= 2**64:
        raise ValueError('Invalid Discord ID')
    return value


def validate_config(config):
    fields = {'application_id', 'guild_id', 'channel_id', 'lobby_id', 'bot_token'}
    if not isinstance(config, dict) or set(config) != fields:
        raise ValueError('Invalid private Discord lobby configuration')
    token = config['bot_token']
    if not isinstance(token, str) or not 1 <= len(token) <= 512 or any(ord(c) < 33 or ord(c) > 126 for c in token):
        raise ValueError('Invalid Discord bot credential')
    return {**{k: snowflake(config[k]) for k in fields - {'bot_token'}}, 'bot_token': token}


def publisher_config(repo, builds, deployment_config):
    """Import an existing Companion lobby, if provisioned independently."""
    explicit = os.environ.get('CINTERFORGE_CFDEV_CONFIG')
    home = Path.home()
    paths = [Path(explicit).expanduser()] if explicit else [
        repo.parent / 'cfdev.json', home / 'cfdev/cfdev.json', deployment_config,
        home / 'cfdev/config.json', home / 'cfdev.json', home / 'dev/config.json', repo / 'cfdev.json']
    for path in dict.fromkeys(paths):
        if not path.is_file():
            continue
        try:
            doc = json.loads(path.read_text('utf-8'))
            provider = doc.get('discord_dev')
            if provider is None:
                provider = doc.get('providers', {}).get('discord_dev')
            if provider is None:
                continue
            env = provider['env']
            app = snowflake(env['CINTERFORGE_DISCORD_DEV_CLIENT_ID'])
            token = env['CINTERFORGE_DISCORD_DEV_BOT_TOKEN']
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            raise ValueError('Cannot read Discord developer provider; check cfdev.json') from None
        receipts = []
        for path in sorted((builds / 'Discord/Lobbies').glob(app + '-*.json')):
            if path.is_symlink() or not path.is_file():
                raise ValueError('Unsafe Discord lobby receipt')
            try:
                receipt = json.loads(path.read_text('utf-8'))
                if snowflake(receipt['application_id']) != app:
                    raise ValueError('Application mismatch')
                config = validate_config({k: receipt[k] for k in ('application_id', 'guild_id', 'channel_id', 'lobby_id')} | {'bot_token': token})
                if path.name != app + '-' + config['channel_id'] + '.json':
                    raise ValueError('Receipt filename mismatch')
                receipts.append(config)
            except (ValueError, OSError, KeyError, TypeError):
                raise ValueError('Invalid existing Discord lobby receipt') from None
        if not receipts:
            # Companion lobby provisioning is independent of application deployment.
            # The remote publisher retains any existing private configuration.
            return None
        if len(receipts) != 1:
            raise ValueError('Expected exactly one existing Companion lobby receipt in Builds/Discord/Lobbies; refusing to create or guess a lobby')
        return receipts[0]
    return None


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class DiscordError(RuntimeError):
    def __init__(self, method, route, status, retry_after=0):
        super().__init__(f'Discord {method} {route.split("?")[0]}: HTTP {status}')
        self.retry_after = retry_after


class DiscordAPI:
    def __init__(self, token):
        self.token = token
        self.opener = build_opener(NoRedirect())

    def request(self, method, route, data=None):
        req = Request(API + route, method=method, headers={'Authorization': 'Bot ' + self.token,
                      'Content-Type': 'application/json', 'User-Agent': 'DiscordBot (https://cinterforge.ucreg.io, 1.0)'},
                      data=None if data is None else json.dumps(data).encode())
        try:
            with self.opener.open(req, timeout=20) as res:
                raw = res.read(16 * 1024 * 1024 + 1)
                if len(raw) > 16 * 1024 * 1024:
                    raise ValueError('Discord response too large')
                return json.loads(raw) if raw else None
        except HTTPError as exc:
            delay = 0
            if exc.code == 429:
                try:
                    delay = max(1, float(exc.headers.get('Retry-After', '60')))
                    if not delay < float('inf'):
                        delay = 60
                except ValueError:
                    delay = 60
            raise DiscordError(method, route, exc.code, delay) from None
        except (URLError, TimeoutError, OSError):
            raise RuntimeError('Discord request failed; check network') from None


def members(api, gid):
    """Complete paginated snapshot before making ANY mutation."""
    result = {}
    cursor = 0
    while True:
        page = api.request('GET', f'/guilds/{gid}/members?limit=1000&after={cursor}')
        if not isinstance(page, list) or len(page) > 1000:
            raise ValueError('Invalid Discord member page')
        for member in page:
            uid = snowflake(member['user']['id'])
            if uid in result or int(uid) <= cursor:
                raise ValueError('Incomplete or duplicate Discord member snapshot')
            result[uid] = member
        if len(page) < 1000:
            return result
        cursor = max(int(snowflake(m['user']['id'])) for m in page)


def authorized(gid, owner, roles, channel, member, contributor_ids, now):
    user = member['user']
    uid = snowflake(user['id'])
    if user.get('bot') or member.get('pending'):
        return None
    role_ids = {snowflake(r) for r in member['roles']}
    permissions = roles[gid]
    for rid in role_ids:
        permissions |= roles[rid]  # inconsistent snapshot: abort, never guess
    if uid == owner or permissions & ADMIN:
        return LINK
    if not role_ids.intersection(contributor_ids):
        return None
    timeout = member.get('communication_disabled_until')
    if timeout and dt.datetime.fromisoformat(timeout.replace('Z', '+00:00')) > now:
        return None
    everyone = (0, 0)
    role_allow = role_deny = member_allow = member_deny = 0
    for override in channel['permission_overwrites']:
        oid = snowflake(override['id'])
        kind = override['type']
        allow, deny = int(override['allow']), int(override['deny'])
        if kind == 0 and oid == gid:
            everyone = (allow, deny)
        elif kind == 0 and oid in role_ids:
            role_allow |= allow; role_deny |= deny
        elif kind == 1 and oid == uid:
            member_allow |= allow; member_deny |= deny
    for allow, deny in (everyone, (role_allow, role_deny), (member_allow, member_deny)):
        permissions = (permissions & ~deny) | allow
    return 0 if permissions & TEXT == TEXT else None


def reconcile(api, config, *, cancelled=lambda: False):
    app, gid, cid, lid = (config[k] for k in ('application_id', 'guild_id', 'channel_id', 'lobby_id'))
    if snowflake(api.request('GET', '/oauth2/applications/@me')['id']) != app:
        raise ValueError('Discord bot belongs to a different application')
    guild = api.request('GET', f'/guilds/{gid}')
    if snowflake(guild['id']) != gid or guild['name'] != SERVER:
        raise ValueError('Existing lobby is not for the configured Discord server')
    channel = api.request('GET', f'/channels/{cid}')
    if (snowflake(channel['id']) != cid or snowflake(channel['guild_id']) != gid or
            channel['name'] != CHANNEL or channel['type'] != 0 or channel.get('nsfw')):
        raise ValueError('Existing lobby is not for the configured text channel')
    lobby = api.request('GET', f'/lobbies/{lid}')
    metadata = lobby.get('metadata') or {}
    if (snowflake(lobby['id']) != lid or snowflake(lobby['application_id']) != app or
            any(metadata.get(k) != v for k,v in {'name': NAME, 'cinterforge_purpose': 'world_comms',
                                                'guild_id': gid, 'channel_id': cid}.items())):
        raise ValueError('Existing lobby metadata mismatch; no changes made')
    linked = lobby.get('linked_channel')
    if linked and snowflake(linked['id']) != cid:
        raise ValueError('Lobby linked to another channel; no changes made')
    role_list = api.request('GET', f'/guilds/{gid}/roles')
    roles = {snowflake(r['id']): int(r['permissions']) for r in role_list}
    contributors = {snowflake(r['id']) for r in role_list if r['name'].casefold() == ROLE}
    if len(contributors) > 1 or gid in contributors:
        raise ValueError('Contributors role is ambiguous; no changes made')
    snapshot = members(api, gid)
    owner = snowflake(guild['owner_id'])
    if owner not in snapshot:
        raise ValueError('Discord member snapshot missing server owner; no changes made')
    now = dt.datetime.now(dt.timezone.utc)
    desired = {}
    for uid, member in snapshot.items():
        flags = authorized(gid, owner, roles, channel, member, contributors, now)
        if flags is not None:
            desired[uid] = flags
    current = {snowflake(m['id']): m for m in lobby['members']}
    if not desired:
        raise ValueError('No authorized humans found; refusing to empty lobby')
    removed = changed = 0
    # Revoke access first. No new lobby, link or role is ever created here.
    for uid in sorted(current.keys() - desired.keys()):
        if cancelled(): return None
        api.request('DELETE', f'/lobbies/{lid}/members/{uid}')
        removed += 1
    for uid, flag in sorted(desired.items(), key=lambda pair: (-pair[1], pair[0])):
        if cancelled(): return None
        prior = current.get(uid)
        old = int(prior.get('flags', 0)) if prior else 0
        new = (old & ~LINK) | flag
        if prior is None or new != old:
            body = {'flags': new}
            if prior is not None and prior.get('metadata') is not None:
                body['metadata'] = prior['metadata']
            api.request('PUT', f'/lobbies/{lid}/members/{uid}', body)
            changed += 1
    return len(desired), changed, removed, bool(contributors), bool(linked)


def start(config, report):
    """One background worker; shutdown does not block Minecraft management."""
    cfg = validate_config(config)
    stop = threading.Event()
    api = DiscordAPI(cfg['bot_token'])
    def worker():
        previous = None
        while not stop.is_set():
            delay = 60
            try:
                result = reconcile(api, cfg, cancelled=stop.is_set)
                if result is None: return
                count, changed, removed, contributors, linked = result
                status = f'{count} authorized, Contributors role {"found" if contributors else "absent (admins only)"}, channel {"linked" if linked else "not linked"}'
                if previous != status or changed or removed:
                    report(f'Discord lobby sync: {status}; {changed} added/updated, {removed} revoked')
            except DiscordError as exc:
                delay = max(delay, exc.retry_after)
                status = str(exc) + ('; check Server Members Intent and bot access' if '/members?' in str(exc) or '/members' in str(exc) else '')
                if status != previous: report('Discord lobby sync deferred: ' + status)
            except (RuntimeError, ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
                # Never print raw JSON, token, request headers or arbitrary exception values.
                status = 'Discord configuration, network or snapshot validation failed (' + type(exc).__name__ + ')'
                if status != previous: report('Discord lobby sync deferred: ' + status)
            previous = status
            stop.wait(delay)
    thread = threading.Thread(target=worker, name='CraftMaster Discord lobby authorization', daemon=True)
    thread.start()
    return stop
