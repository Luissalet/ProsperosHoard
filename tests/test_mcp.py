"""The proof the plugin works: spawns the real app in a background thread
and drives `mcp_server.py` **through the actual MCP protocol** (stdio
subprocess + `mcp.client.stdio`), not by importing its functions directly.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from prosperos_hoard.api import create_app
from prosperos_hoard.devtools.fake_comfy import FakeComfyServer

REPO_ROOT = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture
def running_app(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    fake = FakeComfyServer(data_dir / "fake_comfy")
    comfy_port = fake.run_in_thread()
    (data_dir / "backend.json").write_text('{"comfy": {"url": "http://127.0.0.1:%d"}}' % comfy_port, encoding="utf-8")

    port = _free_port()
    app = create_app(data_dir, static_dir=None, port=port)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not getattr(server, "started", False) and time.monotonic() < deadline:
        time.sleep(0.05)

    url = f"http://127.0.0.1:{port}"
    yield url, app

    server.should_exit = True
    thread.join(timeout=5)
    app.state.shutdown()  # idempotent: the server's own lifespan already ran it
    fake.stop()


@pytest.mark.asyncio
async def test_mcp_protocol_end_to_end(running_app):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    url, app = running_app

    params = StdioServerParameters(
        command=sys.executable,
        args=[str(REPO_ROOT / "prosperos_hoard" / "mcp_server.py")],
        env={**os.environ, "PROSPERO_URL": url},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            by_name = {t.name: t for t in tools.tools}
            expected = {"studio_status", "studio_projects", "studio_create_project", "studio_cast", "studio_generate_image",
                        "studio_edit_image", "studio_animate", "studio_voice", "studio_compose", "studio_import",
                        "studio_analyze_audio", "studio_time_lyrics", "studio_design", "studio_photocard_set", "studio_timeline", "studio_render",
                        "studio_jobs", "studio_job", "studio_cancel_job", "studio_assets", "studio_show", "studio_lineage",
                        "voice_engines", "voice_create", "voice_list", "voice_speak", "voice_transcribe",
                        "voice_audiobook", "voice_dub", "voice_resynthesize_segment", "voice_job",
                        "studio_productions", "studio_production", "studio_production_create", "studio_production_continue",
                        "studio_production_shots", "studio_graphic_shot", "studio_graphic_render", "studio_style_cards", "studio_recipe_export", "studio_recipes_list", "studio_recipe_get",
                        "studio_recipe_run", "studio_qa_run", "studio_qa_report", "studio_animatic",
                        "studio_short_create", "studio_production_script", "studio_stock_search",
                        "studio_services", "studio_service_start", "studio_service_stop", "studio_gpu_memory",
                        "studio_delete_assets", "studio_trash", "studio_delete_project", "studio_video_plan", "studio_video_from_plan",
                        "studio_production_lyrics", "studio_production_cast", "studio_production_song", "studio_production_timing", "studio_production_settings", "studio_production_finishing", "studio_canvas", "studio_spaces", "studio_prompt_enhance", "studio_cinema", "studio_export_timeline", "studio_video_frames", "studio_download_media",
                         "production_export_lumiere", "cast_import_character", "production_from_storyboard", "voice_tts",
                        "manim_render", "manim_check", "manim_examples", "manim_engine",
                        "brand_scan", "promo_from_url", "contact_sheet"}
            assert expected <= set(by_name)
            native_contracts = json.loads((REPO_ROOT / 'prosperos_hoard' / 'studio_mcp_catalog.json').read_text(encoding='utf-8'))
            generation_names = {t['name'] for t in native_contracts['generation']}
            for t in tools.tools:
                assert "Keywords:" in (t.description or ""), t.name
                assert t.annotations is not None
                if t.name in generation_names:
                    assert t.annotations.destructiveHint is False or t.name in {"studio_trash", "studio_style_profile_delete",
                                                                                "edit_plan_delete"}
            assert by_name["studio_style_profile_delete"].annotations.destructiveHint is True
            assert by_name["edit_plan_delete"].annotations.destructiveHint is True
            assert by_name["html_motion_delete"].annotations.destructiveHint is True
            assert by_name["studio_style_profile_delete"].annotations.readOnlyHint is False
            for contract in native_contracts['editing']:
                assert by_name[contract['name']].annotations.destructiveHint == contract['annotations']['destructiveHint']
            assert by_name["studio_show"].annotations.readOnlyHint is True
            smooth = by_name["studio_interpolate"]
            assert smooth.annotations.readOnlyHint is False
            assert smooth.annotations.idempotentHint is False
            assert {"asset_id", "fps", "wait_s"} <= set(smooth.inputSchema["properties"])
            for name in ("studio_productions", "studio_production", "studio_recipes_list", "studio_recipe_get", "studio_qa_report"):
                assert by_name[name].annotations.readOnlyHint is True, name
            for t in tools.tools:
                if t.name.startswith(("studio_production", "studio_recipe", "studio_qa", "studio_animatic", "studio_service", "studio_graphic", "studio_style")):
                    assert len((t.description or "").splitlines()[0]) <= 110, t.name
            assert by_name["studio_generate_image"].annotations.readOnlyHint is False
            assert by_name["studio_voice"].annotations.openWorldHint is True  # first use downloads a voice

            result = await session.call_tool("studio_status", {})
            status = json.loads(result.content[0].text)
            assert status["comfyui"]["reachable"] is True
            # the fake backend now serves a real ComfyUI /object_info (patched with the
            # models the production example uses), so ComfyMusic (ACE-Step) resolves.
            assert status["music_generation"][0]["name"] == "comfy_music"
            assert status["music_generation"][0]["available"] is True

            result = await session.call_tool("studio_recipes_list", {})
            assert json.loads(result.content[0].text) == {"items": []}
            # Manim scenes: the tools reach their routes (the engine itself is not installed here)
            assert by_name["manim_examples"].annotations.readOnlyHint is True
            result = await session.call_tool("manim_examples", {})
            shown = json.loads(result.content[0].text)
            assert {"formula_euler", "cubo_3d"} <= {e["id"] for e in shown["examples"]} and shown["notes"]
            result = await session.call_tool("manim_engine", {"action": "status"})
            assert json.loads(result.content[0].text)["installed"] is False
            result = await session.call_tool("manim_check", {"code": "import manimgx as m\nx = ("})
            assert result.isError and "syntax_error" in result.content[0].text
            result = await session.call_tool("studio_production", {"production": "nope"})
            assert result.isError and "not_found" in result.content[0].text
            # graphic shots and style cards: the tools reach their routes
            result = await session.call_tool("studio_style_cards", {})
            cards = json.loads(result.content[0].text)["items"]
            assert {"Neón nocturno", "Papel recortado", "VHS terror", "Tipografía suiza"} <= {c["name"] for c in cards}
            result = await session.call_tool("studio_graphic_shot", {"production": "nope", "grammar": "title_card", "start_s": 0, "end_s": 2})
            assert result.isError and "not_found" in result.content[0].text
            result = await session.call_tool("studio_graphic_render", {})
            assert result.isError and "bad_render" in result.content[0].text

            result = await session.call_tool("studio_create_project", {"name": "MCP Test"})
            project_id = json.loads(result.content[0].text)["id"]
            await session.call_tool("studio_cast", {"project": project_id, "action": "create", "kind": "character",
                                                    "name": "Iris Volt", "fields": {"prompt": "platinum hair idol"}})

            result = await session.call_tool(
                "studio_generate_image",
                {"project": project_id, "prompt": "@Iris Volt on a rooftop", "count": 1, "wait_s": 20, "seed": 11},
            )
            gen = json.loads(result.content[0].text)
            assert gen["job"]["state"] == "done"
            assert "platinum hair idol" in gen["final_prompt"]
            # include_image defaults to false: a text-only model must not get an ImageContent block
            assert not any(type(c).__name__ == "ImageContent" for c in result.content)
            asset_id = gen["job"]["asset_ids"][0]
            assert len(result.content[0].text) < 4000  # compact

            result = await session.call_tool(
                "studio_generate_image",
                {"project": project_id, "prompt": "@Iris Volt on a rooftop", "count": 1, "wait_s": 20,
                 "seed": 11, "include_image": True},
            )
            assert any(type(c).__name__ == "ImageContent" for c in result.content)  # asked for explicitly

            result = await session.call_tool("studio_show", {"asset_ids": [asset_id]})
            images = [c for c in result.content if type(c).__name__ == "ImageContent"]
            assert images and len(images[0].data) * 3 / 4 < 210_000

            # the model-based edits: documented on the tool, and they run end to end
            edit_tool = by_name["studio_edit_image"]
            assert {"scale", "model"} <= set(edit_tool.inputSchema["properties"])
            for word in ("upscale", "remove_background", "8192", "model_missing"):
                assert word in edit_tool.description
            result = await session.call_tool("studio_edit_image", {"asset_id": asset_id, "operation": "upscale",
                                                                   "scale": 2, "wait_s": 30})
            up = json.loads(result.content[0].text)
            assert up["job"]["state"] == "done", up
            result = await session.call_tool("studio_edit_image", {"asset_id": asset_id, "operation": "upscale", "scale": 3})
            assert result.isError and "bad_parameter" in result.content[0].text
            result = await session.call_tool("studio_edit_image", {"asset_id": asset_id, "operation": "remove_background",
                                                                   "wait_s": 30})
            cut = json.loads(result.content[0].text)
            assert cut["job"]["state"] == "done", cut

            result = await session.call_tool("studio_lineage", {"asset_id": asset_id})
            lineage = json.loads(result.content[0].text)
            assert lineage["recipe"]["operation"] == "generate_image"
            assert lineage["recipe"]["params"]["seed"] == 11

            result = await session.call_tool("studio_design", {"project": project_id, "template": "thumbnail",
                                                               "fields": {"title": "Afterglow"}, "image_asset_id": asset_id})
            assert json.loads(result.content[0].text)["kind"] == "image"
            assert not any(type(c).__name__ == "ImageContent" for c in result.content)  # include_image default false

            result = await session.call_tool("studio_design", {"project": project_id, "template": "thumbnail",
                                                               "fields": {"title": "Afterglow"}, "image_asset_id": asset_id,
                                                               "include_image": True})
            assert any(type(c).__name__ == "ImageContent" for c in result.content)

            result = await session.call_tool("studio_compose", {
                "project": project_id, "tags": "dark trap, horror rap, heavy 808, half-time 140 bpm",
                "lyrics": "[Verse]\nCuenta las farolas, una, dos.\n", "bpm": 140, "duration": 5,
                "key": "F# minor", "language": "es", "seed": 31, "wait_s": 20,
            })
            song = json.loads(result.content[0].text)
            assert song["job"]["state"] == "done"
            song_asset_id = song["job"]["asset_ids"][0]
            result = await session.call_tool("studio_lineage", {"asset_id": song_asset_id})
            assert json.loads(result.content[0].text)["recipe"]["template"] == "ace15_song"

            result = await session.call_tool("studio_time_lyrics", {
                "project": project_id, "song_asset_id": song_asset_id,
                "lyrics": "[Verse]\nCuenta las farolas, una, dos.\n[Chorus]\nNo mires atras.\n",
            })
            timed = json.loads(result.content[0].text)
            assert timed["lines"] == 2 and [s["label"] for s in timed["sections"]] == ["Verse", "Chorus"]
            assert timed["sections"][1]["energy"] == "high" and "by ear" in timed["note"]

            result = await session.call_tool("studio_job", {"job_id": "job_does_not_exist"})
            assert result.isError is True
            assert "not_found" in result.content[0].text

            result = await session.call_tool("studio_design", {"project": project_id, "template": "thumbnail", "fields": {"titel": "x"}})
            assert result.isError is True and "unknown_field" in result.content[0].text and "title" in result.content[0].text

    calls = app.state.store.list_agent_calls(50)
    assert {c["tool"] for c in calls} >= {"studio_status", "studio_generate_image", "studio_show", "studio_design"}


@pytest.mark.asyncio
async def test_mcp_voice_tools_end_to_end(running_app, monkeypatch):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from prosperos_hoard import voice_engines as ve

    class FakeTTS(ve.TTSEngine):
        id = "fake-tts"
        capabilities = ve.EngineCapabilities(languages=["en"], cloning=False)

        def is_installed(self):
            return True

        def synthesize(self, text, voice_ref=None, speed=None, pitch=None, style=None, sample_path=None, language=None):
            import numpy as np

            n = max(1, len(text)) * 100
            return ve.wav_bytes_mono16((np.sin(np.linspace(0, 10, n)) * 0.2).astype("float32"), 16000)

    class FakeSTT(ve.STTEngine):
        id = "fake-stt"
        capabilities = ve.EngineCapabilities()

        def is_installed(self):
            return True

        def transcribe(self, path, language=None, word_timestamps=True):
            return {"language": "en", "text": "hello there",
                    "segments": [{"start_s": 0.0, "end_s": 1.0, "text": "hello there", "words": []}]}

    monkeypatch.setattr("prosperos_hoard.api.ve.default_tts_engines", lambda **kw: [FakeTTS()])
    monkeypatch.setattr("prosperos_hoard.api.ve.default_stt_engines", lambda: [FakeSTT()])

    url, app = running_app
    params = StdioServerParameters(
        command=sys.executable, args=[str(REPO_ROOT / "prosperos_hoard" / "mcp_server.py")],
        env={**os.environ, "PROSPERO_URL": url},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            result = await session.call_tool("voice_engines", {})
            data = json.loads(result.content[0].text)
            assert any(e["id"] == "fake-tts" for e in data["tts"])
            assert any(e["id"] == "fake-stt" for e in data["stt"])

            result = await session.call_tool("studio_create_project", {"name": "Voice MCP Test"})
            project_id = json.loads(result.content[0].text)["id"]

            result = await session.call_tool("voice_speak", {"text": "hello there", "engine_id": "fake-tts",
                                                              "project": project_id})
            spoken = json.loads(result.content[0].text)
            assert spoken["engine_id"] == "fake-tts"
            assert spoken["kind"] == "audio"
            asset_id = spoken["id"]

            result = await session.call_tool("voice_transcribe", {"asset_id": asset_id})
            transcript = json.loads(result.content[0].text)
            assert transcript["text"] == "hello there"

            result = await session.call_tool("voice_audiobook", {
                "text": "Hello world. This is a narrated test.", "engine_id": "fake-tts", "wait_s": 30,
            })
            book = json.loads(result.content[0].text)
            assert book["job"]["state"] == "done"

            result = await session.call_tool("voice_job", {"job_id": book["job"]["id"]})
            assert json.loads(result.content[0].text)["state"] == "done"

            result = await session.call_tool("voice_create", {"name": "should fail", "engine_id": "fake-tts",
                                                               "source_path": "/no/such/file.wav"})
            assert result.isError is True


@pytest.mark.asyncio
async def test_mcp_reports_app_not_running(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable, args=[str(REPO_ROOT / "prosperos_hoard" / "mcp_server.py")],
        env={**os.environ, "PROSPERO_URL": f"http://127.0.0.1:{_free_port()}"},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("studio_projects", {})
            assert result.isError is True
            assert "prosperos-hoard_unavailable: Prospero's Hoard is not running" in result.content[0].text
            assert "Iniciar Prospero's Hoard.cmd" in result.content[0].text


def test_mcp_server_refuses_non_loopback_url(monkeypatch):
    import importlib

    sys.modules.pop("prosperos_hoard.mcp_server", None)
    monkeypatch.setenv("PROSPERO_URL", "http://example.com:8815")
    # the adapter still starts (a crash at import is only a failed handshake
    # for the MCP host) but never sends a request there: every tool says why
    mod = importlib.import_module("prosperos_hoard.mcp_server")
    assert mod.APP_URL == mod.DEFAULT_URL
    from mcp.server.fastmcp.exceptions import ToolError
    with pytest.raises(ToolError, match="bad_url"):
        mod._call("GET", "/api/agent/studio_status")

    sys.modules.pop("prosperos_hoard.mcp_server", None)
    monkeypatch.setenv("PROSPERO_URL", "http://127.0.0.1:8815")
    importlib.import_module("prosperos_hoard.mcp_server")


def test_mcp_bridge_ignores_proxy_variables_and_waits_no_longer_than_the_family_rule(monkeypatch):
    import importlib

    monkeypatch.setenv("PROSPERO_URL", "http://127.0.0.1:8815")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example:3128")
    sys.modules.pop("prosperos_hoard.mcp_server", None)
    try:
        mod = importlib.import_module("prosperos_hoard.mcp_server")
        assert mod._client.trust_env is False
    finally:
        sys.modules.pop("prosperos_hoard.mcp_server", None)
    from prosperos_hoard import api
    from prosperos_hoard.hoard_link import waiting

    assert api.MAX_WAIT_S == waiting.MAX_WAIT_S == 150.0


# ------------------------------------------------------------ accountable agents through the adapter

def _journal(url, token):
    import httpx
    return httpx.get(f"{url}/api/agent/journal", headers={"Authorization": f"Bearer {token}"}, trust_env=False).json()["entries"]


@pytest.mark.asyncio
async def test_the_adapter_sends_writes_with_a_reason_when_it_has_the_apps_token(running_app):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    url, app = running_app
    token_file = app.state.store.data_dir / "mcp-token"
    token = token_file.read_text(encoding="utf-8").strip()
    params = StdioServerParameters(
        command=sys.executable, args=[str(REPO_ROOT / "prosperos_hoard" / "mcp_server.py")],
        env={**os.environ, "PROSPERO_URL": url, "PROSPERO_TOKEN_FILE": str(token_file),
             "HOARD_AGENT_ID": "codex-test", "HOARD_AGENT_SESSION": "run-1"},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = {t.name: t for t in (await session.list_tools()).tools}
            assert "reason" in tools["studio_create_project"].inputSchema["properties"]      # a write takes a reason
            assert "reason" not in tools["studio_projects"].inputSchema["properties"]        # a read does not
            assert "reason" in tools["studio_cast"].inputSchema["properties"]

            refused = await session.call_tool("studio_create_project", {"name": "No reason"})
            assert refused.isError and "reason_required" in refused.content[0].text
            made = await session.call_tool("studio_create_project", {"name": "Accountable", "reason": "The person asked for a project"})
            assert not made.isError and json.loads(made.content[0].text)["name"] == "Accountable"
            listed = await session.call_tool("studio_projects", {})
            assert not listed.isError and json.loads(listed.content[0].text)["items"][0]["name"] == "Accountable"
            failed = await session.call_tool("studio_cast", {"project": "ghost", "action": "create", "name": "Nobody",
                                                             "reason": "Try a cast member in a missing project"})
            assert failed.isError and "not_found" in failed.content[0].text

    entries = _journal(url, token)
    mine = [e for e in entries if e["tool"] == "studio_create_project"]
    assert len(mine) == 1 and mine[0]["agent"] == "codex-test" and mine[0]["session"] == "run-1"
    assert mine[0]["reason"] == "The person asked for a project" and mine[0]["undoable"] is True
    assert [e["ok"] for e in entries if e["tool"] == "studio_cast"] == [False]


@pytest.mark.asyncio
async def test_the_adapter_without_a_matching_token_keeps_using_the_per_tool_routes(running_app, tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    url, app = running_app
    other = tmp_path / "another-install"
    other.mkdir()
    (other / "mcp-token").write_text("t" * 40, encoding="utf-8")               # another install's token, found in the default folder
    params = StdioServerParameters(
        command=sys.executable, args=[str(REPO_ROOT / "prosperos_hoard" / "mcp_server.py")],
        env={**os.environ, "PROSPERO_URL": url, "PROSPERO_DATA_DIR": str(other)},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            made = await session.call_tool("studio_create_project", {"name": "Legacy path"})
            assert not made.isError and json.loads(made.content[0].text)["name"] == "Legacy path"
            again = await session.call_tool("studio_create_project", {"name": "Legacy path two"})
            assert not again.isError
    token = (app.state.store.data_dir / "mcp-token").read_text(encoding="utf-8").strip()
    assert _journal(url, token) == []                                          # nothing reached the agent journal


def test_every_agent_route_has_an_mcp_tool_and_back(tmp_path, monkeypatch):
    """/api/agent/<tool> and the MCP tool share a name, and every tool's
    docstring carries a Keywords: line."""
    import importlib

    from prosperos_hoard.api import create_app

    app = create_app(tmp_path / "data", start_workers=False)
    routes = {r.path.rsplit("/", 1)[1] for r in app.routes
              if getattr(r, "path", "").startswith("/api/agent/") and "{" not in r.path}
    monkeypatch.setenv("PROSPERO_URL", "http://127.0.0.1:8815")
    sys.modules.pop("prosperos_hoard.mcp_server", None)
    mod = importlib.import_module("prosperos_hoard.mcp_server")
    tools = {t.name: t for t in mod.mcp._tool_manager.list_tools()}
    assert {"studio_asset_update", "studio_board", "studio_project_update", "studio_retry_job"} <= set(tools)
    # the family's generic agent routes (tool catalogue, call, journal, undo, token use) are not MCP tools
    generic = {"call", "journal", "tools", "undo", "tokens", "changes", "plan", "apply"}
    assert routes - generic == set(tools), ((routes - generic) ^ set(tools))
    for name, t in tools.items():
        assert "Keywords:" in (t.description or ""), name
