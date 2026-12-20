"""Exercise the speech migration over the owner and the family tool contract."""
import asyncio
from pathlib import Path
import wave

import httpx
import pytest

from prosperos_hoard import family_tools, voice_engines, voice_lab
from prosperos_hoard.jobs import JobQueue, VOICE_JOB_TYPES
from prosperos_hoard.store import Store
from prosperos_hoard.studio import create_app
from prosperos_hoard.voice_provider import CALLER, LEGACY_RETURN_REASON, VERSION, VoiceProvider, VoiceProviderError


def build_wav(path):
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(b"\x35\x04" * 2400)
    return path.read_bytes()


@pytest.fixture
def speech_file(tmp_path):
    path = tmp_path / "resident.wav"
    wav = build_wav(path)
    return path, wav


class Boltagon:
    engine = "qwen3-tts"

    def __init__(self, speech_file):
        self.path, self.wav = speech_file
        self.calls = []
        self.submissions = []
        self.available = {"boltagon", "cyrano"}
        self.tool_available = True
        self.finish = None

    def __call__(self, app, tool, args, timeout):
        self.calls.append((app, tool, args))
        if app not in self.available:
            return {"ok": False, "status": 404, "error": {"code": "app_missing"}}
        if tool == "voice_status":
            assert args["version"] == VERSION
            return {"ok": True, "result": {"version": VERSION, "state": "ready", "engine_id": self.engine}}
        assert tool == "voice_tts"
        self.submissions.append((app, args))
        if not self.tool_available:
            return {"ok": False, "status": 404, "error": {"code": "unknown_tool"}}
        if self.finish is not None:
            return self.finish(app, args)
        return self.result()

    def result(self):
        return {"ok": True, "status": 200, "result": {"ok": True, "version": VERSION,
                "engine_id": self.engine, "via": "cyrano", "path": str(self.path), "bytes": len(self.wav)}}


@pytest.fixture
def local_engine(monkeypatch, speech_file):
    from prosperos_hoard import api, engine

    class Local(voice_engines.TTSEngine):
        id = "piper"
        capabilities = voice_engines.EngineCapabilities()
        calls = []

        def is_installed(self):
            return True

        def synthesize(self, text, **options):
            self.calls.append((text, options))
            return speech_file[1]

    local = Local()
    monkeypatch.setattr(voice_engines, "default_tts_engines", lambda **options: [local])
    monkeypatch.setattr(engine, "_object_info", lambda backend: {})
    monkeypatch.setattr(api.family, "emit", lambda *args, **kwargs: False)
    return local


def test_primary_and_compatibility_id_preserve_voice_arguments(tmp_path, speech_file):
    double = Boltagon(speech_file)
    double.available = {"cyrano"}
    store = Store(tmp_path / "profile", voice_provider=VoiceProvider(double))

    def forbidden_engines():
        raise AssertionError("A remote voice must not look for a local speech engine")

    response = family_tools.tts(store, forbidden_engines, text="Bon dia", voice=None, lang="en-GB", speed=1.25)
    assert response["ok"] and response["version"] == VERSION and response["via"] == "boltagon"
    assert response["engine_id"] == "qwen3-tts"
    assert Path(response["path"]).read_bytes() == speech_file[1]
    assert Path(response["path"]).is_relative_to(store.data_dir)
    assert double.calls[0][:2] == ("boltagon", "voice_status")
    app, args = double.submissions[0]
    assert app == "cyrano"
    assert args | {"reason": ""} == {"version": VERSION, "text": "Bon dia", "lang": "en-GB",
        "voice": "default", "speed": 1.25, "engine": "qwen3-tts", "origin": "prospero", "reason": ""}


@pytest.mark.parametrize("failure", ["app_down", "tool_missing"])
def test_local_reserve_only_when_work_was_not_submitted(tmp_path, speech_file, local_engine, failure):
    double = Boltagon(speech_file)
    if failure == "app_down":
        double.available = set()
    else:
        double.tool_available = False
    store = Store(tmp_path / "profile", voice_provider=VoiceProvider(double))
    result = family_tools.tts(store, [local_engine], text="Reserva", voice=None, lang="es")
    assert result["via"] == "prospero" and result["engine_id"] == "piper"
    assert [text for text, _ in local_engine.calls] == ["Reserva"]
    assert len(double.submissions) == (failure == "tool_missing")


def test_named_voice_other_language_and_explicit_reserve_stay_local(tmp_path, speech_file, local_engine):
    double = Boltagon(speech_file)
    store = Store(tmp_path / "profile", voice_provider=VoiceProvider(double))
    for options in ({"voice": "es_ES-named", "lang": "es"}, {"voice": None, "lang": "fr"},
                    {"voice": None, "lang": "es", "local_only": True}):
        response = family_tools.tts(store, [local_engine], text="Locale", **options)
        assert response["via"] == "prospero"
    assert double.calls == []
    assert local_engine.calls[0][1]["voice_ref"] == "es_ES-named"
    assert local_engine.calls[1][1]["language"] == "fr"


def test_uncertain_submission_preserves_receipt_and_does_not_resynthesize(tmp_path, speech_file, local_engine):
    double = Boltagon(speech_file)
    double.finish = lambda app, args: {"ok": False, "status": None, "submission_unknown": True}
    store = Store(tmp_path / "profile", voice_provider=VoiceProvider(double))
    with pytest.raises(VoiceProviderError, match="recibo") as caught:
        family_tools.tts(store, [local_engine], text="Una vez", voice=None, lang="es")
    assert caught.value.code == "voice_outcome_unknown"
    assert len(double.submissions) == 1
    assert local_engine.calls == []


def test_known_pending_receipt_is_polled_on_the_same_identity(tmp_path, speech_file):
    job_id = "a" * 32
    double = Boltagon(speech_file)

    def resolve(app, tool, args, timeout):
        if tool == "voice_status" and args.get("job_id"):
            assert args["job_id"] == job_id and app == "boltagon"
            result = double.result()["result"]
            return {"ok": True, "result": {"job": {**result, "job_id": job_id, "state": "succeeded"}}}
        return double(app, tool, args, timeout)

    double.finish = lambda app, args: {"ok": False, "status": 504,
                                      "error": {"code": "timeout", "details": {"job_id": job_id}}}
    store = Store(tmp_path / "profile", voice_provider=VoiceProvider(resolve))
    assert family_tools.tts(store, [], text="Una entrega", voice=None, lang="es")["via"] == "boltagon"
    assert len(double.submissions) == 1


def test_only_voice_runtime_recovers_and_claims_voice_jobs(tmp_path):
    root = tmp_path / "profile"
    voice_store = Store(root, connection_owner=object())
    gen_store = Store(root, connection_owner=object())
    speech = voice_store.create_job("audiobook", "cpu", {})
    video = gen_store.create_job("compose_song", "cpu", {})
    voice_store.update_job(speech["id"], state="running")
    gen_store.update_job(video["id"], state="running")

    assert gen_store.requeue_running_jobs(exclude_types=VOICE_JOB_TYPES) == 1
    assert voice_store.get_job(speech["id"])["state"] == "running"
    assert voice_store.requeue_running_jobs(types=VOICE_JOB_TYPES) == 1
    voice_queue = JobQueue(voice_store, voice_only=True)
    gen_queue = JobQueue(gen_store, external_voice_jobs=True)
    assert voice_queue._claim("cpu")["id"] == speech["id"]
    assert gen_queue._claim("cpu")["id"] == video["id"]

    from prosperos_hoard.db import close_all
    close_all(root, owner=gen_store.connection_owner)
    assert voice_store.get_job(speech["id"])["state"] == "running"
    close_all(root, owner=voice_store.connection_owner)


def test_shared_agent_tts_with_generation_off_and_real_gateway_callback(tmp_path, speech_file, local_engine):
    double = Boltagon(speech_file)
    profile = tmp_path / "profile"

    async def forbidden(*args):
        raise AssertionError("The generation or editing app started for a voice request")

    app = create_app(profile, port=64949, voice_provider=VoiceProvider(double),
                     factories={"generation": forbidden, "editing": forbidden})
    token = app.studio.token()

    async def check():
        headers = {"Authorization": "Bearer " + token}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://127.0.0.1:64949", headers=headers) as client:
            async def call(name, arguments, *, caller="qa", prefix=""):
                response = await client.post(prefix + "/api/agent/call",
                    json={"tool": name, "caller": caller, "arguments": arguments})
                assert response.status_code == 200, response.text
                return response.json()

            arguments = {"text": "Sigue en frío", "lang": "es-ES", "reason": "Comprobar la voz en frío"}
            tools = await client.get("/api/agent/tools")
            assert tools.status_code == 200
            assert "voice_tts" in {row["name"] for row in tools.json()["tools"]}
            assert app.studio.voice.phase == "off"

            response = await call("voice_tts", arguments)
            assert response["via"] == "boltagon"
            assert len(double.submissions) == 1
            assert app.studio.modules["generation"].phase == "off"
            assert app.studio.voice.phase == "on"
            assert [thread.name for thread in app.studio.voice.app.state.queue._threads] == ["job-worker-cpu"]
            malformed = await client.post("/api/agent/voice_tts", content="null",
                                          headers={"Content-Type": "application/json"})
            assert malformed.status_code == 422
            marked = await client.post("/api/agent/voice_tts", json={
                "text": "Reserva directa", "lang": "es", "origin": "cyrano",
            })
            assert marked.status_code == 200 and marked.json()["via"] == "prospero"
            assert len(double.submissions) == 1
            local_engine.calls.clear()

            loop = asyncio.get_running_loop()

            def bounce(owner, args):
                # This is the Prospero delegation envelope from #3945. Exercise
                # a second request while the outside submission still waits.
                callback_args = {"text": args["text"], "lang": args["lang"], "reason": LEGACY_RETURN_REASON}
                result = asyncio.run_coroutine_threadsafe(
                    call("voice_tts", callback_args, caller="cyrano"), loop).result(timeout=8)
                return {"ok": True, "result": result, "status": 200}

            double.finish = bounce
            local = await call("voice_tts", arguments, prefix="/generation")
            assert local["via"] == "prospero" and local["engine_id"] == "piper"
            assert len(double.submissions) == 2
            assert len(local_engine.calls) == 1

    async def run():
        try:
            await check()
        finally:
            await app.studio.close()

    asyncio.run(run())


def test_links_audiobook_mp3_transcript_status_and_cancel_with_generation_off(tmp_path, speech_file, local_engine):
    from prosperos_hoard.backend import ffmpeg_path

    if not ffmpeg_path():
        pytest.skip("ffmpeg is needed to verify the real MP3")
    double = Boltagon(speech_file)

    async def forbidden(*args):
        raise AssertionError("Voice work started a generation or editing module")

    app = create_app(tmp_path / "profile", port=64949, voice_provider=VoiceProvider(double),
                     factories={"generation": forbidden, "editing": forbidden})
    token = app.studio.token()

    async def check():
        headers = {"Authorization": "Bearer " + token}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://127.0.0.1:64949", headers=headers) as client:
            async def call(name, arguments):
                reply = await client.post("/api/agent/call",
                    json={"name": name, "caller": "links", "arguments": arguments})
                assert reply.status_code == 200, reply.text
                return reply.json()

            original = await call("voice_audiobook", {
                "text": "Primera frase. Segunda frase.", "title": "Lectura de prueba",
                "voice": {"engine_id": "piper", "language": "es"}, "format": "mp3",
                "reason": "Leer el enlace en voz alta", "wait_s": 0,
            })
            job_id = original["job"]["id"]
            done = await call("voice_job", {"job_id": job_id, "wait_s": 12})
            assert done["state"] == "done", done
            assert done["outputs"]["format"] == "mp3" and done["outputs"]["sentence_count"] == 2
            assert done["outputs"]["chapters"]
            for kind in ("final", "srt", "lrc"):
                response = await client.get(f"/api/voice/audiobook/{job_id}/download", params={"file": kind})
                assert response.status_code == 200, response.text if kind != "final" else response.status_code
                assert response.content
                if kind == "srt":
                    assert "Primera frase." in response.text and " --> " in response.text
            assert [args["text"] for _, args in double.submissions] == ["Primera frase.", "Segunda frase."]
            assert not local_engine.calls
            assert app.studio.modules["generation"].phase == "off"

            # A queued job of the same type can still be cancelled through
            # the original generic agent tool when generation is off.
            store = app.studio.voice.app.state.store
            held = store.create_job("audiobook", "cpu", {})
            app.studio.voice.app.state.queue._held_jobs.add(held["id"])
            cancelled = await call("studio_cancel_job", {"job_id": held["id"], "reason": "Cancelar el trabajo de prueba"})
            assert cancelled["state"] == "cancelled"

    async def run():
        try:
            await check()
        finally:
            await app.studio.close()

    asyncio.run(run())


def test_dubbing_uses_resident_wav_then_keeps_local_timing(tmp_path, speech_file, local_engine):
    from prosperos_hoard import dubbing
    from prosperos_hoard.backend import ffmpeg_path

    if not ffmpeg_path():
        pytest.skip("ffmpeg is needed to verify the fitted dub WAV")
    double = Boltagon(speech_file)
    store = Store(tmp_path / "profile", voice_provider=VoiceProvider(double))
    clips = tmp_path / "clips"
    clips.mkdir()
    segment = {"index": 0, "start_s": 1.0, "end_s": 1.4, "translated_text": "Primera toma."}
    dubbing._synthesize_and_fit_segment(store, [local_engine], {"language": "es"}, segment, clips)
    assert segment["engine_id"] == "qwen3-tts"
    assert segment["fitted_path"].is_file()
    assert (clips / "seg0000.raw.wav").read_bytes() == speech_file[1]
    assert segment["start_s"] == 1.0 and segment["end_s"] == 1.4
    assert not local_engine.calls
    assert double.submissions[0][1]["text"] == "Primera toma."


def test_resumed_batch_keeps_its_provider_instead_of_mixing_voices(tmp_path, speech_file, local_engine):
    double = Boltagon(speech_file)
    store = Store(tmp_path / "profile", voice_provider=VoiceProvider(double))
    job = tmp_path / "job"
    job.mkdir()
    spec = {"language": "es"}
    fresh = voice_lab.pin_speech(store, spec, job, legacy_audio=False)
    assert voice_lab.synthesize_with_spec(store, [local_engine], fresh, "Primera")[1] == "qwen3-tts"

    double.available = set()
    resumed = voice_lab.pin_speech(store, spec, job, legacy_audio=True)
    with pytest.raises(VoiceProviderError, match="voz elegida"):
        voice_lab.synthesize_with_spec(store, [local_engine], resumed, "Segunda")
    assert not local_engine.calls

    old = tmp_path / "old-job"
    old.mkdir()
    double.available = {"boltagon"}
    reused = voice_lab.pin_speech(store, spec, old, legacy_audio=True)
    assert voice_lab.synthesize_with_spec(store, [local_engine], reused, "Legado")[1] == "piper"
    assert len(double.submissions) == 1


def test_origin_marker_passed_back_verbatim_also_forces_local(tmp_path, speech_file, local_engine):
    from prosperos_hoard.voice_provider import origin

    double = Boltagon(speech_file)
    store = Store(tmp_path / "profile", voice_provider=VoiceProvider(double))
    marker = CALLER.set(origin({}, {"arguments": {"origin": "prospero"}}))
    try:
        result = family_tools.tts(store, [local_engine], text="Sin rebote", voice=None, lang="es")
    finally:
        CALLER.reset(marker)
    assert result["via"] == "prospero"
    assert not double.calls


def test_real_mcp_tool_calls_owner_with_generation_off(tmp_path, speech_file, local_engine, monkeypatch):
    import json

    from fastapi.testclient import TestClient

    monkeypatch.setenv("PROSPERO_CATALOG_BUILD", "1")
    monkeypatch.setenv("PROSPERO_URL", "http://127.0.0.1:64949")
    from prosperos_hoard import mcp_server

    double = Boltagon(speech_file)
    profile = tmp_path / "profile"
    monkeypatch.setenv("PROSPERO_TOKEN_FILE", str(profile / "mcp-token"))
    monkeypatch.delenv("PROSPERO_TOKEN", raising=False)

    async def forbidden(*args):
        raise AssertionError("MCP enabled generation")

    app = create_app(profile, port=64949, voice_provider=VoiceProvider(double),
                     factories={"generation": forbidden, "editing": forbidden})
    monkeypatch.setattr(mcp_server, "_URL_ERROR", None)
    monkeypatch.setattr(mcp_server, "_token_state", {"explicit": False, "refused": False})
    with TestClient(app, base_url="http://127.0.0.1:64949") as client:
        monkeypatch.setattr(mcp_server, "_client", client)
        listed = asyncio.run(mcp_server.mcp.list_tools())
        metadata = next(tool for tool in listed if tool.name == "voice_tts")
        assert metadata.inputSchema["properties"]["local_only"]["type"] == "boolean"
        reply = asyncio.run(mcp_server.mcp.call_tool("voice_tts", {
            "text": "This is a test.", "lang": "en-GB", "reason": "Exercise the isolated voice bridge",
        }))
        blocks = reply[0] if isinstance(reply, tuple) else reply
        result = json.loads(next(block.text for block in blocks if block.type == "text"))
        assert result["ok"] and result["via"] == "boltagon" and result["engine_id"] == double.engine
        assert Path(result["path"]).read_bytes() == speech_file[1]
        assert app.studio.modules["generation"].phase == "off"


def test_hub_transport_uses_registered_ids_and_returns_the_v0_receipt(tmp_path, speech_file, monkeypatch):
    from prosperos_hoard import voice_provider

    token_path = tmp_path / "token"
    token_path.write_text("private-fixture-token", encoding="utf-8")
    expected_base = "http://127.0.0.1:64951/api/apps/boltagon/call"
    requests = []

    def fetch(url, body, *, headers, timeout):
        assert url == expected_base
        assert headers["Authorization"] == "Bearer private-fixture-token"
        assert timeout == body["timeout_s"] + 2
        requests.append(body)
        if body["tool"] == "voice_status":
            return 200, {"ok": True, "result": {"state": "cold", "engine_id": "qwen3-tts", "version": VERSION}}, ""
        path, wav = speech_file
        return 200, {"ok": True, "result": {"ok": True, "version": VERSION, "engine_id": "qwen3-tts",
                    "path": str(path), "bytes": len(wav)}}, ""

    monkeypatch.setattr(voice_provider, "fetch_detailed", fetch)
    provider = VoiceProvider.through_hub("http://127.0.0.1:64951", token_path)
    speech = provider.synthesize("Hello", {"language": "en"})
    assert speech.wav == speech_file[1]
    assert [request["tool"] for request in requests] == ["voice_status", "voice_tts"]
    assert requests[1]["arguments"]["origin"] == "prospero"


def test_project_voice_line_saves_the_resident_wav_as_a_normal_asset(tmp_path, speech_file, local_engine):
    from prosperos_hoard import engine
    from prosperos_hoard.backend import ffmpeg_path

    if not ffmpeg_path():
        pytest.skip("ffmpeg is needed to verify the waveform and audio asset")
    double = Boltagon(speech_file)
    store = Store(tmp_path / "profile", voice_provider=VoiceProvider(double))
    project_id = store.create_project("Synthetic narration")["id"]
    asset = engine.voice_line(store, object(), project_id, "Locución de una escena", speed=1.2)
    assert asset["kind"] == "audio" and asset["project_id"] == project_id
    assert asset["recipe"]["provider"] == "boltagon:qwen3-tts"
    assert (store.data_dir / asset["file_path"]).read_bytes() == speech_file[1]
    assert double.submissions[0][1]["speed"] == 1.2
    assert not local_engine.calls


def test_saved_voice_asset_streams_and_downloads_without_generation(tmp_path, speech_file, monkeypatch):
    from prosperos_hoard import audio

    monkeypatch.setattr(audio, "probe_duration_s", lambda path: 0.1)
    root = tmp_path / "profile"
    store = Store(root)
    project = store.create_project("Synthetic speech")["id"]
    (store.assets_dir / "ordinary.wav").write_bytes(speech_file[1])
    ordinary = store.create_asset(project_id=project, kind="audio", file_path="assets/ordinary.wav")

    async def forbidden(*args):
        raise AssertionError("A voice output must not start generation")

    async def serve():
        app = create_app(root, port=64949, voice_provider=VoiceProvider(Boltagon(speech_file)),
                         factories={"generation": forbidden, "editing": forbidden})
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://127.0.0.1:64949") as client:
                ordinary_read = await client.get(f"/api/assets/{ordinary['id']}/file")
                assert ordinary_read.status_code == 409
                assert app.studio.voice.phase == "off"
                spoken = await client.post("/api/voice/speak", json={"project": project, "text": "Una locución"})
                assert spoken.status_code == 200, spoken.text
                return spoken.json()["id"]
        finally:
            await app.studio.close()

    async def check():
        asset_id = await serve()
        app = create_app(root, port=64949, factories={"generation": forbidden, "editing": forbidden})
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://127.0.0.1:64949") as client:
                assert app.studio.voice.phase == "off"
                for prefix in ("", "/generation"):
                    url = f"{prefix}/api/assets/{asset_id}/file"
                    playback = await client.get(url)
                    assert playback.status_code == 200 and playback.content == speech_file[1]
                    assert playback.headers["content-type"] == "audio/wav"
                    assert "content-disposition" not in playback.headers
                    download = await client.get(url, params={"download": "true"})
                    assert download.status_code == 200 and download.content == speech_file[1]
                    assert download.headers["content-disposition"].startswith("attachment;")
                assert app.studio.modules["generation"].phase == "off"
        finally:
            await app.studio.close()

    asyncio.run(check())


@pytest.mark.parametrize("voice_already_started", [False, True])
def test_generation_resume_releases_held_voice_jobs_without_resetting_new_work(
        tmp_path, monkeypatch, voice_already_started):
    from threading import Event
    from prosperos_hoard import voice_pipelines

    root = tmp_path / "profile"
    store = Store(root)
    held = store.create_job("audiobook", "cpu", {"title": "Trabajo anterior"})
    store.update_job(held["id"], state="running")
    handled = []
    new_started, new_finish = Event(), Event()

    def render(_, backend, job, progress):
        handled.append(job["id"])
        if job["id"] != held["id"]:
            new_started.set()
            assert new_finish.wait(30)
        progress(0.5, "synthetic narration")
        return {"format": "mp3"}

    worker = JobQueue._worker_loop

    def voice_worker(queue, lane, target=None):
        if queue.voice_only:
            worker(queue, lane, target)

    monkeypatch.setattr(voice_pipelines, "audiobook_job", render)
    monkeypatch.setattr(JobQueue, "_worker_loop", voice_worker)
    app = create_app(root, port=64949)

    async def check():
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://127.0.0.1:64949",
                                         headers={"Authorization": "Bearer " + app.studio.token()}) as client:
                async def status(job_id, wait_s=0):
                    response = await client.post("/api/agent/call", json={
                        "name": "voice_job", "arguments": {"job_id": job_id, "wait_s": wait_s},
                    })
                    assert response.status_code == 200, response.text
                    return response.json()

                if voice_already_started:
                    assert (await status(held["id"]))["state"] == "running"
                    queue = app.studio.voice.app.state.queue
                    fresh = queue.enqueue("audiobook", "cpu", {"title": "Trabajo activo"})
                    assert await asyncio.to_thread(new_started.wait, 6)
                else:
                    assert app.studio.voice.phase == "off"

                enabled = await client.put("/api/studio/modules/generation",
                                           json={"enabled": True, "automatic": True})
                assert enabled.status_code == 200, enabled.text
                if voice_already_started:
                    assert app.studio.voice.app.state.queue is queue
                    assert (await status(fresh["id"]))["state"] == "running"
                    assert (await status(held["id"]))["state"] == "queued"
                    new_finish.set()
                    assert (await status(fresh["id"], 6))["state"] == "done"
                    assert handled.count(fresh["id"]) == 1

                recovered = await status(held["id"], 6)
                assert recovered["state"] == "done" and recovered["id"] == held["id"]
                assert handled.count(held["id"]) == 1
        finally:
            new_finish.set()
            await app.studio.close()

    asyncio.run(check())

def test_voice_routes_do_not_read_or_wait_for_image_jobs(tmp_path, monkeypatch):
    async def check():
        app = create_app(tmp_path / "profile", port=64949)
        try:
            await app.studio.voice.set(True)
            state = app.studio.voice.app.state
            image_id = state.store.create_job("generate_image", "gpu", {})["id"]

            def forbidden(*args, **kwargs):
                pytest.fail("A voice lookup waited for an image job")

            monkeypatch.setattr(state.queue, "wait_for", forbidden)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://127.0.0.1:64949",
                                         headers={"Authorization": "Bearer " + app.studio.token()}) as client:
                for prefix in ("", "/generation"):
                    for kind in ("audiobook", "dub"):
                        for suffix in ("", "/download"):
                            path = f"{prefix}/api/voice/{kind}/{image_id}{suffix}"
                            assert (await client.get(path)).status_code == 404
                    for wait in (0, 3):
                        reply = await client.get(prefix + "/api/agent/voice_job",
                                                 params={"job_id": image_id, "wait_s": wait})
                        assert reply.status_code == 404
                assert app.studio.modules["generation"].phase == "off"
                assert state.store.get_job(image_id)["state"] == "queued"
        finally:
            await app.studio.close()

    asyncio.run(check())
