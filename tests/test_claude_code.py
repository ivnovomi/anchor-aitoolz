"""Pruebas del adaptador de Claude Code y de los archivos del plugin."""

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from anchor.adapters.claude_code import ADDITIONAL_CONTEXT_LIMIT, session_start
from anchor.domain.event import EventKind
from anchor.services.records import RecordService, Session
from anchor.store.event_log import EventLog
from anchor.store.project import anchor_dir, init_project
from anchor.store.safe_yaml import load_mapping

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "anchor"
NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)


def context(output: str) -> str:
    payload = json.loads(output)
    assert payload["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    return payload["hookSpecificOutput"]["additionalContext"]


def hook_input(root: Path, **fields: object) -> str:
    return json.dumps({"session_id": "abc-123", "source": "startup", "cwd": str(root), **fields})


@pytest.fixture
def project(tmp_path: Path) -> Path:
    init_project(tmp_path)
    service = RecordService(tmp_path, Session.start("human:owner"))
    decision = service.propose(record_type="memory.decision", title="Usar uv para todo", importance=5)
    service.accept(decision.id)
    return tmp_path


def test_project_without_anchor_only_gets_an_invitation(tmp_path: Path) -> None:
    text = context(session_start(hook_input(tmp_path), {}, NOW))

    assert "/anchor:start" in text and "Do not create one" in text
    assert not anchor_dir(tmp_path).exists()


def test_briefing_with_rules_and_state(project: Path) -> None:
    text = context(session_start(hook_input(project, model="claude-opus-5-5"), {}, NOW))

    assert text.startswith("ANCHOR is active in this project.")
    assert "Never run `anchor accept`" in text
    assert "Decisions in force (1)" in text and "Usar uv para todo" in text
    assert len(text) <= ADDITIONAL_CONTEXT_LIMIT


def test_user_sees_a_one_line_notice(project: Path) -> None:
    payload = json.loads(session_start(hook_input(project), {}, NOW))

    assert payload["systemMessage"] == "⚓ ANCHOR briefing loaded · 1 decisions in force · 0 open tasks"


def test_notice_counts_decisions_no_human_accepted(project: Path) -> None:
    agent = RecordService(project, Session.start("agent:claude-code:test"))
    record = agent.propose(record_type="memory.decision", title="Me aceptó un agente")
    agent.accept(record.id)

    payload = json.loads(session_start(hook_input(project), {}, NOW))

    assert payload["systemMessage"] == (
        "⚓ ANCHOR briefing loaded · 1 decisions in force · 1 in force without a human acceptance · 0 open tasks"
    )
    text = payload["hookSpecificOutput"]["additionalContext"]
    assert "In force without a human acceptance (1)" in text and "NOT confirmed by the user" in text


def test_briefing_survives_an_event_log_that_cannot_be_written(project: Path) -> None:
    """N8: sin poder apuntar el inicio de sesión, el resumen llega entero y
    una línea dice qué pasó."""
    lock = anchor_dir(project) / "cache" / "events.lock"
    if lock.exists():
        lock.unlink()
    lock.mkdir(parents=True)

    payload = json.loads(session_start(hook_input(project), {}, NOW))

    text = payload["hookSpecificOutput"]["additionalContext"]
    assert "Decisions in force (1)" in text and "Usar uv para todo" in text
    assert "could not prepare" not in text
    assert payload["systemMessage"].startswith("⚓ ANCHOR briefing loaded · 1 decisions in force")
    assert "ANCHOR could not write its event log:" in payload["systemMessage"]


def test_no_notice_where_anchor_is_not_used(tmp_path: Path) -> None:
    assert "systemMessage" not in json.loads(session_start(hook_input(tmp_path), {}, NOW))


def test_compaction_has_its_own_header(project: Path) -> None:
    text = context(session_start(hook_input(project, source="compact"), {}, NOW))

    assert text.startswith("ANCHOR: the conversation was compacted.")


def test_heartbeat_event(project: Path) -> None:
    session_start(hook_input(project, model="claude-opus-5-5"), {}, NOW)

    events, _ = EventLog(project).read_all()
    started = [e for e in events if e.kind is EventKind.SESSION_STARTED]
    assert len(started) == 1
    assert started[0].actor == "agent:claude-code:claude-opus-5-5"
    assert started[0].data == {"adapter": "claude-code", "source": "startup", "agent_session_id": "abc-123"}


@pytest.mark.parametrize(
    ("model", "actor"),
    [("claude-opus-4-6[1m]", "agent:claude-code:claude-opus-4-6-1m"), (None, "agent:claude-code:unknown")],
)
def test_actor_from_the_reported_model(project: Path, model: str | None, actor: str) -> None:
    session_start(hook_input(project, **({"model": model} if model else {})), {}, NOW)

    events, _ = EventLog(project).read_all()
    assert [e.actor for e in events if e.kind is EventKind.SESSION_STARTED] == [actor]


def test_proposed_tasks_count_as_waiting_for_review(project: Path) -> None:
    service = RecordService(project, Session.start("human:owner"))
    service.propose(record_type="task.item", title="Escribir la guía")
    service.propose(record_type="memory.decision", title="Usar ruff")

    payload = json.loads(session_start(hook_input(project), {}, NOW))
    text = payload["hookSpecificOutput"]["additionalContext"]

    assert payload["systemMessage"].endswith("1 open tasks · 2 waiting for review")
    assert "Waiting for human review (1)" in text and "+ 1 of the tasks above (proposed, or done to confirm): 2 in all" in text


def test_new_session_offers_to_review_pending_proposals(project: Path) -> None:
    RecordService(project, Session.start("human:owner")).propose(record_type="memory.decision", title="Usar ruff")

    text = context(session_start(hook_input(project), {}, NOW))

    assert "1 items are waiting for the user's review (proposals, or tasks to confirm as done). Offer to review them, once in this session." in text
    assert "`AskUserQuestion`" in text and "`/anchor:review`" in text


@pytest.mark.parametrize("source", ["compact", "resume", "clear"])
def test_review_offer_only_when_a_session_starts(project: Path, source: str) -> None:
    RecordService(project, Session.start("human:owner")).propose(record_type="memory.decision", title="Usar ruff")

    assert "Offer to review them" not in context(session_start(hook_input(project, source=source), {}, NOW))


def test_no_review_offer_when_nothing_is_pending(project: Path) -> None:
    assert "Offer to review them" not in context(session_start(hook_input(project), {}, NOW))


def test_env_file_links_later_commands_to_the_session(project: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    env_file = tmp_path_factory.mktemp("env") / "env.sh"

    session_start(hook_input(project), {"CLAUDE_ENV_FILE": str(env_file)}, NOW)

    lines = env_file.read_text(encoding="utf-8").splitlines()
    assert re.fullmatch(r"export ANCHOR_SESSION=ses_[0-9A-Z]{26}", lines[0])
    assert lines[1] == "export ANCHOR_ACTOR=agent:claude-code:unknown"


@pytest.mark.parametrize("enabled", [True, False])
def test_plugin_launcher_goes_first_on_the_agents_path(
    project: Path, tmp_path_factory: pytest.TempPathFactory, enabled: bool
) -> None:
    # Un `anchor` instalado antes en ~/.local/bin no debe ganar al del plugin.
    env_file = tmp_path_factory.mktemp("env") / "env.sh"
    folder = project if enabled else tmp_path_factory.mktemp("plain")
    environ = {"CLAUDE_ENV_FILE": str(env_file), "ANCHOR_PLUGIN_BIN": "/c/Users/Ana María/.claude/plugins/anchor/bin"}

    session_start(hook_input(folder), environ, NOW)

    lines = env_file.read_text(encoding="utf-8").splitlines()
    assert lines[-1] == "export PATH='/c/Users/Ana María/.claude/plugins/anchor/bin':" + '"$PATH"'
    assert len(lines) == (3 if enabled else 1)  # sin ANCHOR, solo el PATH: ni sesión ni actor


@pytest.mark.parametrize("given", ["C:/Users/ivnov/plugin/bin", "C:\\Users\\ivnov\\plugin\\bin"])
def test_windows_paths_become_git_bash_paths(
    project: Path, tmp_path_factory: pytest.TempPathFactory, given: str
) -> None:
    env_file = tmp_path_factory.mktemp("env") / "env.sh"

    session_start(hook_input(project), {"CLAUDE_ENV_FILE": str(env_file), "ANCHOR_PLUGIN_BIN": given}, NOW)

    assert env_file.read_text(encoding="utf-8").splitlines()[-1] == 'export PATH=/c/Users/ivnov/plugin/bin:"$PATH"'


def test_no_path_change_outside_the_plugin(project: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    env_file = tmp_path_factory.mktemp("env") / "env.sh"

    session_start(hook_input(project), {"CLAUDE_ENV_FILE": str(env_file)}, NOW)

    assert "PATH" not in env_file.read_text(encoding="utf-8")


def test_project_dir_from_environment_wins(project: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    elsewhere = tmp_path_factory.mktemp("elsewhere")

    text = context(session_start(hook_input(elsewhere), {"CLAUDE_PROJECT_DIR": str(project)}, NOW))

    assert "Usar uv para todo" in text


@pytest.mark.parametrize("raw", ["", "no es json", "[1, 2]", '{"cwd": 42}'])
def test_garbage_input_never_breaks(raw: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)  # sin cwd en la entrada, el hook usa la carpeta actual
    context(session_start(raw, {}, NOW))  # siempre un JSON válido


def test_broken_project_reports_instead_of_failing(project: Path) -> None:
    (anchor_dir(project) / "anchor.toml").write_text("schema_version = 99\n", encoding="utf-8")

    text = context(session_start(hook_input(project), {}, NOW))

    assert text.startswith("ANCHOR could not prepare the session briefing") and "anchor doctor" in text


def test_briefing_fits_with_many_records(project: Path) -> None:
    service = RecordService(project, Session.start("human:owner"))
    for n in range(150):
        service.propose(record_type="memory.decision", title=f"Propuesta {n} " + "con un título largo " * 8)

    text = context(session_start(hook_input(project), {}, NOW))

    assert len(text) <= ADDITIONAL_CONTEXT_LIMIT
    assert "Waiting for human review (150)" in text


def test_cli_entry_point_speaks_utf8(project: Path) -> None:
    code = "from anchor.interfaces.cli import main; raise SystemExit(main(['hook', 'claude-code', 'session-start']))"
    result = subprocess.run(
        [sys.executable, "-c", code],
        input=hook_input(project, model="modelo-ñ").encode("utf-8"),
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert "Usar uv para todo" in context(result.stdout.decode("utf-8"))


# --- archivos del plugin -----------------------------------------------------


def test_plugin_manifest_and_marketplace() -> None:
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    marketplace = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))

    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", manifest["name"])
    [entry] = marketplace["plugins"]
    assert entry["name"] == manifest["name"]
    assert (REPO / entry["source"]).resolve() == PLUGIN


def test_hook_runs_the_plugin_launcher() -> None:
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    [group] = hooks["SessionStart"]
    [hook] = group["hooks"]

    assert "matcher" not in group  # todas las fuentes: startup, resume, clear, compact
    assert hook["command"] == '"${CLAUDE_PLUGIN_ROOT}/bin/anchor" hook claude-code session-start'
    assert hook["shell"] == "bash"


def test_cli_version_is_a_full_commit_sha() -> None:
    assert re.fullmatch(r"[0-9a-f]{40}", (PLUGIN / "cli-version").read_text(encoding="utf-8").strip())


SH = shutil.which("sh")


def run_launcher(tmp_path: Path, path_dirs: list[Path], *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PATH": os.pathsep.join(str(d) for d in path_dirs), "CLAUDE_PLUGIN_DATA": str(tmp_path / "data")}
    return subprocess.run([SH, str(PLUGIN / "bin" / "anchor"), *args], env=env, capture_output=True, text=True, check=False)


def fake_program(folder: Path, name: str) -> None:
    folder.mkdir(exist_ok=True)
    program = folder / name
    program.write_text(f"#!/bin/sh\necho {name} \"$@\"\n", encoding="utf-8")
    program.chmod(0o755)


@pytest.mark.skipif(SH is None or os.name == "nt", reason="needs a POSIX sh with a POSIX PATH")
def test_launcher_runs_the_pinned_version_even_with_anchor_installed(tmp_path: Path) -> None:
    # Una copia instalada con `uv tool install` no se actualiza sola: si
    # ganara, el plugin quedaría con un CLI viejo que no lee registros nuevos.
    fake_program(tmp_path / "installed", "anchor")
    fake_program(tmp_path / "uv", "uvx")
    ref = (PLUGIN / "cli-version").read_text(encoding="utf-8").strip()

    result = run_launcher(tmp_path, [PLUGIN / "bin", tmp_path / "installed", tmp_path / "uv", Path("/usr/bin"), Path("/bin")],
                          "--version")

    source = f"git+https://github.com/ivnovomi/anchor-aitoolz@{ref}"
    assert result.stdout.strip() == f"uvx --offline --from {source} anchor --version"
    assert (tmp_path / "data" / f"cli-ready-{ref}").exists()


@pytest.mark.skipif(SH is None or os.name == "nt", reason="needs a POSIX sh with a POSIX PATH")
def test_launcher_uses_an_installed_anchor_only_without_uv(tmp_path: Path) -> None:
    if shutil.which("uvx", path="/usr/bin:/bin"):
        pytest.skip("uvx is installed system-wide here")
    fake_program(tmp_path / "installed", "anchor")

    result = run_launcher(tmp_path, [PLUGIN / "bin", tmp_path / "installed", Path("/usr/bin"), Path("/bin")], "--version")

    assert result.stdout.strip() == "anchor --version"


@pytest.mark.skipif(SH is None or os.name == "nt", reason="needs a POSIX sh with a POSIX PATH")
def test_launcher_without_uv_tells_the_agent_instead_of_failing(tmp_path: Path) -> None:
    result = run_launcher(tmp_path, [PLUGIN / "bin", Path("/usr/bin"), Path("/bin")], "hook", "claude-code", "session-start")

    if shutil.which("uvx", path="/usr/bin:/bin"):
        pytest.skip("uvx is installed system-wide here")
    assert result.returncode == 0 and "needs uv" in result.stdout


# --- el lanzador recuerda el entorno de uvx ----------------------------------
# Estas pruebas también corren en Windows con Git Bash: el PATH solo tiene el
# uvx falso y la carpeta de las utilidades de `sh` (tr, mkdir, mv...).

REF = (PLUGIN / "cli-version").read_text(encoding="utf-8").strip()
SOURCE = f"git+https://github.com/ivnovomi/anchor-aitoolz@{REF}"
FAKE_UVX = """\
#!/bin/sh
# uvx falso: apunta cada llamada; con `python -I -c` imprime la carpeta del
# entorno ($FAKE_ENV) o falla si no hay; si no, repite sus argumentos.
echo "UV_COMPILE_BYTECODE=${UV_COMPILE_BYTECODE:-} $1 $2 $3 $4 $5" >> "$FAKE_LOG"
case "$*" in
  *" python -I -c "*) [ -n "${FAKE_ENV:-}" ] || exit 1; printf '%s' "$FAKE_ENV" ;;
  *) [ -z "${FAKE_FAIL:-}" ] || exit 1; echo uvx "$@" ;;
esac
"""


def write_program(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    path.chmod(0o755)


@pytest.fixture
def uv_world(tmp_path: Path):  # type: ignore[no-untyped-def]
    """Un uvx falso y un entorno falso con su `anchor`; devuelve cómo lanzar."""
    if SH is None:
        pytest.skip("needs sh")
    write_program(tmp_path / "uv" / "uvx", FAKE_UVX)
    # El entorno tiene que estar dentro de la caché de uv: si no, el lanzador
    # no se fía de la marca que lo apunta.
    env_bin = tmp_path / "uvcache" / "archive-v0" / "abc" / "bin"
    write_program(env_bin / "anchor", '#!/bin/sh\necho env-anchor "$@"\n')
    tools = Path(SH).parent if os.name == "nt" else None  # Git Bash: tr, mkdir, mv...
    path = [tmp_path / "uv", *([tools] if tools else [Path("/usr/bin"), Path("/bin")])]
    if shutil.which("uvx", path=os.pathsep.join(str(p) for p in path[1:])):
        pytest.skip("uvx is installed system-wide here")
    marker = tmp_path / "data" / f"cli-ready-{REF}"
    log = tmp_path / "uvx.log"

    def launch(*args: str, fake_env: Path | None = env_bin, fail: bool = False) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "PATH": os.pathsep.join(str(p) for p in path),
               "CLAUDE_PLUGIN_DATA": (tmp_path / "data").as_posix(), "FAKE_LOG": log.as_posix(),
               "UV_CACHE_DIR": (tmp_path / "uvcache").as_posix(),
               "FAKE_ENV": fake_env.as_posix() if fake_env else "", "FAKE_FAIL": "1" if fail else ""}
        return subprocess.run([SH, str(PLUGIN / "bin" / "anchor"), *args], env=env, capture_output=True,
                              text=True, check=False)

    def calls() -> list[str]:
        return [" ".join(line.split()) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []

    return launch, marker, env_bin, calls


def test_launcher_first_run_downloads_compiles_and_remembers(uv_world) -> None:  # type: ignore[no-untyped-def]
    launch, marker, env_bin, calls = uv_world

    result = launch("--version")

    assert result.stdout.strip() == "env-anchor --version"
    assert marker.read_text(encoding="utf-8") == env_bin.as_posix() + "\n"
    assert calls() == [
        f"UV_COMPILE_BYTECODE=1 --from {SOURCE} anchor --version",  # la descarga, ya compilada
        f"UV_COMPILE_BYTECODE= --offline --from {SOURCE} python -I",  # dónde quedó (y compilarla)
    ]


def test_launcher_later_runs_skip_uvx(uv_world) -> None:  # type: ignore[no-untyped-def]
    launch, marker, env_bin, calls = uv_world
    marker.parent.mkdir()
    marker.write_text(env_bin.as_posix() + "\n", encoding="utf-8", newline="\n")

    result = launch("hook", "claude-code", "session-start")

    assert result.stdout.strip() == "env-anchor hook claude-code session-start"
    assert calls() == []


@pytest.mark.parametrize("content", ["", "/no/such/env/bin\n"], ids=["old-empty-marker", "env-gone"])
def test_launcher_asks_uvx_again_offline(uv_world, content: str) -> None:  # type: ignore[no-untyped-def]
    launch, marker, env_bin, calls = uv_world
    marker.parent.mkdir()
    marker.write_text(content, encoding="utf-8", newline="\n")

    result = launch("--version")

    assert result.stdout.strip() == "env-anchor --version"
    assert marker.read_text(encoding="utf-8") == env_bin.as_posix() + "\n"
    assert calls() == [f"UV_COMPILE_BYTECODE= --offline --from {SOURCE} python -I"]


def test_launcher_downloads_again_when_the_cache_lost_it(uv_world) -> None:  # type: ignore[no-untyped-def]
    launch, marker, _, calls = uv_world
    marker.parent.mkdir()
    marker.write_text("/no/such/env/bin\n", encoding="utf-8", newline="\n")

    result = launch("--version", fake_env=None)  # uvx no da la carpeta: queda uvx como antes

    assert result.stdout.strip() == f"uvx --offline --from {SOURCE} anchor --version"
    assert marker.read_text(encoding="utf-8") == "uvx\n"
    assert calls()[1] == f"UV_COMPILE_BYTECODE=1 --from {SOURCE} anchor --version"
    # Con la marca "uvx" no se lanza uvx a ciegas: se le pregunta antes, sin
    # red, si aún tiene el entorno. Aquí nunca lo tiene, así que vuelve a
    # descargarlo en vez de acabar en un uvx sin red que falla (QA-B C5).
    before = len(calls())
    assert launch("--version", fake_env=None).stdout.strip() == f"uvx --offline --from {SOURCE} anchor --version"
    assert calls()[before:] == [
        f"UV_COMPILE_BYTECODE= --offline --from {SOURCE} python -I",
        f"UV_COMPILE_BYTECODE=1 --from {SOURCE} anchor --version",
        f"UV_COMPILE_BYTECODE= --offline --from {SOURCE} python -I",
        f"UV_COMPILE_BYTECODE= --offline --from {SOURCE} anchor --version",
    ]


def test_launcher_hook_never_fails_when_the_download_fails(uv_world) -> None:  # type: ignore[no-untyped-def]
    launch, marker, _, _ = uv_world

    result = launch("hook", "claude-code", "session-start", fake_env=None, fail=True)

    assert result.returncode == 0
    assert "could not be downloaded" in result.stdout
    assert not marker.exists()


@pytest.mark.parametrize("skill", sorted(p.name for p in (PLUGIN / "skills").iterdir()))
def test_skills_follow_the_agent_skills_spec(skill: str) -> None:
    text = (PLUGIN / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    frontmatter = load_mapping(text.split("---\n")[1])

    assert frontmatter["name"] == skill
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", skill) and len(skill) <= 64
    assert 1 <= len(str(frontmatter["description"])) <= 1024
    assert len(text.splitlines()) < 500
