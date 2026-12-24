"""Ruta rápida del hook antes de editar: contesta lo mismo que la normal, o cede.

Prueba de oro (dec_01MAJFT4E6RE3WB3YGF93F83F1): para muchos casos, la salida
de `pre_edit_fast.answer` es idéntica byte a byte a la de
`claude_code.pre_tool_use`, y el evento `context.delivered` que apuntan es el
mismo salvo el id. Y con cualquier duda sobre la caché, la rápida cede
(`Fallback`) sin escribir nada.

"""

import json
import os
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from helpers import make_record

from anchor.adapters import pre_edit_fast as fast
from anchor.adapters.claude_code import pre_tool_use
from anchor.domain.event import Event, EventKind
from anchor.domain.ids import IdKind, RecordId
from anchor.domain.record import ACTOR_PATTERN
from anchor.services.records import RecordService, Session
from anchor.store.event_log import EventLog
from anchor.store.project import init_project
from anchor.store.cache_header import CACHE_FILE
from anchor.store.record_store import RecordStore

NOW = datetime(2026, 12, 23, 9, 0, 0, 123456, tzinfo=UTC)
SESSION = str(RecordId.new(IdKind.SESSION))
ENV = {"ANCHOR_SESSION": SESSION, "ANCHOR_ACTOR": "agent:claude-code:test"}
MARKED = ENV | {"ANCHOR_PRE_EDIT_MARKED": "1"}


@pytest.fixture(autouse=True)
def _user_key_dir(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """La clave que firma la caché va a una carpeta temporal, no a la del usuario."""
    from anchor.store import cache_header

    folder = tmp_path_factory.mktemp("user-cache")
    monkeypatch.setenv("LOCALAPPDATA", str(folder))
    monkeypatch.setenv("XDG_CACHE_HOME", str(folder))
    monkeypatch.setattr(cache_header, "_keys", {})
    return folder


@pytest.fixture
def pure_fast(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """La ruta rápida con sus piezas de verdad; solo se comprueba, además, que
    cada línea de evento que escribe es la que escribiría pydantic."""
    written: list[str] = []
    real = fast._append_event

    def append(root: Path, line: str, now: datetime, session: str) -> None:
        event = Event.model_validate(json.loads(line))
        assert json.dumps(event.model_dump(mode="json", by_alias=True), ensure_ascii=False, sort_keys=True) == line
        assert EventLog(root).path_for(event) == root / ".anchor" / "events" / f"{now:%Y-%m}" / f"{session}.jsonl"
        real(root, line, now, session)
        written.append(line)

    monkeypatch.setattr(fast, "_append_event", append)
    return written


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proyecto"
    root.mkdir()
    init_project(root)
    return root


def add(root: Path, title: str, *, scope: list[str] | None = None, body: str = "", by: str | None = "human:owner",
        record_type: str = "memory.decision", importance: int = 3, proposer: str = "agent:claude-code:test") -> str:
    """Propuesto por `proposer` y aceptado por `by` (sin aceptar si `by` es None)."""
    record = RecordService(root, Session.start(proposer)).propose(
        record_type=record_type, title=title, scope=scope, body=body, importance=importance)
    if by is not None:
        RecordService(root, Session.start(by)).accept(record.id)
    return str(record.id)


def age(root: Path, seconds: int = 60) -> None:
    """Todo `.anchor/` cambiado hace un rato: fuera de la ventana de 2 s."""
    past = time.time() - seconds
    for path in (root / ".anchor").rglob("*"):
        os.utime(path, (past, past))


def warm(root: Path) -> None:
    """Archivos viejos y caché de registros escrita (la escribe `load_all`)."""
    age(root)
    RecordStore(root).load_all()
    assert (root / ".anchor" / "cache" / CACHE_FILE).is_file()


def edit(root: Path, file: str) -> str:
    return json.dumps({"session_id": "s-1", "cwd": str(root), "tool_name": "Edit",
                       "tool_input": {"file_path": file, "old_string": "a", "new_string": "b"}})


def delivered(root: Path) -> list[Event]:
    return [e for e in EventLog(root).read_all()[0] if e.kind is EventKind.CONTEXT_DELIVERED]


def golden(root: Path, file: str, environ: dict[str, str]) -> str:
    """Las dos rutas sobre el mismo proyecto (la caché va firmada para esta
    raíz: en una copia no valdría): primero la rápida, después la normal.
    Misma salida, byte a byte, y el mismo evento salvo el id."""
    warm(root)
    quick = fast.answer(edit(root, file), environ, NOW)
    after_quick = delivered(root)
    full = pre_tool_use(edit(root, file), environ, NOW)
    after_full = delivered(root)
    assert quick == full
    expected = 1 if full else 0
    assert len(after_quick) == expected and len(after_full) == 2 * expected
    if full:
        a, b = (e.model_dump(mode="json", by_alias=True) for e in after_full)
        assert a.pop("id") != b.pop("id")
        assert a == b
    return full


CASES = {
    "nothing applies": dict(records=[("Global", None, "human:owner")], file="src/a.py"),
    "human decision, marked": dict(records=[("Atómico", ["code:src/**"], "human:owner")], file="src/a.py"),
    "human decision, unmarked": dict(records=[("Atómico", ["code:src/**"], "human:owner")], file="src/a.py",
                                     marked=False),
    "agent decision": dict(records=[("Del agente", ["code:src/**"], "agent:claude-code:test")], file="src/a.py"),
    "pending only": dict(records=[("Quizá", ["code:src/**"], None)], file="src/a.py"),
    "mixed": dict(records=[("Humano", ["code:src/**"], "human:owner"), ("Agente", ["code:src/x/**"],
                                                                          "agent:claude-code:test"),
                           ("Pendiente", ["code:src/x/*.py"], None), ("Global", None, "human:owner"),
                           ("Otro sitio", ["code:docs/**"], "human:owner")], file="src/x/a.py"),
    "unicode": dict(records=[("Ñandú «comillas» \"dobles\" 🚀", ["code:src/ñ/**"], "human:owner")],
                    file="src/ñ/añadir.py", body="Línea uno\n\n  sangrada — con raya\n"),
    "absolute path": dict(records=[("Atómico", ["code:src/**"], "human:owner")], file="ABS:src/a.py"),
    "outside the project": dict(records=[("Atómico", ["code:**"], "human:owner")], file="../fuera.py"),
    "the records themselves": dict(records=[("Atómico", ["code:**"], "human:owner")], file=".anchor/x.md"),
    "symbol scope": dict(records=[("Función", ["code:src/a.py::f"], "human:owner")], file="src/a.py"),
}


@pytest.mark.parametrize("name", list(CASES))
def test_fast_and_full_answer_the_same(project: Path, pure_fast: list[str], name: str) -> None:
    case = CASES[name]
    for title, scope, by in case["records"]:
        add(project, title, scope=scope, by=by, body=case.get("body", "Cuerpo de " + title))
    file = case["file"]
    if file.startswith("ABS:"):
        file = str(project / file.removeprefix("ABS:"))
    golden(project, file, MARKED if case.get("marked", True) else ENV)


def test_constraints_and_tasks_and_importance_order(project: Path, pure_fast: list[str]) -> None:
    for n in range(6):
        add(project, f"Regla {n}", scope=["code:src/**"], record_type="policy.constraint", importance=1 + n % 5)
        add(project, f"Decisión {n}", scope=[f"code:src/{n}/**", "code:src/**"], importance=1 + (n * 2) % 5,
            by="human:owner" if n % 2 else "agent:claude-code:test")
    add(project, "Tarea pendiente", scope=["code:src/**"], record_type="task.item", by=None)
    assert "Regla 0" in golden(project, "src/3/a.py", MARKED)


def test_budget_summarizes_and_excludes_the_same(project: Path, pure_fast: list[str]) -> None:
    long_body = "palabra " * 900  # ~1800 tokens cada uno: no caben todos en 2500
    for n in range(4):
        add(project, f"Grande {n}", scope=["code:src/**"], body=long_body, importance=1 + n)
        add(project, f"Global grande {n}", body=long_body)
    for n in range(40):
        add(project, f"Propuesta {n}", scope=["code:src/**"], by=None, body="x")
    out = golden(project, "src/a.py", MARKED)
    event = delivered(project)[0]
    assert event.data["excluded"]  # algunas propuestas no caben
    assert "Grande 3" in out


def test_superseded_by_an_agent_is_unconfirmed_in_both(project: Path, pure_fast: list[str]) -> None:
    old = add(project, "v1", scope=["code:src/**"])
    new = add(project, "v2", scope=["code:src/**"], by=None)
    RecordService(project, Session.start("agent:claude-code:test")).supersede(RecordId.parse(old), RecordId.parse(new))
    out = golden(project, "src/a.py", MARKED)
    assert "NOT confirmed by the user (accepted by agent:claude-code:test)" in out


def test_hand_written_active_record_in_both(project: Path, pure_fast: list[str]) -> None:
    RecordStore(project).save(make_record("memory.decision", title="A mano", scope=["code:src/**"]))
    assert "no acceptance recorded" in golden(project, "src/a.py", MARKED)


def test_bad_actor_and_session_fall_back_the_same_way(project: Path, pure_fast: list[str]) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    environ = {"ANCHOR_ACTOR": "human:Ivan N", "ANCHOR_SESSION": "no-es-un-id", "ANCHOR_PRE_EDIT_MARKED": "1"}
    warm(project)
    fast.answer(edit(project, "src/a.py"), environ, NOW)
    event = delivered(project)[0]
    assert event.actor == "agent:claude-code:unknown" and event.session.kind is IdKind.SESSION


# --- cuándo cede -----------------------------------------------------------------


def fallback(root: Path, environ: dict[str, str] = MARKED) -> None:
    before = len(delivered(root))
    with pytest.raises(fast.Fallback):
        fast.answer(edit(root, "src/a.py"), environ, NOW)
    assert len(delivered(root)) == before


def cache_file(root: Path) -> Path:
    return root / ".anchor" / "cache" / CACHE_FILE


def test_falls_back_without_a_cache(project: Path, pure_fast: list[str]) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    cache_file(project).unlink()
    fallback(project)


@pytest.mark.parametrize("content", ["", "{", "[]", '{"schema": "otro"}',
                                     '{"schema": "anchor.records-cache/1", "record_schema": "anchor.record/1"}'])
def test_falls_back_on_a_corrupt_cache(project: Path, pure_fast: list[str], content: str) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    cache_file(project).write_text(content, encoding="utf-8")
    fallback(project)


def test_falls_back_when_the_header_is_from_other_code(project: Path, pure_fast: list[str],
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    monkeypatch.setattr(fast, "_validity", lambda: lambda header: False)
    fallback(project)


def test_falls_back_on_a_stale_entry(project: Path, pure_fast: list[str]) -> None:
    record = add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    path = next((project / ".anchor" / "records").rglob(f"{record}.md"))
    path.write_text(path.read_text(encoding="utf-8").replace("Atómico", "Cambiado"), encoding="utf-8")
    age(project, 30)  # viejo, pero con otra firma
    fallback(project)


def _same_size_edit_with_restored_dates(path: Path, old: bytes, new: bytes) -> None:
    """QA-B: edición en su sitio, del mismo tamaño, y las fechas de antes. En
    Windows la firma (mtime, tamaño, ino, dev) no cambia."""
    assert len(old) == len(new)
    info = path.stat()
    data = path.read_bytes()
    assert old in data
    with open(path, "r+b") as file:  # en su sitio: el mismo archivo (mismo ino)
        file.write(data.replace(old, new))
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))


def test_falls_back_on_a_same_size_edit_with_restored_dates(project: Path, pure_fast: list[str]) -> None:
    record = add(project, "Atómico", scope=["code:src/**"], body="Usar AAAA siempre.")
    warm(project)
    path = next((project / ".anchor" / "records").rglob(f"{record}.md"))
    _same_size_edit_with_restored_dates(path, b"AAAA", b"BBBB")
    fallback(project)
    # Y la ruta normal (la que contesta entonces) ve el contenido de verdad.
    out = pre_tool_use(edit(project, "src/a.py"), MARKED, NOW)
    assert "Usar BBBB siempre." in out and "AAAA" not in out


def test_same_size_status_edit_cannot_make_a_proposal_binding(project: Path, pure_fast: list[str]) -> None:
    """El caso peligroso: una propuesta que pasa a "activa" sin cambiar la firma."""
    record = add(project, "Quizá", scope=["code:src/**"], by=None)
    warm(project)
    path = next((project / ".anchor" / "records").rglob(f"{record}.md"))
    _same_size_edit_with_restored_dates(path, b"status: proposed", b"status: active  ")
    fallback(project)
    assert "NOT confirmed by the user (no acceptance recorded)" in pre_tool_use(edit(project, "src/a.py"), MARKED, NOW)


def test_falls_back_on_a_racy_file(project: Path, pure_fast: list[str]) -> None:
    record = add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    path = next((project / ".anchor" / "records").rglob(f"{record}.md"))
    os.utime(path, None)  # ahora mismo: dentro de la ventana de 2 s
    fallback(project)


def test_falls_back_on_a_record_not_in_the_cache(project: Path, pure_fast: list[str]) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    RecordStore(project).save(make_record("memory.decision", n=7, title="Nueva", scope=["code:src/**"]))
    age(project)
    fallback(project)


def test_falls_back_when_a_record_is_gone(project: Path, pure_fast: list[str]) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    gone = add(project, "Se irá", scope=["code:src/**"])
    warm(project)
    next((project / ".anchor" / "records").rglob(f"{gone}.md")).unlink()
    fallback(project)


def test_falls_back_on_an_invalid_record(project: Path, pure_fast: list[str]) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    (project / ".anchor" / "records" / "memory" / "roto.md").write_text("no es un registro\n", encoding="utf-8")
    warm(project)  # la caché no guarda los inválidos
    fallback(project)


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_falls_back_on_a_link_in_records(project: Path, pure_fast: list[str], tmp_path: Path) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    (project / ".anchor" / "records" / "memory" / "enlace.md").symlink_to(tmp_path / "x.md")
    fallback(project)


def test_falls_back_when_pure_helpers_are_missing(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)

    def missing() -> dict[str, object]:
        raise fast.Fallback("missing")

    monkeypatch.setattr(fast, "_pure", missing)
    fallback(project)


def test_main_exits_3_on_fallback(project: Path, monkeypatch: pytest.MonkeyPatch,
                                  capsys: pytest.CaptureFixture[str]) -> None:
    def boom(*_: object, **__: object) -> str:
        raise fast.Fallback("x")

    monkeypatch.setattr(fast, "answer", boom)
    assert fast.main() == fast.FALLBACK
    assert capsys.readouterr().out == ""


def test_fast_module_does_not_import_pydantic_or_yaml() -> None:
    import subprocess
    import sys

    code = ("import sys, anchor.adapters.pre_edit_fast, anchor.recovery.activations\n"
            "bad = sorted(m for m in sys.modules if m.split('.')[0] in ('pydantic', 'yaml', 'pydantic_core'))\n"
            "print(bad)")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


# --- quién aceptó: sin caché en disco ---------------------------------------------


def test_activations_ignore_a_planted_cache(project: Path) -> None:
    """Una caché sin firmar en `.anchor/cache/` no puede hacer pasar por humana
    una aceptación de un agente: no se lee ninguna."""
    from anchor.recovery import activations

    record = add(project, "a", scope=["code:src/**"], by="agent:claude-code:test")
    forged = {"schema": "anchor.activations-cache/1", "files": {}}
    (project / ".anchor" / "cache").mkdir(exist_ok=True)
    (project / ".anchor" / "cache" / "activations-v1.json").write_text(json.dumps(forged), encoding="utf-8")
    assert activations.activators_for(project, [record], ACTOR_PATTERN) == {record: "agent:claude-code:test"}


def test_activations_see_a_new_acceptance(project: Path) -> None:
    from anchor.recovery import activations

    record = add(project, "a", by=None)
    age(project)
    assert activations.activators_for(project, [record], ACTOR_PATTERN) == {}
    RecordService(project, Session.start("human:owner")).accept(RecordId.parse(record))
    assert activations.activators_for(project, [record], ACTOR_PATTERN) == {record: "human:owner"}


def test_event_line_keeps_the_time_zone_like_pydantic() -> None:
    from datetime import timedelta, timezone

    for now in (NOW, NOW.replace(microsecond=0), NOW.astimezone(timezone(timedelta(hours=2)))):
        line = fast.event_line(actor="human:owner", session=SESSION, data={"a": [1, None, "ñ"]}, now=now,
                               event_id=str(RecordId.new(IdKind.EVENT)))
        event = Event.model_validate(json.loads(line))
        assert json.dumps(event.model_dump(mode="json", by_alias=True), ensure_ascii=False, sort_keys=True) == line


# --- la cadena entera: anchor-pre-edit → Python del entorno → respuesta ----------

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "anchor"
BASH = shutil.which("bash")
needs_bash = pytest.mark.skipif(BASH is None, reason="needs bash")
SHEBANG = "#!/usr/bin/bash\n" if os.name == "nt" else f"#!{BASH}\n"


def program(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(SHEBANG + text, encoding="utf-8", newline="\n")
    path.chmod(0o755)


@pytest.fixture
def chain(tmp_path: Path) -> dict[str, Path]:
    """Un plugin de prueba: anchor-pre-edit y anchor-lib.sh de verdad, un
    `anchor` falso que apunta si lo llaman, y un entorno "de uvx" dentro de una
    caché de uv de prueba cuyo `python` es el de estas pruebas."""
    if BASH is None:
        pytest.skip("needs bash")
    import sys

    plugin = tmp_path / "plugin"
    bin_dir = plugin / "bin"
    bin_dir.mkdir(parents=True)
    for name in ("anchor-pre-edit", "anchor-lib.sh"):
        shutil.copy(PLUGIN / "bin" / name, bin_dir / name)
    (plugin / "cli-version").write_text("0123abc\n", encoding="utf-8")
    program(bin_dir / "anchor", 'IFS= read -r -d "" _ || :\necho called >> "${0%/*}/calls"\n')
    env = tmp_path / "uvcache" / "archive-v0" / "x" / ("Scripts" if os.name == "nt" else "bin")
    python = Path(sys.executable).as_posix()
    program(env / "python", f'exec "{python}" "$@"\n')
    data = tmp_path / "data"
    data.mkdir()
    (data / "cli-ready-0123abc").write_text(env.as_posix() + "\n", encoding="utf-8", newline="\n")
    return {"bin": bin_dir, "env": env, "data": data, "uvcache": tmp_path / "uvcache", "tmp": tmp_path}


def run_chain(chain: dict[str, Path], root: Path, file: str, session: str = "s-1",
              extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    payload = edit(root, file).replace('"s-1"', json.dumps(session))
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PLUGIN_DATA", "ANCHOR_PLUGIN_DATA")}
    env.update({"CLAUDE_PROJECT_DIR": root.as_posix(), "CLAUDE_PLUGIN_DATA": chain["data"].as_posix(),
                "UV_CACHE_DIR": chain["uvcache"].as_posix(), "HOME": chain["tmp"].as_posix(),
                "ANCHOR_SESSION": SESSION, "ANCHOR_ACTOR": "agent:claude-code:test"} | (extra or {}))
    return subprocess.run([BASH, str(chain["bin"] / "anchor-pre-edit")], input=payload, env=env,
                          capture_output=True, text=True, encoding="utf-8", check=False)


def calls(chain: dict[str, Path]) -> int:
    path = chain["bin"] / "calls"
    return len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0


import subprocess  # noqa: E402


@needs_bash
def test_chain_answers_fast_with_the_same_output(project: Path, chain: dict[str, Path]) -> None:
    add(project, "Atómico", scope=["code:src/**"], body="Siempre con os.replace.")
    warm(project)
    twin = project.parent / "twin"
    shutil.copytree(project, twin)

    result = run_chain(chain, project, "src/a.py")

    assert result.returncode == 0 and result.stderr == ""
    assert calls(chain) == 0  # contestó la ruta rápida
    expected = pre_tool_use(edit(twin, "src/a.py"), MARKED, NOW)
    assert result.stdout == expected + "\n"
    assert len(delivered(project)) == 1


@needs_bash
def test_chain_falls_back_when_the_cache_is_stale(project: Path, chain: dict[str, Path]) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    (project / ".anchor" / "cache" / CACHE_FILE).unlink()

    result = run_chain(chain, project, "src/a.py")

    assert result.returncode == 0 and calls(chain) == 1 and result.stdout == ""
    assert delivered(project) == []  # la rápida no escribió nada


@needs_bash
def test_chain_falls_back_only_on_exit_75(project: Path, chain: dict[str, Path]) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    program(chain["env"] / "python", "exit 75\n")

    assert run_chain(chain, project, "src/a.py").returncode == 0 and calls(chain) == 1


@needs_bash
@pytest.mark.parametrize("code", [1, 3, 120])
def test_chain_never_falls_back_on_other_codes(project: Path, chain: dict[str, Path], code: int) -> None:
    """3 es lo que da `abort()` en Windows: pudo pasar después de apuntar el evento."""
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    program(chain["env"] / "python", f"exit {code}\n")

    result = run_chain(chain, project, "src/a.py")
    assert result.returncode == 0 and calls(chain) == 0 and f"(exit {code})" in result.stderr


@needs_bash
def test_chain_other_failures_never_ask_the_full_path(project: Path, chain: dict[str, Path]) -> None:
    """F5: un fallo que no es 3 pudo llegar después de apuntar el evento; la
    ruta normal lo apuntaría otra vez. Se sigue sin respuesta, con una nota."""
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    program(chain["env"] / "python", "exit 1\n")

    result = run_chain(chain, project, "src/a.py")

    assert result.returncode == 0 and result.stdout == "" and calls(chain) == 0
    assert "fast pre-edit check failed (exit 1)" in result.stderr


@needs_bash
def test_chain_env_without_the_fast_module_falls_back(project: Path, chain: dict[str, Path]) -> None:
    """Un commit fijado más viejo, sin `pre_edit_fast`: la importación falla y es 3."""
    import sys

    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    base = Path(getattr(sys, "_base_executable", sys.executable)).as_posix()  # sin ANCHOR instalado
    program(chain["env"] / "python", f'exec "{base}" "$@"\n')

    result = run_chain(chain, project, "src/a.py")

    assert result.returncode == 0 and calls(chain) == 1 and result.stderr == ""


@needs_bash
def test_chain_never_runs_a_python_outside_uv_cache(project: Path, chain: dict[str, Path]) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    rogue = chain["tmp"] / "rogue"
    program(rogue / "python", 'echo rogue > "${0%/*}/ran"\n')
    (chain["data"] / "cli-ready-0123abc").write_text(rogue.as_posix() + "\n", encoding="utf-8", newline="\n")

    run_chain(chain, project, "src/a.py")

    assert not (rogue / "ran").exists() and calls(chain) == 1


@needs_bash
def test_chain_repeated_edit_skips_python_entirely(project: Path, chain: dict[str, Path]) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    run_chain(chain, project, "src/a.py")
    program(chain["env"] / "python", 'echo ran > "${0%/*}/ran"\n')

    assert run_chain(chain, project, "src/a.py").stdout == ""
    assert not (chain["env"] / "ran").exists() and calls(chain) == 0


def test_falls_back_on_a_cache_copied_from_another_folder(project: Path, pure_fast: list[str]) -> None:
    """Un `.anchor/cache/` llegado en un zip o un tar no sirve: va firmado para otra raíz."""
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    copy = project.parent / "copia"
    shutil.copytree(project, copy)
    fallback(copy)


def test_falls_back_on_a_cache_signed_with_another_key(project: Path, pure_fast: list[str],
                                                      monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from anchor.store import cache_header

    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    # Otro usuario: otra carpeta de clave (la variable de los tests manda sobre LOCALAPPDATA).
    monkeypatch.setenv("ANCHOR_CACHE_KEY_DIR", str(tmp_path / "otro-usuario"))
    monkeypatch.setattr(cache_header, "_keys", {})
    fallback(project)


def test_falls_back_on_an_unsigned_cache(project: Path, pure_fast: list[str]) -> None:
    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    data = cache_file(project).read_bytes()
    cache_file(project).write_bytes(data.partition(b"\n")[2])  # solo el cuerpo, sin la firma
    fallback(project)


def test_main_after_the_event_never_signals_fallback(project: Path, pure_fast: list[str],
                                                     monkeypatch: pytest.MonkeyPatch,
                                                     capsys: pytest.CaptureFixture[str]) -> None:
    """F5: con el evento ya apuntado, un stdout cerrado no es "cede" (3): eso
    haría que la ruta normal apuntara un segundo `context.delivered`."""
    import io
    import sys

    add(project, "Atómico", scope=["code:src/**"])
    warm(project)

    class Closed(io.BytesIO):
        def write(self, _: object) -> int:  # type: ignore[override]
            raise OSError("stdout closed")

    class FakeOut:
        buffer = Closed()

        def flush(self) -> None:
            raise OSError("stdout closed")

    monkeypatch.setattr(sys, "stdin", type("In", (), {"buffer": io.BytesIO(edit(project, "src/a.py").encode())})())
    monkeypatch.setattr(sys, "stdout", FakeOut())
    for key, value in MARKED.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))

    assert fast.main() == 0
    assert len(delivered(project)) == 1 and len(pure_fast) == 1
    assert "could not write the answer" in capsys.readouterr().err


def test_main_with_no_stdout_at_all(project: Path, pure_fast: list[str], monkeypatch: pytest.MonkeyPatch,
                                    capsys: pytest.CaptureFixture[str]) -> None:
    """G1: con stdout cerrado al arrancar, `sys.stdout` es None: ni traceback ni FALLBACK."""
    import io
    import sys

    add(project, "Atómico", scope=["code:src/**"])
    warm(project)
    monkeypatch.setattr(sys, "stdin", type("In", (), {"buffer": io.BytesIO(edit(project, "src/a.py").encode())})())
    monkeypatch.setattr(sys, "stdout", None)
    for key, value in MARKED.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))

    assert fast.main() == 0
    assert len(delivered(project)) == 1
    assert "could not write the answer" in capsys.readouterr().err
