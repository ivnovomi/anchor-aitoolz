"""Endurecimiento del almacenamiento: concurrencia, carreras de Windows,
rutas que salen de `.anchor/` y búsqueda de registros por id."""

import json
import subprocess
import sys
import textwrap
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from anchor.domain.event import Event, EventKind
from anchor.domain.ids import IdKind, InvalidIdError, RecordId
from anchor.services import records as services
from anchor.services.records import RecordService, Session
from anchor.store.doctor import run_doctor
from anchor.store.event_log import EventLog, content_hash
from anchor.store.project import init_project, records_dir
from anchor.store import record_store
from anchor.store.record_store import RecordStore, read_record_text
from anchor.store.records import RecordFormatError, dump_record

from helpers import make_record


def _spawn(code: str, *args: str) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-c", textwrap.dedent(code), *args],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )


def _wait(processes: list[subprocess.Popen[str]], timeout: float = 120) -> list[tuple[int, str, str]]:
    results = []
    for process in processes:
        out, err = process.communicate(timeout=timeout)
        results.append((process.returncode, out, err))
    return results


# --- 1. registro de eventos con varios procesos --------------------------------

_APPENDER = """
    import sys
    from datetime import datetime, UTC
    from pathlib import Path
    from anchor.domain.event import Event, EventKind
    from anchor.domain.ids import RecordId
    from anchor.store.event_log import EventLog
    root, session, worker, count = Path(sys.argv[1]), RecordId.parse(sys.argv[2]), sys.argv[3], int(sys.argv[4])
    log = EventLog(root)
    now = datetime(2026, 12, 23, tzinfo=UTC)
    for n in range(count):
        log.append(Event.new(kind=EventKind.CONTEXT_DELIVERED, actor="human:test", session=session,
                             data={"worker": worker, "n": n, "pad": "x" * 300}, now=now))
"""


@pytest.mark.slow
def test_concurrent_appends_to_one_session_lose_nothing(tmp_path: Path) -> None:
    init_project(tmp_path)
    session = RecordId.new(IdKind.SESSION)
    # El tamaño más pequeño que, con el código anterior, perdía eventos en
    # 3 de 3 ejecuciones (medido en Windows).
    workers, per_worker = 4, 50
    processes = [_spawn(_APPENDER, str(tmp_path), str(session), str(w), str(per_worker)) for w in range(workers)]
    for code, _, err in _wait(processes):
        assert code == 0, err

    events, bad = EventLog(tmp_path).read_all()
    assert bad == []
    assert len(events) == workers * per_worker
    seen = {(e.data["worker"], e.data["n"]) for e in events}
    assert len(seen) == workers * per_worker


def test_incomplete_last_line_is_not_reported_as_bad(tmp_path: Path) -> None:
    """Un lector que llega a mitad de una escritura no debe ver una línea rota."""
    init_project(tmp_path)
    folder = tmp_path / ".anchor" / "events" / "2026-12"
    folder.mkdir(parents=True)
    (folder / f"{RecordId.new(IdKind.SESSION)}.jsonl").write_bytes(b'{"schema": "anchor.ev')
    events, bad = EventLog(tmp_path).read_all()
    assert events == [] and bad == []


# --- 2. reemplazo atómico mientras otros leen (Windows) -------------------------

_WRITER = """
    import sys
    from pathlib import Path
    from anchor.store.files import write_text_atomic
    path, texts = Path(sys.argv[1]), [Path(sys.argv[2]).read_text(encoding="utf-8"),
                                      Path(sys.argv[3]).read_text(encoding="utf-8")]
    for n in range(150):
        write_text_atomic(path, texts[n % 2])
"""

_READER = """
    import sys, time
    from pathlib import Path
    from anchor.store.record_store import RecordStore
    path, stop = Path(sys.argv[1]), Path(sys.argv[2])
    invalid = reads = 0
    print("ready", flush=True)
    deadline = time.monotonic() + 60
    while not stop.exists() and time.monotonic() < deadline:
        loaded = RecordStore._load(path)
        reads += 1
        if loaded.record is None:
            invalid += 1
            print(loaded.problems, file=sys.stderr)
    print(reads, invalid)
"""


@pytest.mark.slow
def test_replace_while_readers_read_never_fails(tmp_path: Path) -> None:
    a, b = make_record(n=1, title="Versión A"), make_record(n=1, title="Versión B")
    target = tmp_path / f"{a.id}.md"
    (tmp_path / "a.txt").write_bytes(dump_record(a).encode())
    (tmp_path / "b.txt").write_bytes(dump_record(b).encode())
    target.write_bytes(dump_record(a).encode())
    stop = tmp_path / "stop"

    readers = [_spawn(_READER, str(target), str(stop)) for _ in range(3)]
    for reader in readers:  # que todos estén leyendo antes de empezar a escribir
        assert reader.stdout is not None and reader.stdout.readline().strip() == "ready"
    writer = _spawn(_WRITER, str(target), str(tmp_path / "a.txt"), str(tmp_path / "b.txt"))
    [(code, _, err)] = _wait([writer])
    stop.write_text("")
    results = _wait(readers)

    assert code == 0, err
    for reader_code, out, err in results:
        assert reader_code == 0, err
        reads, invalid = map(int, out.split()[-2:])
        assert invalid == 0, err[:500]


# --- 4. un solo "buscar registro por id" ----------------------------------------


def test_find_validates_the_id_before_touching_the_disk(tmp_path: Path) -> None:
    init_project(tmp_path)
    store = RecordStore(tmp_path)
    for bad in ["*", "../../etc/passwd", "dec_*", "dec_01jfx8q2w3e4r5t6y7v8j9k0p1", ""]:
        with pytest.raises(InvalidIdError):
            store.find(bad)


def test_find_uses_the_type_folder_and_falls_back(tmp_path: Path) -> None:
    init_project(tmp_path)
    store = RecordStore(tmp_path)
    record = make_record(n=3)
    canonical = store.save(record)
    assert store.find(record.id) == canonical
    assert store.find(str(record.id)) == canonical

    misplaced = make_record(n=4)
    wrong = records_dir(tmp_path) / "task" / f"{misplaced.id}.md"
    wrong.write_bytes(dump_record(misplaced).encode())
    assert store.find(misplaced.id) == wrong

    with pytest.raises(services.RecordNotFoundError):
        store.find(make_record(n=5).id)
    with pytest.raises(services.RecordNotFoundError):
        store.find(RecordId.new(IdKind.SESSION))


def test_get_refuses_a_file_whose_id_differs_from_its_name(tmp_path: Path) -> None:
    init_project(tmp_path)
    inner, outer = make_record(n=6), make_record(n=7)
    path = records_dir(tmp_path) / "memory" / f"{outer.id}.md"
    path.write_bytes(dump_record(inner).encode())
    service = RecordService(tmp_path, Session.start("human:owner"))
    with pytest.raises(RecordFormatError, match="contains"):
        service.get(outer.id)


# --- 5. rutas que salen de .anchor/ ---------------------------------------------


def _link_dir(link: Path, target: Path) -> None:
    """Junction en Windows, enlace simbólico en el resto; si no se puede, se salta."""
    try:
        if sys.platform == "win32":
            import _winapi

            _winapi.CreateJunction(str(target), str(link))
        else:
            link.symlink_to(target, target_is_directory=True)
    except (OSError, AttributeError, NotImplementedError) as error:
        pytest.skip(f"cannot create a directory link here: {error}")


@pytest.fixture
def escaped(tmp_path: Path) -> tuple[Path, Path]:
    """Proyecto cuya carpeta `records/task` apunta fuera del proyecto."""
    root, outside = tmp_path / "project", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    init_project(root)
    task_dir = records_dir(root) / "task"
    task_dir.rmdir()
    _link_dir(task_dir, outside)
    return root, outside


def test_propose_refuses_to_write_outside_anchor(escaped: tuple[Path, Path]) -> None:
    root, outside = escaped
    service = RecordService(root, Session.start("human:owner"))
    with pytest.raises(record_store.UnsafePathError):
        service.propose(record_type="task.item", title="Escapar")
    assert list(outside.iterdir()) == []
    # lo que no sale de .anchor/ sigue funcionando
    service.propose(record_type="memory.note", title="Dentro")


def test_files_outside_anchor_are_not_read_and_doctor_reports_them(escaped: tuple[Path, Path]) -> None:
    root, outside = escaped
    planted = make_record("task.item", n=8)
    (outside / f"{planted.id}.md").write_bytes(dump_record(planted).encode())

    loaded = RecordStore(root).load_all()
    assert [item.record for item in loaded] == [None]
    assert "outside" in loaded[0].problems[0]
    report = run_doctor(root)
    assert report.errors == 1
    assert any(f.issue.code == "outside-anchor" for f in report.findings)
    with pytest.raises(services.RecordNotFoundError):
        RecordStore(root).find(planted.id)


def test_save_resolves_inside_anchor_normally(tmp_path: Path) -> None:
    init_project(tmp_path)
    path = RecordStore(tmp_path).save(make_record(n=9))
    assert path.is_file()


# --- hash del contenido al leer (para `recover`, sin segunda lectura) ------------


def test_load_all_sets_the_content_hash_external_changes_uses(tmp_path: Path) -> None:
    from anchor.store.event_log import content_hash
    from anchor.store.record_store import read_record_text

    init_project(tmp_path)
    store = RecordStore(tmp_path)
    path = store.save(make_record(n=10, body="línea con tilde\r\nfin CRLF\n"))
    broken = records_dir(tmp_path) / "memory" / "roto.md"
    broken.write_bytes(b"no es un registro")

    by_path = {item.path: item for item in store.load_all()}
    assert by_path[path].content_hash == content_hash(read_record_text(path))
    assert by_path[path].content_hash.startswith("sha256:")
    assert by_path[broken].record is None and by_path[broken].content_hash is None


# --- QA cycle 1: N1 lectores sin bloqueo, N3 última línea sin salto ---------------

def _event_line(session: RecordId, n: int) -> bytes:
    from anchor.domain.event import Event, EventKind

    event = Event.new(kind=EventKind.CONTEXT_DELIVERED, actor="human:test", session=session, data={"n": n})
    return json.dumps(event.model_dump(mode="json", by_alias=True), sort_keys=True).encode()


@pytest.mark.slow
def test_readers_are_not_blocked_while_an_append_holds_the_lock(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from anchor.interfaces.cli import main

    init_project(tmp_path)
    session = RecordId.new(IdKind.SESSION)
    path = EventLog(tmp_path).base / "2026-12" / f"{session}.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(_event_line(session, 1) + b"\n")
    holder = _spawn(_HOLD_LOCK_VIA_LOG, str(tmp_path), str(path))  # un `append` de verdad, parado dentro
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "locked"
        events, bad = EventLog(tmp_path).read_all()
        assert len(events) in (1, 2) and bad == []  # la línea del hijo puede estar ya escrita
        assert main(["log", "--project", str(tmp_path)]) == 0
        assert "Permission denied" not in capsys.readouterr().err
    finally:
        holder.wait(timeout=30)


def test_os_errors_without_a_file_name_do_not_print_none(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from anchor.interfaces.cli import main

    init_project(tmp_path)

    def denied(self: EventLog) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(EventLog, "read_all", denied)
    assert main(["log", "--project", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "Permission denied" in err and "None" not in err


def test_append_after_a_complete_line_without_newline_keeps_both(tmp_path: Path) -> None:
    from anchor.domain.event import Event, EventKind

    init_project(tmp_path)
    session = RecordId.new(IdKind.SESSION)
    log = EventLog(tmp_path)
    first = Event.new(kind=EventKind.CONTEXT_DELIVERED, actor="human:test", session=session, data={"n": 1})
    path = log.path_for(first)
    path.parent.mkdir(parents=True)
    path.write_bytes(json.dumps(first.model_dump(mode="json", by_alias=True)).encode())  # sin "\n"

    log.append(Event.new(kind=EventKind.CONTEXT_DELIVERED, actor="human:test", session=session,
                         data={"n": 2}, now=first.ts))
    events, bad = log.read_all()
    assert bad == []
    assert sorted(e.data["n"] for e in events) == [1, 2]


def test_doctor_reports_an_event_file_without_final_newline(tmp_path: Path) -> None:
    init_project(tmp_path)
    session = RecordId.new(IdKind.SESSION)
    path = EventLog(tmp_path).base / "2026-12" / f"{session}.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(_event_line(session, 1))
    report = run_doctor(tmp_path)
    assert [f.issue.code for f in report.findings] == ["event-line-unterminated"]
    assert report.warnings == 1 and report.errors == 0


# --- QA cycle 1: N6 nombre con otras mayúsculas -----------------------------------


@pytest.mark.parametrize("name", ["DEC_{ulid}.md", "dec_{ulid}.MD"])
def test_doctor_flags_a_file_name_whose_case_differs_from_the_id(tmp_path: Path, name: str) -> None:
    if name.endswith(".MD") and sys.platform != "win32":
        pytest.skip("'*.md' does not see '.MD' on case-sensitive systems")
    init_project(tmp_path)
    record = make_record(n=11)
    path = RecordStore(tmp_path).save(record)
    renamed = path.with_name(name.format(ulid=record.id.ulid))
    path.rename(renamed)
    report = run_doctor(tmp_path)
    assert [f.issue.code for f in report.findings] == ["wrong-location"]
    assert "case" in report.findings[0].issue.message


# --- QA cycle 2: R1 el bloqueo no vive en el propio registro -------------------------


@pytest.mark.slow
@pytest.mark.skipif(sys.platform != "win32", reason="the byte-range lock problem is Windows-only")
def test_the_lock_is_not_on_the_log_file_itself(tmp_path: Path) -> None:
    """Con el bloqueo en un byte del propio registro, un registro de más de
    2 GiB volvería a bloquear a los lectores (N1). Ahora va en un archivo
    aparte en `.anchor/cache/`: ningún byte del registro queda bloqueado."""
    import msvcrt
    import os

    init_project(tmp_path)
    session = RecordId.new(IdKind.SESSION)
    path = EventLog(tmp_path).base / "2026-12" / f"{session}.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(_event_line(session, 1) + b"\n")
    holder = _spawn(_HOLD_LOCK_VIA_LOG, str(tmp_path), str(path))
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "locked"
        fd = os.open(path, os.O_RDWR | os.O_BINARY)
        try:
            for offset in (0, 0x7FFFFFFF):
                os.lseek(fd, offset, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)  # falla si otro proceso lo tiene
                os.lseek(fd, offset, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        finally:
            os.close(fd)
    finally:
        holder.wait(timeout=30)
    assert list((tmp_path / ".anchor" / "cache").glob("*.lock"))


# El hijo hace un `append` de verdad y se queda parado dentro (en `fsync`),
# con el bloqueo que use `append` tomado, sea cual sea.
_HOLD_LOCK_VIA_LOG = """
    import sys, time
    from datetime import datetime, UTC
    from pathlib import Path
    from anchor.domain.event import Event, EventKind
    from anchor.domain.ids import RecordId
    from anchor.store import event_log
    root, path = Path(sys.argv[1]), Path(sys.argv[2])
    session = RecordId.parse(path.stem)
    real_fsync = event_log.os.fsync
    def slow_fsync(fd):
        print("locked", flush=True)
        time.sleep(2)
        real_fsync(fd)
    event_log.os.fsync = slow_fsync
    event_log.EventLog(root).append(Event.new(kind=EventKind.CONTEXT_DELIVERED, actor="human:t",
                                              session=session, now=datetime(2026, 12, 23, tzinfo=UTC)))
"""


# --- un solo protocolo de bloqueo --------------------------------------------------


def test_without_a_lock_file_the_append_fails_instead_of_changing_protocol(tmp_path: Path) -> None:
    """Si `.anchor/cache/events.lock` no se puede abrir, no se pasa a otro
    tipo de bloqueo (dos procesos con métodos distintos no se excluyen): la
    escritura falla y el registro queda como estaba."""
    init_project(tmp_path)
    log = EventLog(tmp_path)
    session = RecordId.new(IdKind.SESSION)
    path = log.base / "2026-12" / f"{session}.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(_event_line(session, 1) + b"\n")
    before = path.read_bytes()
    cache = tmp_path / ".anchor" / "cache"
    if cache.exists():
        cache.rmdir()
    cache.write_text("no soy una carpeta")
    with pytest.raises(OSError):
        log.append(Event.new(kind=EventKind.CONTEXT_DELIVERED, actor="human:t", session=session,
                             now=datetime(2026, 12, 23, tzinfo=UTC)))
    assert path.read_bytes() == before


def test_a_read_only_lock_file_still_locks(tmp_path: Path) -> None:
    import os

    init_project(tmp_path)
    log = EventLog(tmp_path)
    log.lock_path.parent.mkdir(parents=True, exist_ok=True)
    log.lock_path.write_bytes(b"")
    os.chmod(log.lock_path, 0o444)
    try:
        session = RecordId.new(IdKind.SESSION)
        log.append(Event.new(kind=EventKind.CONTEXT_DELIVERED, actor="human:t", session=session,
                             now=datetime(2026, 12, 23, tzinfo=UTC)))
        events, bad = log.read_all()
        assert len(events) == 1 and bad == []
    finally:
        os.chmod(log.lock_path, 0o644)


# --- F1: un byte que no es UTF-8 en un registro de eventos ---------------------------


def test_an_undecodable_event_line_is_a_bad_line_not_a_crash(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from anchor.interfaces.cli import main

    init_project(tmp_path)
    session = RecordId.new(IdKind.SESSION)
    path = EventLog(tmp_path).base / "2026-12" / f"{session}.jsonl"
    path.parent.mkdir(parents=True)
    good = _event_line(session, 1) + b"\n"
    path.write_bytes(good + b'{"broken": "\xff\xfe"}\n' + _event_line(session, 2) + b"\n")
    events, bad = EventLog(tmp_path).read_all()
    assert len(events) == 2
    assert [(line.line, "UTF-8" in line.problem) for line in bad] == [(2, True)]
    findings = run_doctor(tmp_path).findings
    assert [(f.issue.code, f.path) for f in findings if f.issue.code == "event-line-invalid"] == [
        ("event-line-invalid", path)
    ]
    assert main(["recover", "--project", str(tmp_path)]) == 0
    assert "Traceback" not in capsys.readouterr().err


# --- F3: líneas de eventos escritas a mano ------------------------------------------


def _raw_event(event: "Event") -> bytes:
    return json.dumps(event.model_dump(mode="json", by_alias=True), ensure_ascii=False, sort_keys=True).encode() + b"\n"


def _event_codes(root: Path) -> list[str]:
    return sorted(f.issue.code for f in run_doctor(root).findings if f.issue.code.startswith("event-"))


def test_events_written_through_anchor_raise_no_event_warnings(tmp_path: Path) -> None:
    init_project(tmp_path)
    agent = RecordService(tmp_path, Session.start("agent:claude-code:test"))
    record = agent.propose(record_type="memory.decision", title="Una decisión")
    owner = RecordService(tmp_path, Session.start("human:owner"))
    owner.accept(record.id)
    newer = agent.propose(record_type="memory.decision", title="Otra")
    owner.accept(newer.id)
    owner.supersede(record.id, newer.id)
    assert _event_codes(tmp_path) == []


def test_doctor_flags_hand_written_event_lines(tmp_path: Path) -> None:
    init_project(tmp_path)
    record = RecordService(tmp_path, Session.start("agent:claude-code:test")).propose(
        record_type="memory.decision", title="Una decisión"
    )
    log = EventLog(tmp_path)
    session = RecordId.new(IdKind.SESSION)
    other = RecordId.new(IdKind.SESSION)
    now = datetime.now(UTC)

    def accepted(when: datetime, data: dict) -> "Event":
        return Event.new(kind=EventKind.RECORD_ACCEPTED, actor="human:owner", session=session,
                         subject=record.id, data=data, now=when)

    real = content_hash(read_record_text(RecordStore(tmp_path).find(record.id)))
    cases = {
        "event-in-future": (accepted(now + timedelta(days=2), {"before_hash": real, "after_hash": real}), None),
        "event-wrong-month": (accepted(datetime(2026, 11, 5, tzinfo=UTC), {"before_hash": real, "after_hash": real}),
                              "2026-10"),
        "event-wrong-session": (accepted(datetime(2026, 12, 5, tzinfo=UTC), {"before_hash": real, "after_hash": real}),
                                "other"),
        "event-hash-missing": (accepted(datetime(2026, 12, 6, tzinfo=UTC), {"status": "active"}), None),
        "event-hash-unknown": (accepted(datetime(2026, 12, 7, tzinfo=UTC),
                                        {"before_hash": real, "after_hash": "sha256:" + "0" * 64}), None),
    }
    for code, (event, where) in cases.items():
        target = log.path_for(event)
        if where == "other":
            target = target.with_name(f"{other}.jsonl")
        elif where:
            target = log.base / where / target.name
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "ab") as file:
            file.write(_raw_event(event))
        assert code in _event_codes(tmp_path), code
        target.unlink()
    assert _event_codes(tmp_path) == []


# --- N11: archivos de eventos o registros que no se pueden leer ----------------------


@pytest.fixture(params=["jsonl-directory", "jsonl-unreadable", "md-directory"])
def unreadable_project(request: pytest.FixtureRequest, tmp_path: Path):  # type: ignore[no-untyped-def]
    import os
    import subprocess as sp

    init_project(tmp_path)
    RecordService(tmp_path, Session.start("human:owner")).propose(record_type="memory.note", title="Algo")
    month = EventLog(tmp_path).base / "2026-12"
    month.mkdir(parents=True, exist_ok=True)
    restore = None
    if request.param == "jsonl-directory":
        (month / f"{RecordId.new(IdKind.SESSION)}.jsonl").mkdir()
    elif request.param == "md-directory":
        (records_dir(tmp_path) / "memory" / f"{RecordId.new(IdKind.MEMORY)}.md").mkdir()
    else:
        target = month / f"{RecordId.new(IdKind.SESSION)}.jsonl"
        target.write_bytes(_event_line(RecordId.parse(target.stem), 1) + b"\n")
        if sys.platform == "win32":
            user = os.environ.get("USERNAME", "")
            denied = sp.run(["icacls", str(target), "/deny", f"{user}:(R)"], capture_output=True)
            if denied.returncode != 0:
                pytest.skip("cannot deny read access here")
            restore = ["icacls", str(target), "/remove:d", user]
        else:
            if os.geteuid() == 0:
                pytest.skip("root can read anything")
            target.chmod(0)
            restore = target
        try:
            target.read_bytes()
            pytest.skip("the file is still readable")
        except OSError:
            pass
    yield tmp_path
    if isinstance(restore, list):
        sp.run(restore, capture_output=True)
    elif restore is not None:
        restore.chmod(0o644)


def test_doctor_survives_unreadable_files(unreadable_project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from anchor.interfaces.cli import main

    report = run_doctor(unreadable_project)
    assert report.findings  # se dice, como línea o registro ilegible
    main(["doctor", "--project", str(unreadable_project)])
    assert "Traceback" not in capsys.readouterr().err


def test_recover_and_checkpoint_survive_unreadable_files(
    unreadable_project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from anchor.interfaces.cli import main

    assert main(["recover", "--project", str(unreadable_project)]) == 0
    assert main(["checkpoint", "--summary", "fin", "--project", str(unreadable_project)]) == 0
    assert "Traceback" not in capsys.readouterr().err


def test_the_session_start_briefing_survives_unreadable_files(unreadable_project: Path) -> None:
    from anchor.adapters.claude_code import session_start

    raw = json.dumps({"session_id": "abc-123", "source": "startup", "cwd": str(unreadable_project)})
    payload = json.loads(session_start(raw, {}, datetime(2026, 12, 23, tzinfo=UTC)))
    assert "ANCHOR recover" in payload["hookSpecificOutput"]["additionalContext"]
