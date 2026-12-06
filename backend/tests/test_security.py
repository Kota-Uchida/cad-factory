"""Guardrails for agent-written code and the local-only API (SECURITY.md)."""

import asyncio

import pytest

from app.cad.runner import build_part
from app.config import get_settings
from app.local_only import LocalOnlyMiddleware, is_local

from .conftest import add_part

OK_SOLID = "    return {'solid': Pos(0, 0, 200) * Box(5, 5, 5)}\n"
HEAD = "from build123d import Box, Pos\nimport os, socket, subprocess\n\ndef build(spec):\n"


def _build(workspace, tmp_path, body: str):
    add_part(workspace, "probe", HEAD + body + OK_SOLID)
    return build_part(workspace, "probe", tmp_path / "build", timeout_s=60)


def test_secrets_do_not_reach_part_scripts(workspace, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-should-not-leak")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")
    b = _build(workspace, tmp_path, "    leaked = [k for k in os.environ if 'KEY' in k or 'TOKEN' in k]\n"
                                    "    assert not leaked, leaked\n")
    assert b.ok, b.error


@pytest.mark.parametrize(("body", "what"), [
    ("    socket.create_connection(('127.0.0.1', 9), timeout=1)\n", "network access"),
    ("    subprocess.run(['true'])\n", "starting other programs"),
    ("    os.system('true')\n", "starting other programs"),
])
def test_network_and_programs_are_blocked(workspace, tmp_path, body, what):
    b = _build(workspace, tmp_path, body)
    assert not b.ok
    assert "SandboxViolation" in b.error["message"] and what in b.error["message"]


def test_writes_outside_the_build_output_are_blocked(workspace, tmp_path):
    target = workspace / "escaped.txt"
    b = _build(workspace, tmp_path, f"    open({str(target)!r}, 'w').write('x')\n")
    assert not b.ok and "may only write their build output" in b.error["message"]
    assert not target.exists()
    b = _build(workspace, tmp_path, f"    os.remove({str(workspace / 'assembly.py')!r})\n")
    assert not b.ok and (workspace / "assembly.py").exists()


def test_temp_files_and_reading_are_allowed(workspace, tmp_path):
    b = _build(workspace, tmp_path, "    import tempfile\n"
                                    "    with tempfile.TemporaryFile('w+') as f: f.write('ok')\n"
                                    "    open('spec/project.md').read()\n")
    assert b.ok, b.error


def test_memory_limit(workspace, tmp_path, monkeypatch):
    monkeypatch.setenv("CADFACTORY_BUILD_MEMORY_MB", "1500")
    get_settings.cache_clear()
    try:
        b = _build(workspace, tmp_path, "    blob = bytearray(3 * 1024 ** 3)\n")
    finally:
        monkeypatch.delenv("CADFACTORY_BUILD_MEMORY_MB")
        get_settings.cache_clear()
    assert not b.ok and "MemoryError" in b.error["message"]


@pytest.mark.parametrize(("host", "local"), [
    ("127.0.0.1", True), ("::1", True), ("127.0.1.1", True), ("testclient", True),
    ("192.168.1.20", False), ("10.0.0.5", False), (None, False)])
def test_is_local(host, local):
    assert is_local(host) is local


def _call(mw, scope_type, host):
    sent = []

    async def app(scope, receive, send):
        sent.append({"type": "app-called"})

    async def receive():
        return {"type": "http.request"}

    async def send(msg):
        sent.append(msg)

    m = LocalOnlyMiddleware(app, allow_remote=mw)
    scope = {"type": scope_type, "client": (host, 5000), "path": "/", "headers": [],
             "method": "GET", "query_string": b""}
    asyncio.run(m(scope, receive, send))
    return sent


def test_remote_clients_are_refused_unless_allowed():
    http = _call(False, "http", "192.168.1.20")
    assert http[0]["type"] == "http.response.start" and http[0]["status"] == 403
    ws = _call(False, "websocket", "192.168.1.20")
    assert ws == [{"type": "websocket.close", "code": 1008}]
    assert _call(False, "http", "127.0.0.1") == [{"type": "app-called"}]
    assert _call(True, "http", "192.168.1.20") == [{"type": "app-called"}]
