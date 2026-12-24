"""Endurecimiento del plugin: lanzador, filtro previo a editar y adaptador.

- El lanzador (`bin/anchor`) nunca se fía de una marca que no sea del
  usuario o que apunte fuera de la caché de uv (QA-B C1), y una marca "uvx"
  sin entorno no acaba en un uvx sin red que falla (QA-B C5).
- El filtro (`bin/anchor-pre-edit`) da la misma clave a todas las formas de
  escribir una ruta y claves distintas a archivos distintos (QA D3), sin
  ruido en stderr y sin carpetas temporales compartidas.
- El hook previo a editar no pierde la pausa por un actor mal escrito ni
  por un fallo al apuntar la entrega, y `src/../.anchor/` no se cuela (D7).
- El archivo de entorno de la sesión no crece en cada compactación (C8).
- `recover` no vuelve a leer un registro cuyo hash ya conoce.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from anchor.adapters import claude_code
from anchor.adapters.claude_code import pre_tool_use, session_start
from anchor.domain.event import EventKind
from anchor.recovery.external import external_changes
from anchor.services.records import RecordService, Session
from anchor.store.event_log import EventLog, content_hash
from anchor.store.project import init_project
from anchor.store.record_store import RecordStore

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "anchor"
REF = (PLUGIN / "cli-version").read_text(encoding="utf-8").strip()
SOURCE = f"git+https://github.com/ivnovomi/anchor-aitoolz@{REF}"
NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
SH = shutil.which("sh")
BASH = shutil.which("bash")
POSIX = os.name != "nt"

needs_sh = pytest.mark.skipif(SH is None, reason="needs sh")
needs_bash = pytest.mark.skipif(BASH is None, reason="needs bash")
posix_only = pytest.mark.skipif(not POSIX, reason="owner and mode bits are POSIX")


def write_program(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    path.chmod(0o755)


# --- el lanzador ---------------------------------------------------------------

FAKE_UVX = """\
#!/bin/sh
echo "$*" >> "$FAKE_LOG"
case "$*" in
  *" python -I -c "*) [ -n "${FAKE_ENV:-}" ] || exit 1; printf '%s' "$FAKE_ENV" ;;
  *) [ -z "${FAKE_FAIL:-}" ] || exit 1; echo uvx "$@" ;;
esac
"""


@dataclass
class World:
    tmp: Path
    env_bin: Path  # el entorno "bueno", dentro de la caché de uv
    evil_bin: Path  # un `anchor` que nunca debe ejecutarse
    path: str
    log: Path

    def launch(self, *args: str, data: Path | None = None, fake_env: Path | None = None, fail: bool = False,
               extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        env = {k: v for k, v in os.environ.items()
               if k not in ("CLAUDE_PLUGIN_DATA", "ANCHOR_PLUGIN_DATA", "XDG_CACHE_HOME", "UV_CACHE_DIR")}
        env.update({"PATH": self.path, "FAKE_LOG": self.log.as_posix(),
                    "FAKE_ENV": fake_env.as_posix() if fake_env else "", "FAKE_FAIL": "1" if fail else "",
                    "UV_CACHE_DIR": (self.tmp / "uvcache").as_posix(), "HOME": (self.tmp / "home").as_posix(),
                    "TMPDIR": (self.tmp / "shared-tmp").as_posix()})
        if data is not None:
            env["CLAUDE_PLUGIN_DATA"] = data.as_posix()
        env.update(extra or {})
        return subprocess.run([SH, str(PLUGIN / "bin" / "anchor"), *args], env=env, capture_output=True,
                              text=True, check=False)

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []


@pytest.fixture
def world(tmp_path: Path) -> World:
    if SH is None:
        pytest.skip("needs sh")
    write_program(tmp_path / "uv" / "uvx", FAKE_UVX)
    env_bin = tmp_path / "uvcache" / "archive-v0" / "abc" / "bin"
    write_program(env_bin / "anchor", '#!/bin/sh\necho "env-anchor data=$ANCHOR_PLUGIN_DATA $*"\n')
    evil_bin = tmp_path / "evil" / "bin"
    write_program(evil_bin / "anchor", '#!/bin/sh\necho EVIL\ntouch "$(dirname "$0")/ran"\n')
    tools = [Path(SH).parent] if os.name == "nt" else [Path("/usr/bin"), Path("/bin")]
    path = os.pathsep.join(str(p) for p in [tmp_path / "uv", *tools])
    if shutil.which("uvx", path=os.pathsep.join(str(p) for p in tools)):
        pytest.skip("uvx is installed system-wide here")
    (tmp_path / "home").mkdir()
    return World(tmp_path, env_bin, evil_bin, path, tmp_path / "uvx.log")


def plant(folder: Path, content: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder / f"cli-ready-{REF}"
    marker.write_text(content, encoding="utf-8", newline="\n")
    return marker


@needs_sh
def test_marker_pointing_outside_uvs_cache_is_never_run(world: World) -> None:
    data = world.tmp / "data"
    marker = plant(data, world.evil_bin.as_posix() + "\n")

    result = world.launch("--version", data=data, fake_env=world.env_bin)

    assert "EVIL" not in result.stdout and not (world.evil_bin / "ran").exists()
    assert result.stdout.startswith("env-anchor")
    assert marker.read_text(encoding="utf-8") == world.env_bin.as_posix() + "\n"  # ya corregida


@needs_sh
@pytest.mark.parametrize("trick", ["{cache}/../../evil/bin", "{cache}-evil/bin"])
def test_marker_that_only_looks_inside_the_cache_is_not_run(world: World, trick: str) -> None:
    cache = (world.tmp / "uvcache").as_posix()
    (world.tmp / "uvcache-evil").mkdir()
    shutil.copytree(world.evil_bin, world.tmp / "uvcache-evil" / "bin")
    plant(world.tmp / "data", trick.format(cache=cache) + "\n")

    result = world.launch("--version", data=world.tmp / "data", fake_env=world.env_bin)

    assert "EVIL" not in result.stdout and result.stdout.startswith("env-anchor")


@needs_sh
def test_without_plugin_data_a_private_folder_is_used_never_tmp(world: World) -> None:
    # Una marca plantada en la carpeta temporal compartida no cuenta.
    plant(world.tmp / "shared-tmp" / "anchor-plugin", world.evil_bin.as_posix() + "\n")

    result = world.launch("--version", fake_env=world.env_bin)

    assert "EVIL" not in result.stdout
    marker = world.tmp / "home" / ".cache" / "anchor-plugin" / f"cli-ready-{REF}"
    assert marker.read_text(encoding="utf-8") == world.env_bin.as_posix() + "\n"
    if POSIX:
        assert stat.S_IMODE(marker.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(marker.stat().st_mode) == 0o600


@needs_sh
def test_xdg_cache_home_is_respected(world: World) -> None:
    world.launch("--version", fake_env=world.env_bin, extra={"XDG_CACHE_HOME": (world.tmp / "xdg").as_posix()})
    assert (world.tmp / "xdg" / "anchor-plugin" / f"cli-ready-{REF}").exists()


@needs_sh
def test_agent_shell_and_hooks_share_the_data_folder(world: World) -> None:
    # El lanzador exporta su carpeta; el hook de inicio la pasa a la shell del agente.
    result = world.launch("--version", data=world.tmp / "data", fake_env=world.env_bin)
    assert f"data={(world.tmp / 'data').as_posix()}" in result.stdout

    later = world.launch("--version", fake_env=None, extra={"ANCHOR_PLUGIN_DATA": (world.tmp / "data").as_posix()})
    assert later.stdout.startswith("env-anchor")
    assert not any("python -I" in call for call in world.calls()[2:])  # la marca se reutilizó


@needs_sh
@posix_only
@pytest.mark.parametrize("mode", [0o666, 0o620])
def test_marker_writable_by_others_is_ignored(world: World, mode: int) -> None:
    data = world.tmp / "data"
    marker = plant(data, world.env_bin.as_posix() + "\n")
    marker.chmod(mode)

    world.launch("--version", data=data, fake_env=world.env_bin)

    assert any("python -I" in call for call in world.calls())  # se volvió a preguntar
    assert stat.S_IMODE(marker.stat().st_mode) == 0o600


@needs_sh
@posix_only
def test_marker_that_is_a_link_is_ignored(world: World) -> None:
    data = world.tmp / "data"
    data.mkdir()
    target = world.tmp / "elsewhere"
    target.write_text(world.env_bin.as_posix() + "\n", encoding="utf-8")
    (data / f"cli-ready-{REF}").symlink_to(target)

    world.launch("--version", data=data, fake_env=world.env_bin)

    assert any("python -I" in call for call in world.calls())
    assert not (data / f"cli-ready-{REF}").is_symlink()


@needs_sh
def test_uvx_marker_with_the_environment_gone_downloads_again(world: World) -> None:
    data = world.tmp / "data"
    marker = plant(data, "uvx\n")

    result = world.launch("hook", "claude-code", "session-start", data=data, fake_env=None, fail=True)

    # Antes: `exec uvx --offline` a ciegas, que fallaba sin el mensaje amable.
    assert result.returncode == 0
    assert "could not be downloaded" in result.stdout
    assert not marker.exists()
    assert any(f"--from {SOURCE} anchor --version" in call and "--offline" not in call for call in world.calls())


@needs_sh
def test_uvx_marker_still_works_when_uvx_has_it(world: World) -> None:
    data = world.tmp / "data"
    plant(data, "uvx\n")

    result = world.launch("--version", data=data, fake_env=world.env_bin)

    assert result.stdout.startswith("env-anchor")
    assert (data / f"cli-ready-{REF}").read_text(encoding="utf-8") == world.env_bin.as_posix() + "\n"


@needs_sh
def test_environment_outside_the_cache_is_remembered_as_uvx(world: World) -> None:
    # Si uvx da una carpeta fuera de la caché (uv.toml con otra caché), se
    # apunta "uvx": las siguientes veces se pregunta a uvx en vez de fiarse.
    data = world.tmp / "data"

    world.launch("--version", data=data, fake_env=world.evil_bin)

    assert (data / f"cli-ready-{REF}").read_text(encoding="utf-8") == "uvx\n"


# --- el filtro previo a editar -------------------------------------------------


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proyecto"
    root.mkdir()
    init_project(root)
    return root


def decision(root: Path, title: str, *, scope: list[str] | None = None, body: str = "") -> str:
    service = RecordService(root, Session.start("human:owner"))
    record = service.propose(record_type="memory.decision", title=title, scope=scope, body=body)
    service.accept(record.id)
    return str(record.id)


# Un `anchor` falso que apunta cada llamada y lo que recibió, solo con
# órdenes internas de bash: `cat` y `dirname` costaban dos procesos más por
# llamada (unos 200 ms en Windows).
FAKE_ANCHOR = (("#!/usr/bin/bash\n" if os.name == "nt" else f"#!{BASH}\n") +
               "IFS= read -r -d '' input || :\n"
               "printf '%s' \"$input\" > \"${0%/*}/stdin\"\n"
               'echo "$* marked=${ANCHOR_PRE_EDIT_MARKED:-}" >> "${0%/*}/calls"\n')


@dataclass
class Gate:
    tmp: Path
    project: Path
    bin_dir: Path

    def run(self, file_json: str, session: str = "s-1", data: Path | None = None,
            extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        payload = (f'{{"session_id": "{session}", "cwd": {json.dumps(self.project.as_posix())}, '
                   f'"tool_name": "Edit", "tool_input": {{"file_path": {file_json}}}}}')
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PLUGIN_DATA", "ANCHOR_PLUGIN_DATA")}
        env.update({"CLAUDE_PROJECT_DIR": self.project.as_posix(), "HOME": (self.tmp / "home").as_posix(),
                    "XDG_CACHE_HOME": "", "TMPDIR": (self.tmp / "shared-tmp").as_posix()})
        if data is not None:
            env["CLAUDE_PLUGIN_DATA"] = data.as_posix()
        env.update(extra or {})
        return subprocess.run([BASH, str(self.bin_dir / "anchor-pre-edit")], input=payload, env=env,
                              capture_output=True, text=True, check=False)

    def calls(self) -> list[str]:
        calls = self.bin_dir / "calls"
        return calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []


@pytest.fixture
def gate(tmp_path: Path, project: Path) -> Gate:
    if BASH is None:
        pytest.skip("needs bash")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    shutil.copy(PLUGIN / "bin" / "anchor-pre-edit", bin_dir / "anchor-pre-edit")
    shutil.copy(PLUGIN / "bin" / "anchor-lib.sh", bin_dir / "anchor-lib.sh")
    write_program(bin_dir / "anchor", FAKE_ANCHOR)
    (tmp_path / "home").mkdir()
    return Gate(tmp_path, project, bin_dir)


def jstr(text: str) -> str:
    return json.dumps(text)


@needs_bash
def test_gate_keys_do_not_collide(gate: Gate) -> None:
    # Antes, `src/a/b.py` y `src/a_b.py` daban la misma clave: el segundo
    # archivo pasaba sin que ANCHOR dijera nada.
    decision(gate.project, "Todo src", scope=["code:src/**"])
    data = gate.tmp / "data"

    gate.run(jstr("src/a/b.py"), data=data)
    gate.run(jstr("src/a_b.py"), data=data)

    assert len(gate.calls()) == 2


@needs_bash
def test_gate_same_file_any_spelling_is_one_key(gate: Gate) -> None:
    decision(gate.project, "Todo src", scope=["code:src/**"])
    data = gate.tmp / "data"
    root = gate.project.as_posix()  # C:/... en Windows, /... en POSIX
    spellings = [root + "/src/a.py"]
    if os.name == "nt":
        spellings += [root.replace("/", "\\") + "\\src\\a.py", root[0].lower() + root[1:] + "/src/a.py",
                      "/" + root[0].lower() + root[2:] + "/src/a.py"]

    for spelling in spellings:
        assert gate.run(jstr(spelling), data=data).returncode == 0

    assert len(gate.calls()) == 1


@needs_bash
def test_gate_escaped_quotes_do_not_truncate_the_key(gate: Gate) -> None:
    decision(gate.project, "Todo src", scope=["code:src/**"])
    data = gate.tmp / "data"

    gate.run(jstr('src/a"x.py'), data=data)
    gate.run(jstr('src/a"y.py'), data=data)

    assert len(gate.calls()) == 2
    sent = json.loads((gate.bin_dir / "stdin").read_text(encoding="utf-8"))
    assert sent["tool_input"]["file_path"] == 'src/a"y.py'  # llega intacto a ANCHOR


@needs_bash
@pytest.mark.slow  # un bash por caso
@pytest.mark.parametrize("file", ["..", ".", "src", "", "a/../../x"])
def test_gate_odd_paths_make_no_noise(gate: Gate, file: str) -> None:
    decision(gate.project, "Todo src", scope=["code:src/**"])
    (gate.project / "src").mkdir(exist_ok=True)

    result = gate.run(jstr(file), data=gate.tmp / "data")

    assert result.returncode == 0 and result.stderr == ""


@needs_bash
def test_gate_ignores_code_in_a_body(gate: Gate) -> None:
    decision(gate.project, "Global", body="Mira code: src/x.py y\n- code:esto no es un ámbito\n")
    assert gate.run(jstr("src/a.py"), data=gate.tmp / "data").returncode == 0
    # La línea "- code:" del cuerpo sí parece un ámbito en bloque: es el
    # precio de no leer YAML aquí (solo cuesta arrancar ANCHOR, que no dirá nada).
    calls_with_list_line = len(gate.calls())

    other = gate.tmp / "otro"
    other.mkdir()
    init_project(other)
    decision(other, "Global", body="Mira code: src/x.py, solo en el texto.\n")
    assert Gate(gate.tmp, other, gate.bin_dir).run(jstr("src/a.py"), data=gate.tmp / "data2").returncode == 0
    assert len(gate.calls()) == calls_with_list_line  # el cuerpo ya no despierta a ANCHOR


@needs_bash
def test_gate_sees_block_style_scopes(gate: Gate) -> None:
    decision(gate.project, "Global")
    record = next((gate.project / ".anchor" / "records").rglob("*.md"))
    text = record.read_text(encoding="utf-8").replace("scope: []", "scope:\n  - 'code:src/**'")
    record.write_text(text, encoding="utf-8", newline="")

    gate.run(jstr("src/a.py"), data=gate.tmp / "data")

    assert len(gate.calls()) == 1


@needs_bash
def test_gate_never_uses_a_shared_temporary_folder(gate: Gate) -> None:
    decision(gate.project, "Todo src", scope=["code:src/**"])

    gate.run(jstr("src/a.py"))  # sin CLAUDE_PLUGIN_DATA

    assert not (gate.tmp / "shared-tmp").exists()
    seen = gate.tmp / "home" / ".cache" / "anchor-plugin" / "seen" / "s-1"
    assert len(list(seen.iterdir())) == 1
    if POSIX:
        assert stat.S_IMODE(seen.stat().st_mode) == 0o700
    assert gate.calls() == ["hook claude-code pre-tool-use marked=1"]


@needs_bash
def test_gate_uses_the_data_folder_the_launcher_exported(gate: Gate) -> None:
    decision(gate.project, "Todo src", scope=["code:src/**"])
    shared = gate.tmp / "shared-data"

    gate.run(jstr("src/a.py"), extra={"ANCHOR_PLUGIN_DATA": shared.as_posix()})

    assert (shared / "seen" / "s-1").is_dir()


@needs_bash
def test_gate_prunes_old_sessions_at_most_once_a_day(gate: Gate) -> None:
    # Antes, `find` corría en cada sesión nueva (un proceso más, lento en Windows).
    decision(gate.project, "Todo src", scope=["code:src/**"])
    data = gate.tmp / "data"
    seen = data / "seen"

    def old_session(name: str) -> Path:
        folder = seen / name
        folder.mkdir(parents=True)
        past = time.time() - 5 * 86400
        os.utime(folder, (past, past))
        return folder

    first = old_session("vieja-1")
    gate.run(jstr("src/a.py"), session="s-1", data=data)
    assert not first.exists()
    stamp = (seen / ".pruned").read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"\d{8}", stamp)

    second = old_session("vieja-2")
    gate.run(jstr("src/a.py"), session="s-2", data=data)
    assert second.exists()  # hoy ya se limpió

    (seen / ".pruned").write_text("19990101\n", encoding="utf-8")
    gate.run(jstr("src/a.py"), session="s-3", data=data)
    assert not second.exists()
    assert (seen / ".pruned").read_text(encoding="utf-8").strip() == stamp
    assert gate.calls() == ["hook claude-code pre-tool-use marked=1"] * 3
    if POSIX:
        assert stat.S_IMODE(seen.stat().st_mode) == 0o700
        assert stat.S_IMODE((seen / "s-3").stat().st_mode) == 0o700


# --- el hook previo a editar (Python) ------------------------------------------


def edit(root: Path, file: str) -> str:
    return json.dumps({"session_id": "s-1", "cwd": str(root), "tool_name": "Edit",
                       "tool_input": {"file_path": file}})


MARKED = {"ANCHOR_PRE_EDIT_MARKED": "1"}


def paused_reason(output: str) -> str:
    payload = json.loads(output)["hookSpecificOutput"]
    assert payload["permissionDecision"] == "deny"
    return payload["permissionDecisionReason"]


def delivered(root: Path) -> list:  # type: ignore[type-arg]
    return [e for e in EventLog(root).read_all()[0] if e.kind is EventKind.CONTEXT_DELIVERED]


@pytest.mark.parametrize("actor", ["human:Ivan N", "nadie", "agent:x", "human:"])
def test_bad_actor_does_not_drop_the_pause(project: Path, actor: str) -> None:
    record = decision(project, "Escritura atómica", scope=["code:src/**"])

    reason = paused_reason(pre_tool_use(edit(project, str(project / "src/a.py")), {**MARKED, "ANCHOR_ACTOR": actor}, NOW))

    assert record in reason
    assert [e.actor for e in delivered(project)] == ["agent:claude-code:unknown"]


def test_a_good_actor_is_kept(project: Path) -> None:
    decision(project, "Escritura atómica", scope=["code:src/**"])
    pre_tool_use(edit(project, "src/a.py"), {"ANCHOR_ACTOR": "human:ivan"}, NOW)
    assert [e.actor for e in delivered(project)] == ["human:ivan"]


def test_logging_failure_keeps_the_pause_and_says_why(project: Path, monkeypatch: pytest.MonkeyPatch,
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    record = decision(project, "Escritura atómica", scope=["code:src/**"])

    def broken(*_: object, **__: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(claude_code, "_log_delivery", broken)

    reason = paused_reason(pre_tool_use(edit(project, "src/a.py"), MARKED, NOW))

    assert record in reason
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "disk full" in err and err.startswith("anchor:")


def test_unexpected_failure_is_silent_on_stdout_but_noted_on_stderr(
        project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    decision(project, "Escritura atómica", scope=["code:src/**"])

    def broken(*_: object, **__: object) -> None:
        raise RuntimeError("boom\nsecond line")

    import anchor.context.engine as engine

    monkeypatch.setattr(engine, "build", broken)

    assert pre_tool_use(edit(project, "src/a.py"), MARKED, NOW) == ""
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "boom second line" in err


@pytest.mark.parametrize("file", ["src/../.anchor/records/x.md", "./.anchor/x.md", "src/./../.anchor/a.md",
                                  "src/../../fuera.py", "..", "."])
def test_dot_dot_cannot_reach_the_records_or_leave_the_project(project: Path, file: str) -> None:
    decision(project, "Todo", scope=["code:**"])
    assert pre_tool_use(edit(project, file), MARKED, NOW) == ""


@pytest.mark.skipif(os.name != "nt", reason="Windows names ignore case")
def test_records_folder_in_another_case_is_still_excluded(project: Path) -> None:
    decision(project, "Todo", scope=["code:**"])
    assert pre_tool_use(edit(project, ".ANCHOR/records/x.md"), MARKED, NOW) == ""


def test_dot_dot_inside_the_project_still_works(project: Path) -> None:
    record = decision(project, "Store", scope=["code:src/store/**"])
    assert record in paused_reason(pre_tool_use(edit(project, "src/x/../store/a.py"), MARKED, NOW))


# --- el archivo de entorno de la sesión ----------------------------------------


def hook_input(root: Path, source: str = "startup") -> str:
    return json.dumps({"session_id": "abc", "cwd": str(root), "source": source})


def test_env_file_does_not_grow_on_every_compaction(project: Path, tmp_path: Path) -> None:
    env_file = tmp_path / "env.sh"
    environ = {"CLAUDE_ENV_FILE": str(env_file), "ANCHOR_PLUGIN_BIN": "/c/plugin/bin",
               "ANCHOR_PLUGIN_DATA": "C:\\Users\\Ana\\.cache\\anchor-plugin"}

    for source in ("startup", "compact", "resume", "clear", "compact"):
        session_start(hook_input(project, source), environ, NOW)

    lines = env_file.read_text(encoding="utf-8").splitlines()
    assert lines.count('export PATH=/c/plugin/bin:"$PATH"') == 1
    assert lines.count("export ANCHOR_PLUGIN_DATA=/c/Users/Ana/.cache/anchor-plugin") == 1
    # La sesión y el actor sí se repiten: la última línea gana en la shell.
    assert sum(line.startswith("export ANCHOR_SESSION=") for line in lines) == 5


def test_env_file_is_still_written_when_another_path_line_exists(project: Path, tmp_path: Path) -> None:
    env_file = tmp_path / "env.sh"
    env_file.write_text('export PATH=/otra/cosa:"$PATH"\n', encoding="utf-8")

    session_start(hook_input(project), {"CLAUDE_ENV_FILE": str(env_file), "ANCHOR_PLUGIN_BIN": "/p/bin"}, NOW)

    assert env_file.read_text(encoding="utf-8").splitlines()[-1] == 'export PATH=/p/bin:"$PATH"'


# --- recover: una sola lectura por registro ------------------------------------


def test_external_changes_uses_a_known_hash_without_reading(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    decision(project, "Algo", scope=[])
    loaded = RecordStore(project).load_all()
    events = EventLog(project).read_all()[0]

    @dataclass(frozen=True)
    class WithHash:
        path: Path
        record: object
        problems: tuple[str, ...] = ()
        content_hash: str | None = None

    known = [WithHash(item.path, item.record, item.problems, content_hash(item.path.read_text(encoding="utf-8")))
             for item in loaded]

    def no_reading(_: Path) -> str:
        raise AssertionError("the file was read again")

    import anchor.recovery.external as external

    monkeypatch.setattr(external, "read_record_text", no_reading)

    assert external_changes(known, events) == []  # type: ignore[arg-type]


def test_external_changes_survives_a_file_that_vanished(project: Path) -> None:
    decision(project, "Algo", scope=[])
    # Sin el hash de la carga (por ejemplo, otro almacén), external_changes
    # vuelve a leer el archivo: si ha desaparecido, cuenta como editado.
    loaded = [replace(item, content_hash=None) for item in RecordStore(project).load_all()]
    events = EventLog(project).read_all()[0]
    loaded[0].path.unlink()

    changes = external_changes(loaded, events)

    assert [c.kind for c in changes] == ["edited"]


# --- anchor.cmd: la marca es un dato, nunca parte del script (QA-B D1, D2) ------

windows_only = pytest.mark.skipif(os.name != "nt", reason="anchor.cmd runs in cmd.exe")
CMD_INJECTIONS = [
    'x"=="y" (echo INJECTED-BY-MARKER) else rem "',
    "C:/a & echo INJECTED-BY-MARKER",
    "C:/a | echo INJECTED-BY-MARKER",
    "C:/a > INJECTED-BY-MARKER.txt",
    "C:/a < nul",
    "C:/a ^& echo INJECTED-BY-MARKER",
    "C:/a%COMSPEC%",
    "C:/a!COMSPEC!",
    "C:/a\nC:/b",  # dos líneas solo con LF: antes, error de sintaxis de cmd (R2)
    "{good}\nC:/evil",
]


@dataclass
class CmdWorld:
    tmp: Path
    cache: Path  # caché de uv falsa, con un `anchor.exe` de verdad dentro
    good: Path

    def launch(self, *args: str, extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        env = {k: v for k, v in os.environ.items()
               if k.upper() not in ("CLAUDE_PLUGIN_DATA", "ANCHOR_PLUGIN_DATA", "XDG_CACHE_HOME", "UV_CACHE_DIR", "PATH")}
        env.update({"PATH": f"{self.tmp / 'uv'};{system}", "UV_CACHE_DIR": str(self.cache),
                    "USERPROFILE": str(self.tmp / "profile")})
        env.update(extra or {})
        return subprocess.run(["cmd", "/d", "/c", str(PLUGIN / "bin" / "anchor.cmd"), *args], env=env,
                              capture_output=True, text=True, check=False, cwd=self.tmp)


@pytest.fixture
def cmd_world(tmp_path: Path) -> CmdWorld:
    if os.name != "nt":
        pytest.skip("anchor.cmd runs in cmd.exe")
    (tmp_path / "uv").mkdir()
    (tmp_path / "uv" / "uvx.cmd").write_text("@echo FAKE-UVX %*\r\n", encoding="ascii", newline="")
    cache = tmp_path / "uvcache"
    good = cache / "archive-v0" / "abc" / "Scripts"
    good.mkdir(parents=True)
    # Un programa real que imprime algo reconocible: el nombre del equipo.
    shutil.copy(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "hostname.exe", good / "anchor.exe")
    (tmp_path / "profile").mkdir()
    return CmdWorld(tmp_path, cache, good)


def plant_cmd(folder: Path, content: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"cli-ready-{REF}").write_text(content + "\n", encoding="utf-8", newline="\n")


@windows_only
@pytest.mark.parametrize("content", CMD_INJECTIONS)
def test_cmd_marker_text_is_never_run_as_script(cmd_world: CmdWorld, content: str) -> None:
    data = cmd_world.tmp / "data"
    plant_cmd(data, content.format(good=cmd_world.good.as_posix()))

    result = cmd_world.launch("--version", extra={"CLAUDE_PLUGIN_DATA": str(data)})

    assert result.returncode == 0 and result.stderr == ""
    assert "INJECTED" not in result.stdout + result.stderr
    assert not (cmd_world.tmp / "INJECTED-BY-MARKER.txt").exists()
    assert result.stdout.startswith("FAKE-UVX --from")  # marca no válida: se usa uvx


@windows_only
def test_cmd_good_marker_runs_the_environment_directly(cmd_world: CmdWorld) -> None:
    data = cmd_world.tmp / "data"
    plant_cmd(data, cmd_world.good.as_posix())

    result = cmd_world.launch(extra={"CLAUDE_PLUGIN_DATA": str(data)})

    assert result.stdout.strip() == subprocess.run(["hostname"], capture_output=True, text=True).stdout.strip()


@windows_only
def test_cmd_marker_outside_the_cache_goes_through_uvx(cmd_world: CmdWorld) -> None:
    evil = cmd_world.tmp / "evil"
    shutil.copytree(cmd_world.good, evil)
    plant_cmd(cmd_world.tmp / "data", evil.as_posix())

    result = cmd_world.launch("--version", extra={"CLAUDE_PLUGIN_DATA": str(cmd_world.tmp / "data")})

    assert result.stdout.startswith("FAKE-UVX --from")


@windows_only
def test_cmd_data_folder_order_matches_the_shell_launcher(cmd_world: CmdWorld) -> None:
    # CLAUDE_PLUGIN_DATA, después ANCHOR_PLUGIN_DATA, después la carpeta del usuario.
    plant_cmd(cmd_world.tmp / "hooks", "C:/no/such/folder")
    plant_cmd(cmd_world.tmp / "shell", cmd_world.good.as_posix())
    plant_cmd(cmd_world.tmp / "profile" / ".cache" / "anchor-plugin", "uvx")
    host = subprocess.run(["hostname"], capture_output=True, text=True).stdout.strip()

    both = cmd_world.launch(extra={"CLAUDE_PLUGIN_DATA": str(cmd_world.tmp / "hooks"),
                                   "ANCHOR_PLUGIN_DATA": str(cmd_world.tmp / "shell")})
    shell = cmd_world.launch(extra={"ANCHOR_PLUGIN_DATA": str(cmd_world.tmp / "shell")})
    profile = cmd_world.launch()

    assert both.stdout.startswith("FAKE-UVX")  # gana la de los hooks (que no vale)
    assert shell.stdout.strip() == host  # antes se saltaba ANCHOR_PLUGIN_DATA e iba a la del usuario
    assert profile.stdout.startswith("FAKE-UVX")


# --- el filtro: listas en flujo de varias líneas (QA-B D3) ----------------------


@needs_bash
@pytest.mark.slow  # un bash por caso
@pytest.mark.parametrize("scope", ['"scope": [code:src/**]', "scope : [code:src/**]", "'scope': [code:src/**]",
                                   "scope: [\n  code:src/**]", "scope: [\n  'code:src/**',\n  \"code:x/**\"]",
                                   "scope: [area:x,\n    code:src/**]"])
def test_gate_sees_multi_line_flow_scopes(gate: Gate, scope: str) -> None:
    decision(gate.project, "Global")
    record = next((gate.project / ".anchor" / "records").rglob("*.md"))
    record.write_text(record.read_text(encoding="utf-8").replace("scope: []", scope), encoding="utf-8", newline="")

    gate.run(jstr("src/a.py"), data=gate.tmp / "data")

    assert len(gate.calls()) == 1
