"""Cold Prospero ASGI owner. Engines and native views load only after explicit ON.

No HTTP relay or retired app process: the complete native ASGI apps execute here.
Each module owns its transition and active requests; streams never hold a global lock.
"""
from __future__ import annotations

import asyncio
import contextlib
from contextlib import asynccontextmanager
import json
from functools import partial
from pathlib import Path
import secrets
from typing import Any

from .studio_projects import Projects
from .compat_mcp import LINK_HEALTH
from .studio_contract import NAMES as HOST_TOOLS, PROPOSALS
from .cancellation import join_tasks
from .resources import generation_ui, app_icon
from .voice_provider import CALLER as VOICE_CALLER, origin as voice_origin

ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = Path(__file__).with_name('studio_catalog.json')
MODULE_DRAIN_TIMEOUT_S = 10.0
PROPOSAL_TOOLS = frozenset(tool['name'] for tool in PROPOSALS)


class ModuleDrainTimeout(TimeoutError):
    """The module still owns requests and can retry shutdown once they finish."""

    def __init__(self, status):
        super().__init__('Requests are still finishing. Retry shutdown.')
        self.status = status


class ModuleStartError(RuntimeError):
    """A page or a tool asked for a module that cannot start."""


def catalog():
    return json.loads(CATALOG_PATH.read_text(encoding='utf-8'))


async def generation(root, port, demo, automatic, *, voice_provider=None):
    from .api import create_app
    app = await asyncio.to_thread(create_app, root, generation_ui(), port, demo,
                                  resume_pending=automatic, url_prefix='/generation',
                                  voice_provider=voice_provider, external_voice_jobs=True)
    return app


async def voice_runtime(root, port, demo, automatic, *, voice_provider=None):
    from .api import create_app
    return await asyncio.to_thread(create_app, root, port=port, demo=demo,
                                   resume_pending=automatic, voice_only=True, voice_provider=voice_provider)


async def editing(root, port, demo, automatic):
    from dataclasses import replace
    import os
    from .editing.config import Config
    from .editing.guard import parse_allowed_hosts
    from .editing.main import create_app
    config = Config.from_env()
    allowed = tuple(dict.fromkeys((*config.allowed_hosts,*parse_allowed_hosts(os.environ.get('PROSPERO_ALLOWED_HOSTS','')))))
    config = replace(config,data_dir=root/'editing',port=port,data_dir_configured=True,base_path='/editing',allowed_hosts=allowed)
    return create_app(config,
                      resume_pending=automatic)


class Module:
    def __init__(self, name, factory, root, port, demo):
        self.name, self.factory, self.root, self.port, self.demo = name, factory, root, port, demo
        self.lock = asyncio.Lock()
        self.app = self.context = None
        self.context_exited = False
        self.phase = 'off'
        self.automatic = False
        self.requests = {}
        self.transition = None
        self.ready = None           # what the host does with the native app once it is up; it never stops it from opening

    def status(self):
        return dict(id=self.name, enabled=self.phase == 'on', phase=self.phase, automatic=self.automatic,
                    active=len(self.requests), url=f'/{self.name}/')

    async def set(self, enabled, automatic=False):
        # Cancellation of a control request must not abandon a half-open/closed owner.
        async with self.lock:
            task = asyncio.create_task(self._set(enabled, automatic))
            self.transition = task
            try:
                return await asyncio.shield(task)
            except asyncio.CancelledError:
                await join_tasks([task])
                raise
            finally:
                self.transition = None

    async def _set(self, enabled, automatic):
        if enabled and self.phase == 'stopping':
            raise RuntimeError('Retry module shutdown before enabling it again.')
        if enabled and self.app is None:
            self.phase = 'starting'
            app = None
            try:
                app = await self.factory(self.root, self.port, self.demo, automatic)
                context = app.router.lifespan_context(app)
                await context.__aenter__()
                self.app, self.context, self.automatic = app, context, bool(automatic)
                self.context_exited = False
                self.phase = 'on'
                if self.ready is not None:
                    with contextlib.suppress(Exception):
                        await asyncio.to_thread(self.ready, app)
            except BaseException:
                if app is not None and hasattr(app.state, 'shutdown'):
                    await asyncio.to_thread(app.state.shutdown)
                self.phase = 'off'
                raise
        elif enabled and automatic and not self.automatic:
            resume = getattr(self.app.state, 'resume_held_jobs', None)
            if resume is not None:
                await asyncio.to_thread(resume)
                self.automatic = True
        elif not enabled and self.app is not None:
            self.phase = 'stopping'
            # Disconnect active response bodies, then wait for their finally blocks.
            # In-flight ordinary writes finish before resources can close.
            active = list(self.requests.items())
            for _task, disconnect in active:
                disconnect.set()
            if active:
                _, pending = await asyncio.wait(
                    [task for task, _ in active], timeout=MODULE_DRAIN_TIMEOUT_S,
                )
                if pending:
                    raise ModuleDrainTimeout(self.status())
            if self.context_exited:
                retry = getattr(self.app.state, 'retry_shutdown', None)
                if retry is None:
                    raise RuntimeError('Native cleanup failed and has no retry callback; resources remain owned.')
                await retry()
            else:
                # A generator consumes its finally even if cleanup raises. Never
                # mistake a second __aexit__ on that generator for a retry.
                self.context_exited = True
                await self.context.__aexit__(None, None, None)
            self.app = self.context = None
            self.phase, self.automatic = 'off', False
        return self.status()

    async def wake(self):
        """Start a sleeping module because someone opened it or called one of its tools. Work left from another
        day stays held, and a module that is closing keeps closing."""
        if self.phase == 'off':
            try:
                await self.set(True)
            except Exception as error:
                raise ModuleStartError(f'{self.name} could not start: {error}') from error

    @asynccontextmanager
    async def use(self):
        async with self.lock:
            if self.phase != 'on':
                raise ValueError(f'{self.name} is OFF. Enable it explicitly in Modules.')
            task = asyncio.current_task()
            disconnect = asyncio.Event()
            self.requests[task] = disconnect
            app = self.app
        try:
            yield app, disconnect
        finally:
            self.requests.pop(task, None)

    async def request(self, scope, receive, send):
        # The child owns a distinct task: OFF can await it independently of its caller.
        async def run():
            async with self.use() as (app, disconnect):
                started = False
                async def native_receive():
                    incoming = asyncio.create_task(receive())
                    stopped = asyncio.create_task(disconnect.wait())
                    try:
                        done, _ = await asyncio.wait({incoming, stopped}, return_when=asyncio.FIRST_COMPLETED)
                        return {'type': 'http.disconnect'} if stopped in done else incoming.result()
                    finally:
                        for pending in (incoming, stopped):
                            if not pending.done():
                                pending.cancel()
                        await asyncio.gather(incoming, stopped, return_exceptions=True)
                async def native_send(message):
                    nonlocal started
                    if message['type'] == 'http.response.start':
                        started = True
                    if started and disconnect.is_set():
                        raise asyncio.CancelledError()
                    await send(message)
                from .global_model import scope as global_scope
                with global_scope():
                    await app(scope, native_receive, native_send)
        task = asyncio.create_task(run())
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            # Disconnect the stream, but don't lose an already dispatched mutation.
            event = self.requests.get(task)
            if event:
                event.set()
            await join_tasks([task])
            raise


def voice_tool(name: str) -> bool:
    return name == 'studio_voice' or name.startswith('voice_')


class Studio:
    def __init__(self, data_dir, *, port=8815, demo=False, factories=None, voice_provider=None):
        self.root, self.port = Path(data_dir).resolve(), port
        owns_generation = not factories
        factories = factories or {'generation': partial(generation, voice_provider=voice_provider), 'editing': editing}
        self.modules = {name: Module(name, factory, self.root, port, demo) for name, factory in factories.items()}
        self.voice = Module('voice', partial(voice_runtime, voice_provider=voice_provider), self.root, port, demo)
        self.projects = Projects(self.root)
        self.editing_handoff_lock = asyncio.Lock()
        if 'generation' in self.modules:
            original = self.modules['generation'].factory
            async def owned_generation(data_dir, port, demo, automatic):
                if owns_generation and (self.voice.phase != 'on' or automatic):
                    await self.voice.set(True, automatic)
                native = await original(data_dir, port, demo, automatic)
                loop = asyncio.get_running_loop()
                native.state.editing_handoff = lambda payload, context: asyncio.run_coroutine_threadsafe(
                    self.editing_handoff(native, payload, context), loop).result()
                return native
            self.modules['generation'].factory = owned_generation
        if owns_generation:
            self.modules['editing'].ready = lambda native: self._name_media(native.state.services)
        self.catalogs = catalog()
        if owns_generation:         # the Hub is asked from the host too, with both modules asleep; nothing is written
            from .hoard_link import family
            family.configure('prospero', str(self.root))
        self._proposals = None
        self._living = None
        self.copilot = None
        self.tools = {entry['name']: name for name, entries in self.catalogs.items() for entry in entries}
        if len(self.tools) != sum(map(len, self.catalogs.values())):
            raise ValueError('Native tool names collide; an explicit alias is required.')

    @property
    def proposals(self):
        if self._proposals is None:
            from .studio_proposals import build
            self._proposals = build(self)
        return self._proposals[0]

    @property
    def branch(self):
        return self.proposals and self._proposals[1]

    def token(self):
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / 'mcp-token'
        if path.is_file() and path.read_text(encoding='utf-8').strip():
            return path.read_text(encoding='utf-8').strip()
        from .hoard_link.atomic import write_text_atomic
        value = secrets.token_hex(32)
        write_text_atomic(path, value)
        return value

    async def close(self):
        await asyncio.gather(*(module.set(False) for module in (*self.modules.values(), self.voice)))
        if self._proposals is not None:
            await asyncio.to_thread(self.proposals.close)

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'lifespan':
            while True:
                message = await receive()
                if message['type'] == 'lifespan.startup':
                    await asyncio.to_thread(self.token)
                    await send({'type': 'lifespan.startup.complete'})
                elif message['type'] == 'lifespan.shutdown':
                    await self.close()
                    await send({'type': 'lifespan.shutdown.complete'})
                    return
        elif scope['type'] == 'http':
            try:
                await self.http(scope, receive, send)
            except ModuleDrainTimeout as error:
                await self.json(send, {'error': str(error), 'code': 'module_draining', 'module': error.status}, 503)
            except ModuleStartError as error:
                await self.json(send, {'error': str(error), 'code': 'module_failed'}, 503)
            except ValueError as error:
                await self.json(send, {'error': str(error)}, 409)

    @staticmethod
    async def json(send, body, status=200):
        raw = json.dumps(body, ensure_ascii=False).encode()
        await send({'type': 'http.response.start', 'status': status,
                    'headers': [(b'content-type', b'application/json; charset=utf-8')]})
        await send({'type': 'http.response.body', 'body': raw})

    @staticmethod
    async def body(receive):
        parts = []
        while True:
            message = await receive()
            if message['type'] == 'http.disconnect':
                raise asyncio.CancelledError()
            parts.append(message.get('body', b''))
            if not message.get('more_body'):
                return json.loads(b''.join(parts) or b'{}')

    @staticmethod
    def json_request(scope, receive, body):
        raw = json.dumps(body).encode()
        headers = [(key, value) for key, value in scope['headers'] if key != b'content-length']
        headers.append((b'content-length', str(len(raw)).encode()))
        sent = False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {'type': 'http.request', 'body': raw}
            return await receive()

        return dict(scope, headers=headers), replay

    async def voice_request(self, scope, receive, send, path, body=None):
        if path == '/api/agent/call' and not self.bridge_access(scope)[0]:
            return await self.json(send, {'error': 'Invalid MCP token.', 'code': 'unauthorized'}, 401)
        if self.voice.phase != 'on':
            await self.voice.set(True)
        if body is not None:
            scope, receive = self.json_request(scope, receive, body)
        child = dict(scope, path=path, raw_path=path.encode(), root_path='')
        mark = VOICE_CALLER.set(voice_origin(dict(scope.get('headers', [])), body))
        try:
            await self.voice.request(child, receive, send)
        finally:
            VOICE_CALLER.reset(mark)

    async def http(self, scope, receive, send):
        path, method = scope['path'], scope['method']
        voice_path = path.removeprefix('/generation') if path.startswith('/generation/') else path
        gen = self.modules.get('generation')
        generation_on = gen is not None and gen.phase == 'on'
        if not generation_on and method == 'GET':
            parts = voice_path.split('/')
            if len(parts) == 5 and parts[1:3] == ['api', 'assets'] and parts[4] == 'file':
                from .store import Store
                if await asyncio.to_thread(Store.has_voice_asset, self.root, parts[3]):
                    return await self.voice_request(scope, receive, send, voice_path)
        direct_tool = voice_path.removeprefix('/api/agent/').rstrip('/') if voice_path.startswith('/api/agent/') else ''
        if ((voice_tool(direct_tool) and direct_tool in self.tools)
                or voice_path.startswith(('/api/voice/', '/api/voices/'))
                or voice_path in ('/api/voice', '/api/voices')
                or (voice_path.startswith('/api/projects/') and voice_path.endswith('/voice'))
                or (not generation_on and (direct_tool == 'studio_cancel_job'
                                             or voice_path.startswith('/api/jobs/')))):
            return await self.voice_request(scope, receive, send, voice_path)
        if path.startswith(('/api/copilot/', '/api/family/', '/family/')):
            if self.copilot is None:
                from .studio_ui.api import create_app as family_app
                from .studio_proposals import install as install_proposals
                self.copilot = family_app(self.root, self.family_item)
                install_proposals(self.copilot, self.proposals, self.branch)
            return await self.copilot(scope, receive, send)
        if path == '/api/studio/objects' and method == 'GET':
            return await self.json(send, await self.object_catalog())
        if path.startswith('/api/agent/') and path.removeprefix('/api/agent/') in HOST_TOOLS:
            name = path.removeprefix('/api/agent/')
            body = await self.body(receive) if method == 'POST' else {}
            return await self.json(send, await self.host_tool(name, body))
        if path in ('/api/agent/tools', '/api/studio/catalog') and method == 'GET':
            return await self.json(send, {'app': 'prospero', 'tools': sum(self.catalogs.values(), [])})
        if path == '/api/studio/now' and method == 'GET':
            from urllib.parse import parse_qs
            project = parse_qs(scope.get('query_string', b'').decode('latin-1')).get('project', [''])[0]
            return await self.json(send, await self.now(project))
        if path == '/api/studio/editing-jobs' and method == 'GET':
            return await self.json(send, {'jobs': await asyncio.to_thread(self.editing_jobs)})
        if path in ('/api/studio/sources', '/api/studio/source') and method == 'GET':
            from urllib.parse import parse_qs
            project = parse_qs(scope.get('query_string', b'').decode('latin-1')).get('project', [''])[0]
            if path.endswith('s'):
                return await self.json(send, {'videos': await asyncio.to_thread(self.living.all)})
            return await self.json(send, {'source': await asyncio.to_thread(self.living.origin, project)})
        if path in ('/api/studio/video-from-thing', '/api/studio/video-update') and method == 'POST':
            body = await self.body(receive)
            return await self.answered(send, self.follow(path.rsplit('/', 1)[1].replace('-', '_'), body))
        if path == '/api/studio/modules' and method == 'GET':
            return await self.json(send, {'modules': [m.status() for m in self.modules.values()]})
        if path.startswith('/api/studio/modules/') and method == 'PUT':
            name = path.rsplit('/', 1)[1]
            body = await self.body(receive)
            if name not in self.modules or not isinstance(body.get('enabled'), bool) or not isinstance(body.get('automatic',False), bool):
                return await self.json(send, {'error':'Choose a module and boolean enabled value.'}, 400)
            self.token()
            try:
                result = await self.modules[name].set(bool(body.get('enabled')), bool(body.get('automatic')))
            except ModuleDrainTimeout:
                raise
            except Exception as error:
                return await self.json(send, {'error': str(error), 'module': self.modules[name].status()}, 503)
            return await self.json(send, result)
        if path == '/api/studio/projects':
            result = await asyncio.to_thread(self.projects.create, (await self.body(receive)).get('title')) if method == 'POST' else await asyncio.to_thread(self.projects.list)
            return await self.json(send, result)
        if path.startswith('/api/studio/projects/'):
            parts = path.split('/')
            project = parts[4]
            if len(parts) == 5 and method == 'GET':
                try:
                    record = await asyncio.to_thread(self.projects.get, project)
                except ValueError:
                    return await self.json(send, {'error': 'not_found'}, 404)
                return await self.json(send, record)
            if len(parts) == 6 and parts[5] == 'transfer' and method == 'POST':
                body = await self.body(receive)
                async with self.modules['generation'].use() as (source, _), self.modules['editing'].use() as (target, _):
                    result = await asyncio.to_thread(self.transfer, project, source, target, body)
                return await self.json(send, result)
        if path.startswith('/api/studio/artifacts/') and method == 'GET':
            parts = path.split('/')
            if len(parts) != 6:
                return await self.json(send, {'error':'not_found'}, 404)
            project = await asyncio.to_thread(self.projects.get, parts[4])
            receipt = next((t['receipt'] for t in project['transfers'] if t['receipt']['sha256'] == parts[5]), None)
            if receipt is None:
                return await self.json(send, {'error':'not_found'}, 404)
            from starlette.responses import FileResponse
            return await FileResponse(receipt['file'], media_type='application/xml',filename='timeline.xml')(scope,receive,send)
        if voice_path == '/api/agent/call' and method == 'POST':
            body = await self.body(receive)
            if not isinstance(body, dict):
                return await self.json(send, {'error': 'invalid_arguments'}, 422)
            probe = LINK_HEALTH['name']
            if probe in (body.get('name'), body.get('tool')):
                if not scope.get('lumiere.link_health'):
                    return await self.json(send, {'error': 'unknown_tool'}, 404)
                authorized, _ = self.bridge_access(scope)
                if not authorized:
                    return await self.json(send, {'error': 'unauthorized'}, 401)
                if any(body.get(key, {}) != {} for key in ('arguments', 'args')):
                    return await self.json(send, {'error': 'invalid_arguments'}, 400)
                return await self.json(send, {'ok': True, 'app': 'lumiere', 'status': 'ready'})
            if 'tool' in body and 'name' not in body:
                body['name'] = body.pop('tool')
            name = str(body.get('tool') or body.get('name') or '')
            if (voice_tool(name) and name in self.tools) or (name == 'studio_cancel_job' and not generation_on):
                return await self.voice_request(scope, receive, send, voice_path, body)
            if voice_path != path:
                scope, replay = self.json_request(scope, receive, body)
                return await self.native('generation', scope, replay, send, voice_path)
            if name in HOST_TOOLS:
                return await self.host_call(name, body, scope, send)
            if name in PROPOSAL_TOOLS:
                return await self.proposal_call(name, body, scope, send)
            module = self.tools.get(name)
            if not module:
                return await self.json(send, {'error': 'unknown_tool'}, 404)
            if await self.propose(name, module, body, scope, send):
                return None
            self.token()
            await self.modules[module].wake()
            # Native routers retain schemas, reasons, journal and per-agent token semantics.
            headers = dict(scope.get('headers', []))
            if module == 'editing' and self.modules[module].app is not None:
                given = headers.get(b'authorization', b'').decode()
                token_path = self.root / 'mcp-token'
                owner = token_path.read_text(encoding='utf-8').strip() if token_path.is_file() else ''
                if owner and secrets.compare_digest(given, 'Bearer ' + owner):
                    native_token = self.modules[module].app.state.services.token
                    scope = dict(scope, headers=[(k,v) for k,v in scope['headers'] if k != b'authorization'] +
                        [(b'authorization', ('Bearer '+native_token).encode())])
            scope, replay = self.json_request(scope, receive, body)
            return await self.native(module, scope, replay, send, '/api/agent/call')
        if direct_tool in self.tools and method == 'POST' and self.tools[direct_tool] == 'generation':
            headers = dict(scope.get('headers', []))
            if headers.get(b'x-hoard-mode') or headers.get(b'x-hoard-proposal') or (
                    headers.get(b'x-agent-session') and (self.root / 'proposals.db').is_file()):
                # The route of one tool, as the MCP bridge calls it: its arguments come split in address and body.
                from urllib.parse import parse_qsl
                body = await self.body(receive)
                scope, receive = self.json_request(scope, receive, body)
                query = dict(parse_qsl(scope.get('query_string', b'').decode('latin-1')))
                call = {'arguments': {**query, **(body if isinstance(body, dict) else {})}, 'reason': 'Propuesto por el agente'}
                call['reason'] = str(call['arguments'].pop('reason', '') or headers.get(b'x-agent-reason', b'').decode('latin-1') or call['reason'])
                if await self.propose(direct_tool, 'generation', call, scope, send):
                    return None
        for module in self.modules:
            prefix = '/' + module
            if path == prefix or path.startswith(prefix + '/'):
                if path in (prefix, prefix + '/') and method == 'GET':
                    # Opening a page is asking for it. The requests a forgotten tab keeps sending are not.
                    self.token()
                    await self.modules[module].wake()
                return await self.native(module, scope, receive, send, path[len(prefix):] or '/')
        if path == '/api/health' and method == 'GET':
            return await self.json(send, {'service': 'prosperos-hoard', 'modules': [m.status() for m in self.modules.values()]})
        if path == '/' or path.startswith('/studio-assets/'):
            filename = 'ui.html' if path == '/' else path.removeprefix('/studio-assets/')
            font = filename.startswith('fonts/') and len(Path(filename).parts) == 2 and Path(filename).suffix in {'.woff2','.txt'}
            if filename not in {'ui.html', 'studio.js', 'studio.css', 'shell.js', 'shell.css', 'native.js', 'family.js', 'family.css', 'app-icon.png'} and not font:
                return await self.json(send, {'error': 'not_found'}, 404)
            file = app_icon() if filename == 'app-icon.png' else Path(__file__).with_name('studio_ui') / filename
            from mimetypes import guess_type
            try:
                body = await asyncio.to_thread(file.read_bytes)
            except FileNotFoundError:  # a development checkout has no fonts folder: answer 404, never drop the connection
                return await self.json(send, {'error': 'not_found'}, 404)
            await send({'type': 'http.response.start', 'status': 200, 'headers': [(b'content-type', (guess_type(file)[0] or 'application/octet-stream').encode())]})
            return await send({'type': 'http.response.body', 'body': body})
        # Old generation paths remain callable when generation is explicitly ON.
        return await self.native('generation', scope, receive, send, path)

    async def now(self, project=''):
        """What the frame of every page shows: modules, work in progress in both and what waits for a decision. It starts nothing."""
        from .family_materials import Library
        jobs = []
        if self.modules['generation'].phase == 'on':
            async with self.modules['generation'].use() as (app, _):
                rows = await asyncio.to_thread(lambda: app.state.store.list_jobs(state='active', limit=20)['items'])
            for row in rows:
                params = row.get('params') or {}
                slug = params.get('slug')
                jobs.append({'module': 'generation', 'id': row['id'], 'state': 'running' if row['state'] == 'running' else 'waiting',
                             'progress': row.get('progress') or 0, 'kind': row['type'],
                             'label': str(params.get('name') or params.get('title') or slug or params.get('prompt') or row['type'].replace('_', ' '))[:80],
                             'url': f'/generation/#/productions/{slug}' if slug else '/generation/#/jobs'})
        if self.modules['editing'].phase == 'on':
            async with self.modules['editing'].use() as (app, _):
                rows = await asyncio.to_thread(lambda: app.state.services.jobs.list(state='active'))
            for row in rows[:20]:
                jobs.append({'module': 'editing', 'id': row['id'], 'state': 'running' if row['state'] == 'running' else 'waiting',
                             'progress': row.get('progress') or 0, 'kind': row['kind'], 'label': (row.get('label') or row['kind'])[:80],
                             'url': f"/editing/#/p/{row['project_id']}" if row.get('project_id') else '/generation/#/jobs'})

        def counted():
            library, counts = Library(self.root), {}
            if project:
                for key, table, extra in (('library', 'assets', ''), ('cast', 'characters', ' AND deleted_at IS NULL'), ('boards', 'boards', ''),
                                          ('timeline', 'timelines', ''), ('spaces', 'spaces', ' AND deleted_at IS NULL')):
                    rows = library.rows('generation', f'SELECT COUNT(*) n FROM {table} WHERE project_id=?{extra}', (project,))
                    counts[key] = rows[0]['n'] if rows else 0
                counts['video'] = sum(1 for state in library.states().values() if state.get('project_id') == project)
            waiting = 0
            if (self.root / 'proposals.db').is_file():
                waiting = sum(p['counts']['pending'] for p in self.proposals.list(status=('open', 'ready'), limit=200)['proposals'])
            return counts, waiting
        counts, waiting = await asyncio.to_thread(counted)
        return {'modules': [m.status() for m in self.modules.values()], 'jobs': jobs, 'counts': counts, 'proposals': waiting}

    def editing_jobs(self):
        """The editor's last jobs in the words of the studio's list; read without starting it."""
        from datetime import datetime, timezone
        from .family_materials import Library
        rows = Library(self.root).rows('editing', 'SELECT j.*, p.name AS project FROM jobs j LEFT JOIN projects p ON p.id = j.project_id '
                                               "WHERE NOT (j.kind = 'prepare' AND j.state = 'done') "
                                               'ORDER BY j.created_ts DESC LIMIT 80')
        return [{'id': r['id'], 'type': r['kind'], 'label': r['label'], 'lane': 'cpu', 'state': {'canceled': 'cancelled'}.get(r['state'], r['state']), 'progress': r['progress'],
                 'message': r['error'] or r['detail'], 'params': {}, 'outputs': {}, 'project_id': None, 'project': r['project'], 'module': 'editing',
                 'url': f"/editing/#/p/{r['project_id']}" if r['project'] else None,
                 'created_at': datetime.fromtimestamp(r['created_ts'], timezone.utc).isoformat(timespec='seconds')} for r in rows]

    async def object_catalog(self):
        result = {'generation': [], 'editing': []}
        if self.modules['generation'].phase == 'on':
            async with self.modules['generation'].use() as (app, _):
                def read():
                    store = app.state.store
                    return [{**p, 'timelines':store.list_timelines(p['id'])} for p in store.list_projects(limit=10000)['items']]
                result['generation'] = await asyncio.to_thread(read)
        if self.modules['editing'].phase == 'on':
            async with self.modules['editing'].use() as (app, _):
                from .editing.projects import list_projects
                result['editing'] = await asyncio.to_thread(list_projects, app.state.services)
        return result

    async def editing_handoff(self, source, payload, context):
        if self.modules['editing'].phase != 'on':
            return {'ok':False,'error':'Montaje está apagado. Actívalo en Módulos de Prospero.'}
        async with self.editing_handoff_lock, self.modules['editing'].use() as (target, _):
            project = await asyncio.to_thread(self.projects.project_for_timeline, context['timeline_id'])
            if project is None:
                project = (await asyncio.to_thread(self.projects.create, payload['title']))['id']
            shared = await asyncio.to_thread(self.transfer, project, source, target, context)
        result = dict(shared['transfers'][-1]['receipt']['result'])
        result.update(url='/editing/#/p/'+result['project_id'], studio_project=project)
        return {'ok':True,'result':result}

    def bridge_access(self, scope):
        from .hoard_link.tokens import check_bearer, bearer_of, lookup_agent_token
        given = dict(scope.get('headers', [])).get(b'authorization', b'').decode()
        path = self.root / 'mcp-token'
        token = path.read_text(encoding='utf-8').strip() if path.is_file() else ''
        if check_bearer(given, token):
            return True, None
        access = lookup_agent_token(self.root, bearer_of(given))
        return bool(access), access

    @staticmethod
    def caller(headers, body, access):
        """Who calls and in which session, as every router of the family reads it."""
        from .hoard_link.agent_journal import clean_identity

        def header(key):
            return headers.get(key, b'').decode('latin-1')
        agent = (access or {}).get('agent') or clean_identity(header(b'x-agent-id')) or clean_identity(body.get('agent')) or clean_identity(body.get('caller'))
        session = clean_identity(header(b'x-agent-session'), 120) or clean_identity(body.get('session'), 120)
        return agent or '', session or '', header

    async def proposal_call(self, name, body, scope, send):
        from .hoard_link.agentkit import AppError
        authorized, access = self.bridge_access(scope)
        if not authorized:
            return await self.json(send, {'error':'Invalid MCP token.','code':'unauthorized'}, 401)
        profile = (access or {}).get('profile', 'all')
        if profile == 'read_only' and not name.endswith(('_list', '_get')) or profile == 'drafts' and name in ('proposal_decide', 'proposal_undo'):
            return await self.json(send, {'error':'Token profile does not allow this operation.','code':'profile_forbidden'}, 403)
        agent, session, _ = self.caller(dict(scope.get('headers', [])), body, access)
        self.branch.loop = asyncio.get_running_loop()
        try:
            result = await asyncio.to_thread(self.proposals.call_tool, name, dict(body.get('arguments') or {}), agent=agent, session=session)
        except AppError as error:
            return await self.json(send, {'ok': False, **error.to_dict()}, error.status)
        return await self.json(send, result)

    async def propose(self, name, module, body, scope, send):
        """Answer a call that belongs to a proposal; False leaves it to the module that owns the tool."""
        from .hoard_link.agentkit import AppError
        authorized, access = self.bridge_access(scope)
        if not authorized:
            return False                          # the module gives its own refusal
        meta = next(t for t in self.catalogs[module] if t['name'] == name)
        write = not (meta.get('annotations') or {}).get('readOnlyHint', False)
        agent, session, header = self.caller(dict(scope.get('headers', [])), body, access)
        arguments = dict(body.get('arguments') or {})
        mode = str(arguments.get('_mode') or body.get('mode') or header(b'x-hoard-mode') or '')
        wanted = str(arguments.get('_proposal') or body.get('proposal') or header(b'x-hoard-proposal') or '')
        reason = str(body.get('reason') or arguments.pop('reason', '') or '').strip()[:300]
        if not (mode or wanted or session):
            return False
        if write and access and access['profile'] not in ('all', 'drafts'):
            return False
        self.branch.loop = asyncio.get_running_loop()
        try:
            apart = await asyncio.to_thread(self.proposals.plan, name, arguments, write=write, agent=agent, session=session,
                                            mode=mode, proposal=wanted, reason=reason)
            if apart is None:
                return False
            if write and len(reason) < 3:
                await self.json(send, {'error': 'Give a reason (3-300 characters).', 'code': 'reason_required'}, 400)
                return True
            await self.modules[module].wake()
            result = await asyncio.to_thread(apart)
        except AppError as error:
            await self.json(send, {'ok': False, **error.to_dict()}, error.status)
            return True
        except ValueError as error:
            await self.json(send, {'ok': False, 'error': str(error), 'code': getattr(error, 'code', None) or 'invalid'}, 400)
            return True
        await self.json(send, result)
        return True

    async def answered(self, send, work):
        from .hoard_link.agentkit import AppError
        try:
            return await self.json(send, await work)
        except AppError as error:
            return await self.json(send, {'ok': False, **error.to_dict()}, error.status)

    async def host_call(self, name, body, scope, send):
        from .hoard_link.agent_journal import Journal, clean_identity, summarize_args, digest_args, result_ids, mask_text
        headers = dict(scope.get('headers', []))
        authorized, access = self.bridge_access(scope)
        if not authorized:
            return await self.json(send, {'error':'Invalid MCP token.','code':'unauthorized'}, 401)
        meta = next(t for t in self.catalogs['host'] if t['name'] == name)
        arguments = dict(body.get('arguments') or {})
        reason = str(body.get('reason') or arguments.pop('reason', '')).strip()
        write = not meta['annotations']['readOnlyHint']
        if write and access and (access['profile'] == 'read_only' or
                (access['profile'] == 'drafts' and not meta['annotations']['draftSafeHint'])):
            return await self.json(send, {'error':'Token profile does not allow this operation.','code':'profile_forbidden'}, 403)
        if write and not 3 <= len(reason) <= 300:
            return await self.json(send, {'error':'Give a reason (3-300 characters).','code':'reason_required'}, 400)
        from .hoard_link.agentkit import AppError
        try:
            result = await self.host_tool(name, arguments, scope, reason)
        except AppError as error:
            return await self.json(send, {'ok': False, **error.to_dict()}, error.status)
        if write:
            await asyncio.to_thread(Journal(self.root, app='prospero').append, {
                'tool':name, 'args_digest':digest_args(arguments), 'args_summary':summarize_args(arguments),
                'reason':mask_text(reason), 'ok':True, 'ids':result_ids(result),
                'agent': (access or {}).get('agent') or clean_identity(headers.get(b'x-agent-id',b'').decode()),
                'session':clean_identity(headers.get(b'x-agent-session',b'').decode(),120),
                'undoable':False, 'not_undoable_reason':'draft_safe' if meta['annotations']['draftSafeHint'] else 'no_handler'})
        return await self.json(send, result)

    async def tool(self, name, arguments, scope, reason):
        """Call one native tool as the same caller, through the same checks and journal."""
        parts, status = [], 0

        async def collect(message):
            nonlocal status
            if message['type'] == 'http.response.start':
                status = message['status']
            else:
                parts.append(message.get('body', b''))

        async def receive():
            return {'type': 'http.request', 'body': json.dumps({'name': name, 'arguments': arguments, 'reason': reason}).encode()}

        await self.http(dict(scope, path='/api/agent/call', raw_path=b'/api/agent/call', method='POST', query_string=b''), receive, collect)
        result = json.loads(b''.join(parts) or b'{}')
        if status >= 400:
            raise ValueError(str(result.get('error') or status))
        return result

    async def render_video(self, args, scope, reason):
        """One finished file from any video of the studio, whichever module made it."""
        from .family_materials import Library
        from .hoard_link import fam_materials
        library = Library(self.root)
        job, production = str(args.get('job') or ''), str(args.get('production') or '')
        uri = f'hoard://prospero/production/{production}'
        if job.startswith('editing:'):
            state = await self.tool('job_status', {'job': job[8:]}, scope, reason)
            result = state.get('result') or {}
            return {'state': state['state'], 'job': job, 'progress': state.get('progress'), 'path': result.get('path') or result.get('file'),
                    'error': state.get('error') or None}
        if job.startswith('generation:'):
            state = await self.tool('studio_job', {'job_id': job[11:]}, scope, reason)
            done = next(iter(state.get('asset_ids') or []), None)
            path = await asyncio.to_thread(lambda: library.file((library.asset(done) or {}).get('file_path')))
            return {'state': state['state'], 'job': job, 'progress': state.get('progress'), 'path': str(path) if path else None,
                    'asset': fam_materials.uri_of('prospero', 'asset', done) if done else None, 'error': state.get('error') or None}
        if not production:
            raise ValueError('Give a production, or the job of a render already started.')
        if production.startswith('prj_'):
            started = await self.tool('render_start', {'project': production, 'preset': args.get('preset') or 'final'}, scope, reason)
            return {'state': 'queued', 'job': 'editing:' + started['job'], 'production': uri}
        state = (await asyncio.to_thread(library.states)).get(production)
        if state is None:
            raise ValueError('Unknown production.')
        timelines = (((state.get('done') or {}).get('timeline') or {}).get('timelines') or {})
        cut = timelines.get(args.get('aspect') or next(iter(timelines), ''))
        if not cut or not cut.get('timeline_id'):
            raise ValueError('This production has no cut yet. Continue it first (studio_production_continue).')
        ready = await asyncio.to_thread(library.asset, (cut.get('renders') or {}).get('final'))
        path = ready and library.file(ready['file_path'])
        if path:
            return {'state': 'done', 'job': 'generation:', 'path': str(path), 'asset': fam_materials.uri_of('prospero', 'asset', ready['id']), 'production': uri}
        started = await self.tool('studio_render', {'timeline_id': cut['timeline_id'], 'quality': 'final'}, scope, reason)
        return {'state': 'queued', 'job': 'generation:' + started['job']['id'], 'production': uri}

    async def clip_from_image(self, args, scope, reason):
        """Bring a picture in and make it move: the import and the animation other apps would have to chain by hand."""
        project = args.get('project')
        if not project:
            made = await self.tool('studio_create_project', {'name': str(args.get('title') or Path(str(args['path'])).stem)[:80]}, scope, reason)
            project = made['id']
        asset = await self.tool('studio_import', {'project': project, 'path': str(args['path']), 'kind': 'image'}, scope, reason)
        options = {k: args[k] for k in ('prompt', 'seconds', 'engine') if args.get(k) not in (None, '')}
        started = await self.tool('studio_animate', {'asset_id': asset['id'], **options}, scope, reason)
        return {'state': 'queued', 'job': started['job']['id'], 'project': project, 'image': f"hoard://prospero/asset/{asset['id']}"}

    @property
    def living(self):
        if self._living is None:
            from .living import Living
            self._living = Living(self)
        return self._living

    async def follow(self, name, args, agent='', session=''):
        from .hoard_link.agentkit import AppError
        from .editing.board_montage import DeliveryError
        self.branch.loop = asyncio.get_running_loop()
        await self.modules['editing'].wake()
        try:
            if name == 'video_from_thing':
                return await asyncio.to_thread(self.living.create, str(args['uri']), str(args.get('title') or ''), str(args.get('shape') or ''))
            if name == 'video_update':
                return await asyncio.to_thread(partial(self.living.update, str(args['production']), agent=agent, session=session))
            return {'videos': await asyncio.to_thread(self.living.all)}
        except DeliveryError as error:
            raise AppError(error.code, 'One of its pictures or sounds is in a format the editor cannot open.', status=422) from error

    async def host_tool(self, name, args, scope=None, reason=''):
        needed = {'video_from_thing': 'uri', 'video_update': 'production', 'clip_from_image': 'path'}.get(name)
        if needed and not str(args.get(needed) or '').strip():
            raise ValueError(f'{name} needs {needed}.')
        if name in ('video_from_thing', 'video_update', 'video_sources'):
            return await self.follow(name, args)
        if name in ('video_export', 'clip_from_image'):
            if scope is None:
                raise ValueError('Call this tool through /api/agent/call.')
            return await (self.render_video if name == 'video_export' else self.clip_from_image)(args, scope, reason or 'Finish a video for another app')
        if name == 'audiovisual_objects':
            return await self.object_catalog()
        if name == 'studio_modules':
            return {'modules':[m.status() for m in self.modules.values()]}
        if name == 'studio_module_set':
            if args.get('module') not in self.modules or not isinstance(args.get('enabled'), bool) or not isinstance(args.get('automatic',False), bool):
                raise ValueError('Choose a module and a boolean enabled value.')
            self.token()
            return await self.modules[args['module']].set(args['enabled'], args.get('automatic', False))
        if name == 'audiovisual_projects':
            return await asyncio.to_thread(self.projects.get, args['project']) if args.get('project') else await asyncio.to_thread(self.projects.list)
        if name == 'studio_project_create':
            return await asyncio.to_thread(self.projects.create, args.get('title', ''))
        if name == 'studio_project_transfer':
            async with self.modules['generation'].use() as (source, _), self.modules['editing'].use() as (target, _):
                return await asyncio.to_thread(self.transfer, args['project'], source, target, args)
        raise ValueError('Unknown studio operation.')

    async def family_item(self, item):
        from .family_items import editing_item, generation_item

        kind, key = item["kind"], item["id"]
        if item["app"] == "prospero" and kind == "studio-project":
            from .family_items import Item

            title = await asyncio.to_thread(self.projects.title, key)
            return Item(title, f"/?manage&from=hoard&project={key}", related=True) if title else None
        module = {"prospero": "generation", "lumiere": "editing"}.get(item["app"])
        if item["app"] == "prospero" and kind == "production" and key.startswith("prj_"):
            module = "editing"      # a production made on the timeline, not by the song pipeline
        owner = self.modules.get(module)
        if owner is not None and owner.phase == "off":
            from .family_items import sleeping_item

            return sleeping_item(module, kind, key)
        if owner is None or owner.phase != "on":
            return None
        try:
            async with owner.use() as (app, _):
                if module == "generation":
                    return await asyncio.to_thread(generation_item, app.state.store, kind, key)
                return await asyncio.to_thread(editing_item, app.state.services, kind, key)
        except (KeyError, ValueError):
            return None

    async def native(self, name, scope, receive, send, path):
        from .studio_response import NativeResponse
        # ASGI keeps the public path intact; routers subtract root_path. A
        # stripped path plus a prefixed root makes nested StaticFiles mounts
        # look for assets/assets instead of the packaged asset.
        child_path = '/' + name + path
        child = dict(scope, path=child_path, raw_path=child_path.encode(), root_path='/' + name,
            headers=[(k, v) for k, v in scope.get('headers', []) if k != b'accept-encoding'])      # plain, so it can be read here; the studio compresses
        child['asgi'] = {**scope.get('asgi', {}), 'spec_version': '2.3'}
        await self.modules[name].request(child, receive, NativeResponse(send, name, self.port))

    def _name_media(self, services):
        """What came from the library keeps the name it has there, instead of that of its file."""
        from .family_materials import Library
        library = Library(self.root)
        for row in services.db.query("SELECT id, name FROM media WHERE name GLOB 'a_[0-9A-Z]*'"):
            name = (library.asset(row['name']) or {}).get('name')
            if name:
                services.db.execute('UPDATE media SET name = ? WHERE id = ?', (name.replace('@', '')[:200], row['id']))

    def transfer(self, project, source, target, body):
        from . import exporters, productions
        from .editing.timeline_import import project_from_timeline
        from .editing.projects import doc
        from .hoard_link.atomic import write_text_atomic
        import hashlib
        shared = self.projects.get(project)
        store = source.state.store
        tid = str(body.get('timeline_id') or '')
        timeline = store.get_timeline(tid)
        production = str(body.get('production') or '')
        production_state = productions.load_state(store.data_dir, production) if production else None
        if production_state and production_state.get('project_id') != timeline['project_id']:
            raise ValueError('The production and timeline belong to different projects.')
        def lookup(aid):
            asset = store.get_asset(aid)
            path = Path(asset['file_path'])
            path = path if path.is_absolute() else store.data_dir / path
            return {**asset, 'path': str(path.resolve()), 'name': asset.get('name') or aid}
        xml = exporters.to_xmeml(timeline, lookup)
        sha = hashlib.sha256(xml.encode()).hexdigest()
        if body.get('reuse') and shared['transfers']:
            latest = shared['transfers'][-1]
            receipt = latest['receipt']
            target_id = receipt['result']['project_id']
            same_source = any(item['id'] == latest['source'] and item['native_id'] == tid for item in shared['objects'])
            if same_source and receipt['sha256'] == sha and target.state.services.db.one(
                    'SELECT id FROM projects WHERE id=?', (target_id,)):
                return shared
        folder = self.root / 'studio-artifacts' / project
        folder.mkdir(parents=True, exist_ok=True)
        xml_path = folder / (sha + '.xml')
        if not xml_path.exists():
            write_text_atomic(xml_path, xml)
        result = project_from_timeline(target.state.services, title=timeline.get('name') or tid, fcpxml_path=str(xml_path))
        self._name_media(target.state.services)
        target_id = result['project_id']
        asset_ids = {c.get('asset_id') for t in timeline.get('tracks', []) for c in t.get('clips', []) if c.get('asset_id')}
        if timeline.get('audio_asset_id'):
            asset_ids.add(timeline['audio_asset_id'])
        source_link = self.projects.link(project, 'generation', 'timeline', tid,
            f'/generation/#/p/{timeline["project_id"]}/timeline/{tid}',
            {'timeline': timeline, 'production': production_state, 'assets':[lookup(aid) for aid in sorted(asset_ids)]})
        target_link = self.projects.link(project, 'editing', 'project', target_id,
            f'/editing/#/p/{target_id}', {'result': result, 'project': doc(target.state.services, target_id).dump()})
        return self.projects.receipt(project, source_link['id'], target_link['id'],
            {'format': 'xmeml', 'sha256': sha, 'file': str(xml_path), 'result': result})


def create_app(data_dir, **kwargs):
    from .hoard_link.fast import Shrink
    from .hoard_link.guard import GuardMiddleware, parse_allowed_hosts
    import os
    studio = Studio(data_dir, **kwargs)
    from .compat_mcp import install
    guarded = GuardMiddleware(Shrink(install(studio)), port_getter=lambda: studio.port,
        allowed=parse_allowed_hosts(os.environ.get('PROSPERO_ALLOWED_HOSTS', '')), strict_ports=True)
    guarded.studio = studio
    return guarded
