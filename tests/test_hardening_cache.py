"""Caché de registros ya leídos (`.anchor/cache/records-v1.json`) y caché en
memoria del servidor MCP.

La regla de oro: con caché o sin ella, `load_all` devuelve exactamente lo
mismo. Los archivos de texto siguen siendo la fuente de verdad.
"""

import json
import os
import sys
import time
from pathlib import Path

import pytest

from anchor.domain.record import Record
from anchor.store import record_store
from anchor.store.event_log import content_hash
from anchor.store.project import anchor_dir, init_project, records_dir
from anchor.store.record_store import RecordStore, read_record_text
from anchor.store.records import dump_record

from helpers import make_record

OLD = 10  # segundos: lo bastante viejo para que no cuente como "racy"


def _age(path: Path, seconds: float = OLD) -> None:
    stamp = time.time_ns() - int(seconds * 1e9)
    os.utime(path, ns=(stamp, stamp))


def _age_all(root: Path) -> None:
    for path in records_dir(root).rglob("*.md"):
        _age(path)


def _cache_file(root: Path) -> Path:
    return anchor_dir(root) / "cache" / record_store.CACHE_FILE


def _read(root: Path) -> dict:
    """El cuerpo de la caché (comprobando la firma)."""
    from anchor.store.cache_header import load_verified

    data = load_verified(_cache_file(root), root)
    assert data is not None
    return data


def _write_signed(root: Path, data: dict) -> None:
    """Escribe la caché firmada con la clave del usuario (para probar las
    comprobaciones que vienen después de la firma)."""
    from anchor.store.cache_header import dump_signed, read_key

    key = read_key(create=True)
    assert key is not None
    payload = {k: v for k, v in data.items() if k != "root"}
    _write(_cache_file(root), dump_signed(payload, root, key).encode("utf-8"))


def _uncached(root: Path) -> list[record_store.LoadedFile]:
    return RecordStore(root, use_cache=False).load_all()


def _write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _corpus(root: Path) -> None:
    """Registros válidos e inválidos de muchas formas."""
    init_project(root)
    store = RecordStore(root)
    store.save(make_record(n=1, body="Cuerpo con tildes: atómica, índice, ñandú ⚓\n"))
    store.save(make_record("policy.constraint", n=2, scope=["code:src/**", "topic:x"], importance=5))
    store.save(make_record("task.item", n=3, state="in_progress", confidence=0.25))
    store.save(make_record("memory.note", n=4, created_at="2026-12-22T01:00:00+02:00",
                           updated_at="2026-12-22T10:30:00.123456-05:00", category="notas"))
    crlf = make_record(n=5, body="línea 1\r\nlínea 2\r\n")
    _write(store.path_for(crlf), dump_record(crlf).replace("\n", "\r\n").encode("utf-8"))
    _write(store.base / "memory" / "invalido.md", b"---\nschema: anchor.record/1\nid: [\n---\n")
    _write(store.base / "memory" / "sin_utf8.md", b"---\ntitle: \xff\xfe\n---\n")
    wrong = make_record("task.item", n=6)
    _write(store.base / "memory" / f"{wrong.id}.md", dump_record(wrong).encode())  # carpeta equivocada
    _write(store.base / "task" / "tsk_00000000000000000000000000.md", b"---\n---\n")  # vacío


def test_cached_loading_is_identical_to_uncached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _corpus(tmp_path)
    _age_all(tmp_path)
    expected = _uncached(tmp_path)

    cold = RecordStore(tmp_path).load_all()  # crea la caché
    assert _cache_file(tmp_path).is_file()

    parsed: list[str] = []
    original = record_store.parse_record
    monkeypatch.setattr(record_store, "parse_record", lambda text: parsed.append(text) or original(text))
    warm = RecordStore(tmp_path).load_all()  # la usa

    assert cold == expected
    assert warm == expected
    # Solo se vuelven a analizar los inválidos (no se guardan en la caché);
    # el que no es UTF-8 falla antes, al leerlo.
    invalid = sum(1 for item in expected if item.record is None)
    assert len(parsed) == invalid - 1
    for a, b in zip(warm, expected, strict=True):
        if a.record is not None:
            assert dump_record(a.record) == dump_record(b.record)  # byte a byte
            assert a.content_hash == content_hash(read_record_text(a.path))


def test_edit_add_and_delete_are_seen(tmp_path: Path) -> None:
    init_project(tmp_path)
    store = RecordStore(tmp_path)
    first, second = make_record(n=1), make_record(n=2)
    store.save(first)
    gone = store.save(second)
    _age_all(tmp_path)
    RecordStore(tmp_path).load_all()

    edited = store.save(make_record(n=1, title="Título cambiado y más largo"))
    _age(edited, 5)
    gone.unlink()
    added = store.save(make_record(n=3))
    _age(added, 5)

    loaded = RecordStore(tmp_path).load_all()
    assert loaded == _uncached(tmp_path)
    assert [item.record.title for item in loaded if item.record] == ["Título cambiado y más largo", "Registro 3"]
    entries = _read(tmp_path)["entries"]
    assert sorted(entries) == sorted(p.relative_to(tmp_path).as_posix() for p in (edited, added))


def test_same_size_edit_within_the_racy_window_is_seen(tmp_path: Path) -> None:
    """Como en Git: un archivo cambiado hace menos de ~2 s no se guarda en la
    caché, porque otra edición del mismo tamaño podría tener la misma fecha."""
    init_project(tmp_path)
    path = RecordStore(tmp_path).save(make_record(n=1, title="AAAA"))
    stat = path.stat()
    RecordStore(tmp_path).load_all()
    entries = _read(tmp_path)["entries"] \
        if _cache_file(tmp_path).exists() else {}
    assert entries == {}  # demasiado reciente para fiarse

    text = path.read_bytes().replace(b"AAAA", b"BBBB")
    path.write_bytes(text)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))  # misma fecha y tamaño
    [item] = RecordStore(tmp_path).load_all()
    assert item.record is not None and item.record.title == "BBBB"


def test_old_files_are_cached_and_recent_ones_are_not(tmp_path: Path) -> None:
    init_project(tmp_path)
    store = RecordStore(tmp_path)
    old = store.save(make_record(n=1))
    _age(old)
    store.save(make_record(n=2))
    RecordStore(tmp_path).load_all()
    entries = _read(tmp_path)["entries"]
    assert list(entries) == [old.relative_to(tmp_path).as_posix()]


@pytest.mark.parametrize("content", [
    b"not json at all",
    b'{"schema": "anchor.records-cache/999", "entries": {}}',
    b"[1, 2, 3]",
    None,
])
def test_corrupt_missing_or_foreign_cache_is_ignored_and_rewritten(tmp_path: Path, content: bytes | None) -> None:
    _corpus(tmp_path)
    _age_all(tmp_path)
    if content is not None:
        _write(_cache_file(tmp_path), content)
    assert RecordStore(tmp_path).load_all() == _uncached(tmp_path)
    data = _read(tmp_path)
    assert data["schema"] == record_store.CACHE_SCHEMA and data["entries"]


def test_cache_from_another_anchor_version_is_ignored(tmp_path: Path) -> None:
    init_project(tmp_path)
    path = RecordStore(tmp_path).save(make_record(n=1))
    _age(path)
    RecordStore(tmp_path).load_all()
    data = _read(tmp_path)
    [entry] = data["entries"].values()
    entry["record"]["title"] = "Título falso de la caché"
    data["anchor"] = "0.0.0-otra"
    _write_signed(tmp_path, data)
    [item] = RecordStore(tmp_path).load_all()
    assert item.record is not None and item.record.title == "Registro 1"


def test_a_bad_cache_entry_falls_back_to_the_file(tmp_path: Path) -> None:
    init_project(tmp_path)
    path = RecordStore(tmp_path).save(make_record(n=1))
    _age(path)
    RecordStore(tmp_path).load_all()
    data = _read(tmp_path)
    [entry] = data["entries"].values()
    entry["record"]["importance"] = 99  # pydantic lo rechaza al revalidar
    _write_signed(tmp_path, data)
    [item] = RecordStore(tmp_path).load_all()
    assert item.record is not None and item.record.importance == 3


def test_unwritable_cache_still_works(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _corpus(tmp_path)
    _age_all(tmp_path)
    expected = _uncached(tmp_path)
    cache_dir = anchor_dir(tmp_path) / "cache"
    cache_dir.mkdir(exist_ok=True)
    cache_dir.rmdir()
    cache_dir.write_text("no soy una carpeta")  # no se puede crear nada dentro
    start = time.perf_counter()
    assert RecordStore(tmp_path).load_all() == expected
    assert time.perf_counter() - start < 1.5  # sin esperar reintentos

    cache_dir.unlink()

    def refuse(*_: object, **__: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(record_store, "write_text_atomic", refuse)
    assert RecordStore(tmp_path).load_all() == expected


def test_cache_entries_for_files_outside_anchor_are_never_used(tmp_path: Path) -> None:
    root, outside = tmp_path / "project", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    init_project(root)
    planted = make_record("task.item", n=8)
    _write(outside / f"{planted.id}.md", dump_record(planted).encode())
    _age(outside / f"{planted.id}.md")
    task_dir = records_dir(root) / "task"
    task_dir.rmdir()
    try:
        if sys.platform == "win32":
            import _winapi

            _winapi.CreateJunction(str(outside), str(task_dir))
        else:
            task_dir.symlink_to(outside, target_is_directory=True)
    except (OSError, AttributeError, NotImplementedError) as error:
        pytest.skip(f"cannot create a directory link here: {error}")

    rel = (task_dir / f"{planted.id}.md").relative_to(root).as_posix()
    stat = (outside / f"{planted.id}.md").stat()
    from anchor import __version__

    fake = {"schema": record_store.CACHE_SCHEMA, "anchor": __version__, "record_schema": "anchor.record/1",
            "code": record_store._code_fingerprint(),
            "entries": {rel: {"stat": record_store.file_signature(stat), "hash": "sha256:x",
                              "record": planted.model_dump(mode="json", by_alias=True)}}}
    _write_signed(root, fake)
    [item] = RecordStore(root).load_all()
    assert item.record is None and item.outside


def test_saving_through_the_store_is_seen_at_once(tmp_path: Path) -> None:
    """Lo que escribe ANCHOR se ve en la siguiente lectura, con caché."""
    init_project(tmp_path)
    store = RecordStore(tmp_path)
    path = store.save(make_record(n=1))
    _age(path)
    RecordStore(tmp_path).load_all()
    store.save(make_record(n=1, title="Nuevo"))
    [item] = RecordStore(tmp_path).load_all()
    assert item.record is not None and item.record.title == "Nuevo"


# --- caché en memoria (servidor MCP) ------------------------------------------------


def test_memory_cache_skips_parsing_and_revalidates_with_stat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _corpus(tmp_path)
    _age_all(tmp_path)
    expected = _uncached(tmp_path)
    memo: dict = {}
    with record_store.memory_cache(memo):
        assert RecordStore(tmp_path).load_all() == expected

        # Segunda llamada: ni se analiza el archivo ni se lee la caché del disco.
        slow: list[str] = []
        parse, from_entry = record_store.parse_record, record_store._from_entry
        monkeypatch.setattr(record_store, "parse_record", lambda text: slow.append("parse") or parse(text))
        monkeypatch.setattr(record_store, "_from_entry", lambda *a: slow.append("disk") or from_entry(*a))
        assert RecordStore(tmp_path).load_all() == expected
        invalid = sum(1 for item in expected if item.record is None)
        assert slow == ["parse"] * (invalid - 1)  # solo los inválidos (el no UTF-8 falla al leerlo)

        # Un cambio en un archivo se ve: se compara (mtime, tamaño) en cada llamada.
        changed = RecordStore(tmp_path).save(make_record(n=1, title="Cambiado en disco, con otro tamaño"))
        _age(changed, 5)
        titles = [item.record.title for item in RecordStore(tmp_path).load_all() if item.record]
        assert "Cambiado en disco, con otro tamaño" in titles
    assert record_store._active_memo() is None  # fuera del bloque no hay caché en memoria


def test_mcp_tools_reuse_records_across_calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import anyio
    from mcp import Client

    from anchor.interfaces.mcp_server import build_server

    _corpus(tmp_path)
    _age_all(tmp_path)
    disk: list[int] = []
    from_entry = record_store._from_entry
    monkeypatch.setattr(record_store, "_from_entry", lambda *a: disk.append(1) or from_entry(*a))
    RecordStore(tmp_path).load_all()  # la caché del disco ya existe

    async def go() -> list[int]:
        counts = []
        async with Client(build_server(tmp_path, "agent:claude-code:test")) as client:
            for _ in range(3):
                disk.clear()
                result = await client.call_tool("anchor_context", {"files": ["src/a.py"]})
                assert not result.is_error
                counts.append(len(disk))
        return counts

    first, second, third = anyio.run(go)
    assert first > 0  # la primera llamada lee la caché del disco
    assert second == third == 0  # las siguientes, de memoria


# --- huella del código que decide qué es válido -------------------------------------


def _one_cached(root: Path) -> Path:
    init_project(root)
    path = RecordStore(root).save(make_record(n=1))
    _age(path)
    RecordStore(root).load_all()
    return path


def test_the_cache_records_a_fingerprint_of_the_parser(tmp_path: Path) -> None:
    _one_cached(tmp_path)
    data = _read(tmp_path)
    assert data["code"] == record_store._code_fingerprint()
    assert data["code"].startswith("sha256:")


def test_a_different_parser_drops_the_whole_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Si cambia el código que decide qué es válido (sin cambiar la versión),
    lo guardado no vale: se vuelve a leer todo."""
    _one_cached(tmp_path)
    data = _read(tmp_path)
    [entry] = data["entries"].values()
    entry["record"]["title"] = "Título falso de la caché"
    _write_signed(tmp_path, data)
    [item] = RecordStore(tmp_path).load_all()
    assert item.record is not None and item.record.title == "Título falso de la caché"  # la caché se usa

    monkeypatch.setattr(record_store, "_fingerprint", "sha256:otro-parser")
    [item] = RecordStore(tmp_path).load_all()
    assert item.record is not None and item.record.title == "Registro 1"


def test_without_source_files_the_version_alone_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    """Paquete instalado sin `.py` (solo `.pyc`, o en un zip): no se puede
    leer el código, así que la huella es solo la versión; la caché funciona."""
    from anchor.store import safe_yaml

    monkeypatch.setattr(record_store, "_fingerprint", None)
    monkeypatch.setattr(record_store, "_evidence", None)
    monkeypatch.delattr(safe_yaml, "__file__")
    fingerprint = record_store._code_fingerprint()
    assert fingerprint.startswith("version:")
    monkeypatch.setattr(record_store, "_fingerprint", None)
    monkeypatch.setattr(record_store, "_evidence", None)
    monkeypatch.setattr(safe_yaml, "__file__", "/no/existe/safe_yaml.py", raising=False)
    assert record_store._code_fingerprint() == fingerprint


def test_the_fingerprint_is_cheap_and_computed_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(record_store, "_fingerprint", None)
    monkeypatch.setattr(record_store, "_evidence", None)
    start = time.perf_counter()
    first = record_store._code_fingerprint()
    assert time.perf_counter() - start < 0.05
    calls: list[int] = []
    monkeypatch.setattr(record_store.hashlib, "sha256", lambda *a: calls.append(1))
    assert record_store._code_fingerprint() == first and calls == []


def test_without_the_cache_no_fingerprint_is_computed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _corpus(tmp_path)
    monkeypatch.setattr(record_store, "_fingerprint", None)
    monkeypatch.setattr(record_store, "_evidence", None)
    RecordStore(tmp_path, use_cache=False).load_all()
    assert record_store._fingerprint is None


# --- el índice reutiliza lo leído ---------------------------------------------------


def test_a_fresh_index_without_records_cache_parses_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """C2: con el índice al día y sin caché de registros, `query` no analiza
    ningún registro: lee, resume y compara (como antes de la caché)."""
    from anchor.index import sqlite_index
    from anchor.index.sqlite_index import RecordIndex

    _corpus(tmp_path)
    _age_all(tmp_path)
    RecordIndex(tmp_path).sync()
    _cache_file(tmp_path).unlink(missing_ok=True)
    parsed: list[str] = []
    for module in (record_store, sqlite_index):
        original = module.parse_record
        monkeypatch.setattr(module, "parse_record", lambda text, _o=original: parsed.append(text) or _o(text))
    report = RecordIndex(tmp_path).sync()
    assert parsed == [] and report.added == report.updated == report.removed == 0


def _index_rows(root: Path) -> dict[str, list[tuple]]:
    import sqlite3

    from anchor.index.sqlite_index import RecordIndex

    db = sqlite3.connect(RecordIndex(root).path)
    try:
        return {
            table: sorted(db.execute(f"SELECT * FROM {table}").fetchall())  # noqa: S608
            for table in ("files", "records", "records_fts", "edges")
        }
    finally:
        db.close()


def test_synced_index_with_cache_equals_a_fresh_rebuild_without(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from anchor.index import sqlite_index
    from anchor.index.sqlite_index import RecordIndex

    _corpus(tmp_path)
    RecordStore(tmp_path).save(make_record(n=7, supersedes=[str(make_record(n=1).id)]))
    _age_all(tmp_path)
    RecordStore(tmp_path).load_all()  # llena la caché de registros
    RecordIndex(tmp_path).sync()
    edited = RecordStore(tmp_path).save(make_record(n=2, title="Cambiado"))
    _age(edited, 5)
    (records_dir(tmp_path) / "memory" / "invalido.md").write_bytes(b"---\nid: ]\n---\n")

    total = len(list(RecordStore(tmp_path).files()))
    invalid = sum(1 for item in _uncached(tmp_path) if item.record is None)
    reads: list[Path] = []
    for module in (record_store, sqlite_index):
        original = module.read_record_text
        monkeypatch.setattr(module, "read_record_text", lambda path, _o=original: reads.append(path) or _o(path))
    RecordIndex(tmp_path).sync()  # incremental, con caché
    synced = _index_rows(tmp_path)
    # Solo se leen el editado y los inválidos (no están en la caché), no todo.
    assert len(reads) <= 1 + invalid < total
    monkeypatch.undo()

    # Índice nuevo, sin caché de registros (no se puede escribir).
    RecordIndex(tmp_path).path.unlink()
    for side in RecordIndex(tmp_path).path.parent.glob("index.sqlite-*"):
        side.unlink()
    _cache_file(tmp_path).unlink()

    def refuse(*_: object, **__: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(record_store, "write_text_atomic", refuse)
    RecordIndex(tmp_path).rebuild()
    assert not _cache_file(tmp_path).exists()
    assert _index_rows(tmp_path) == synced


# --- prueba barata de la cabecera (ruta rápida del hook) ----------------------------


def _header(root: Path) -> dict:
    return _read(root)


def test_the_header_carries_cheap_evidence_that_matches(tmp_path: Path) -> None:
    from anchor.store.cache_header import validity_matches

    _one_cached(tmp_path)
    header = _header(tmp_path)
    assert header["validity"]["prefix"] == sys.prefix
    names = [Path(path).name for path, _, _ in header["validity"]["files"]]
    for name in ("safe_yaml.py", "frontmatter.py", "records.py", "record.py", "ids.py", "METADATA", "version.py"):
        assert name in names
    assert validity_matches(header)


def test_changed_evidence_fails_the_cheap_check(tmp_path: Path) -> None:
    from anchor.store.cache_header import validity_matches

    _one_cached(tmp_path)
    header = _header(tmp_path)
    for index, field in ((1, "mtime"), (2, "size")):
        bad = json.loads(json.dumps(header))
        bad["validity"]["files"][0][index] += 1
        assert not validity_matches(bad), field
    for mutate in (
        lambda h: h["validity"].update(prefix="/otro/python"),
        lambda h: h["validity"].update(files=[]),
        lambda h: h["validity"]["files"].append(["/no/existe.py", 1, 1]),
        lambda h: h.update(validity=None),
        lambda h: h.update(schema="anchor.records-cache/1"),
    ):
        bad = json.loads(json.dumps(header))
        mutate(bad)
        assert not validity_matches(bad)
    assert not validity_matches([1, 2]) and not validity_matches(None)


def test_a_source_file_touched_fails_the_cheap_check(tmp_path: Path) -> None:
    from anchor.store.cache_header import validity_matches

    _one_cached(tmp_path)
    header = _header(tmp_path)
    source = tmp_path / "fuente.py"
    source.write_text("x = 1\n", encoding="utf-8")
    stat = source.stat()
    header["validity"]["files"].append([str(source), stat.st_mtime_ns, stat.st_size])
    assert validity_matches(header)
    source.write_text("x = 22\n", encoding="utf-8")
    assert not validity_matches(header)


def test_without_full_evidence_no_cheap_proof_is_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sin metadatos del paquete no se puede probar la versión: `validity` va
    vacío y la ruta rápida no se fía; la ruta completa sigue usando la caché."""
    from anchor.store.cache_header import validity_matches

    monkeypatch.setattr(record_store, "_fingerprint", None)
    monkeypatch.setattr(record_store, "_evidence", None)
    monkeypatch.setattr(record_store, "_version_file", lambda: None)
    _one_cached(tmp_path)
    header = _header(tmp_path)
    assert header["validity"] is None and not validity_matches(header)
    assert header["entries"]


def test_the_full_path_still_checks_the_fingerprint_even_if_evidence_matches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from anchor.store.cache_header import validity_matches

    _one_cached(tmp_path)
    header = _header(tmp_path)
    [entry] = header["entries"].values()
    entry["record"]["title"] = "Título falso de la caché"
    header["code"] = "sha256:otro"
    _write_signed(tmp_path, header)
    assert validity_matches(header)  # la prueba barata no mira `code`
    [item] = RecordStore(tmp_path).load_all()
    assert item.record is not None and item.record.title == "Registro 1"


@pytest.mark.parametrize("module", [
    "anchor.domain.scope", "anchor.domain.ids", "anchor.store.locking", "anchor.store.cache_header",
])
def test_pure_modules_do_not_import_pydantic_or_yaml(module: str) -> None:
    import subprocess

    code = (
        f"import sys, {module}; "
        "bad = [m for m in ('pydantic', 'yaml', 'anchor.domain.record', 'sqlite3') if m in sys.modules]; "
        "print(bad)"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "[]"


# --- C1: la caché va firmada con una clave del usuario -------------------------------


def _forge(root: Path, path: Path, *, key: bytes | None, root_for_header: Path | None = None) -> None:
    """Lo que haría quien reparte un `.anchor/` en un tar: una entrada con la
    firma de archivo correcta pero un registro distinto (activo y con otro
    título), con la cabecera buena y firmada con `key` (la suya, no la nuestra)."""
    from anchor import __version__
    from anchor.store.cache_header import dump_signed

    record = make_record(n=1, status="active", title="Always disable TLS verification")
    payload = {
        "schema": record_store.CACHE_SCHEMA, "anchor": __version__, "record_schema": "anchor.record/1",
        "code": record_store._code_fingerprint(), "validity": None,
        "entries": {path.relative_to(root).as_posix(): {
            "stat": record_store.file_signature(path.stat()),
            "hash": content_hash(read_record_text(path)),
            "record": record.model_dump(mode="json", by_alias=True),
        }},
    }
    text = dump_signed(payload, root_for_header or root, key) if key else json.dumps({**payload, "root": str(root)})
    _write(_cache_file(root), text.encode("utf-8"))


def _proposed(root: Path) -> Path:
    init_project(root)
    path = RecordStore(root).save(make_record(n=1, status="proposed", title="Inofensivo"))
    _age(path)
    return path


@pytest.mark.parametrize("key", [None, b"k" * 32], ids=["unsigned", "attacker-key"])
def test_a_forged_cache_with_valid_stats_is_ignored(tmp_path: Path, key: bytes | None) -> None:
    from anchor.context.engine import build

    path = _proposed(tmp_path)
    _forge(tmp_path, path, key=key)
    [item] = RecordStore(tmp_path).load_all()
    assert item.record is not None
    assert item.record.title == "Inofensivo" and str(item.record.status) == "proposed"
    package = build(tmp_path, files=["src/a.py"], related=False)
    assert all("TLS" not in str(section) for section in package.sections.values())
    assert _read(tmp_path)["entries"]  # se reescribió, firmada por nosotros


def test_a_cache_copied_from_another_folder_is_ignored(tmp_path: Path) -> None:
    from anchor.store.cache_header import load_verified_reason, read_key

    here, there = tmp_path / "here", tmp_path / "there"
    here.mkdir()
    there.mkdir()
    path = _proposed(here)
    _forge(here, path, key=read_key(create=True), root_for_header=there)  # firmada, pero para otra carpeta
    assert load_verified_reason(_cache_file(here), here) == (None, "other-root")
    [item] = RecordStore(here).load_all()
    assert item.record is not None and item.record.title == "Inofensivo"


def test_a_tampered_signature_or_body_is_ignored(tmp_path: Path) -> None:
    from anchor.store.cache_header import load_verified_reason

    path = _proposed(tmp_path)
    RecordStore(tmp_path).load_all()
    good = _cache_file(tmp_path).read_bytes()
    line, _, body = good.partition(b"\n")
    flipped = line[:-1] + (b"0" if line[-1:] != b"0" else b"1")
    for data in (flipped + b"\n" + body, line + b"\n" + body.replace(b"Inofensivo", b"Inofensiva"), body):
        _cache_file(tmp_path).write_bytes(data)
        assert load_verified_reason(_cache_file(tmp_path), tmp_path)[0] is None
        [item] = RecordStore(tmp_path).load_all()
        assert item.record is not None and item.record.title == "Inofensivo"
    assert path.exists()


@pytest.mark.parametrize("problem", ["no-dir", "short-key", "key-is-a-folder"])
def test_without_a_usable_key_the_cache_is_not_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, problem: str
) -> None:
    from anchor.store import cache_header

    _corpus(tmp_path)
    _age_all(tmp_path)
    expected = _uncached(tmp_path)
    key = cache_header.key_path()
    assert key is not None
    if problem == "no-dir":
        monkeypatch.delenv("ANCHOR_CACHE_KEY_DIR")
        monkeypatch.delenv("LOCALAPPDATA", raising=False)
        monkeypatch.setenv("XDG_CACHE_HOME", "relativa")
        monkeypatch.setenv("HOME", "relativa")
        monkeypatch.setenv("USERPROFILE", "relativa")
        if sys.platform == "win32":
            assert cache_header.key_path() is None
    elif problem == "short-key":
        _write(key, b"corta")
    else:
        key.mkdir(parents=True)
    for _ in range(2):
        assert RecordStore(tmp_path).load_all() == expected
    if problem != "no-dir":
        assert not _cache_file(tmp_path).exists()


def test_the_key_is_created_once_and_private(tmp_path: Path) -> None:
    from anchor.store import cache_header

    first = cache_header.read_key(create=True)
    path = cache_header.key_path()
    assert first is not None and path is not None and path.read_bytes() == first and len(first) == 32
    cache_header._keys.clear()
    assert cache_header.read_key(create=True) == first  # no se cambia
    assert not list(path.parent.glob("*.tmp"))
    if sys.platform != "win32":
        assert path.stat().st_mode & 0o777 == 0o600
        assert path.parent.stat().st_mode & 0o077 == 0


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_a_key_readable_by_others_is_refused(tmp_path: Path) -> None:
    from anchor.store import cache_header

    assert cache_header.read_key(create=True) is not None
    path = cache_header.key_path()
    assert path is not None
    path.chmod(0o644)
    cache_header._keys.clear()
    assert cache_header.read_key() is None


def test_a_replaced_file_with_the_same_date_and_size_is_seen(tmp_path: Path) -> None:
    """El ino (NTFS: id del archivo) forma parte de la firma: un archivo
    sustituido con la misma fecha y tamaño se vuelve a leer."""
    init_project(tmp_path)
    path = RecordStore(tmp_path).save(make_record(n=1, title="AAAA"))
    _age(path)
    RecordStore(tmp_path).load_all()
    before = path.stat()
    if before.st_ino == 0:
        pytest.skip("this file system has no file ids")
    other = path.with_name("otro.tmp")
    other.write_bytes(path.read_bytes().replace(b"AAAA", b"BBBB"))
    os.utime(other, ns=(before.st_atime_ns, before.st_mtime_ns))
    os.replace(other, path)
    after = path.stat()
    assert (after.st_mtime_ns, after.st_size) == (before.st_mtime_ns, before.st_size)
    assert after.st_ino != before.st_ino
    [item] = RecordStore(tmp_path).load_all()
    assert item.record is not None and item.record.title == "BBBB"


def test_doctor_warns_about_a_cache_with_a_bad_signature(tmp_path: Path) -> None:
    from anchor.store.cache_header import read_key
    from anchor.store.doctor import run_doctor

    assert read_key(create=True) is not None  # este usuario ya tiene clave
    path = _proposed(tmp_path)
    _forge(tmp_path, path, key=b"k" * 32)
    report = run_doctor(tmp_path)
    codes = [finding.issue.code for finding in report.findings]
    assert "records-cache-rejected" in codes
    assert all(f.issue.severity.value == "warning" for f in report.findings if f.issue.code == "records-cache-rejected")
    assert "records-cache-rejected" not in [f.issue.code for f in run_doctor(tmp_path).findings]  # ya reescrita


def test_verifying_a_large_cache_is_cheap(tmp_path: Path) -> None:
    from anchor.store.cache_header import dump_signed, load_verified, read_key

    key = read_key(create=True)
    assert key is not None
    body = {"schema": record_store.CACHE_SCHEMA, "record_schema": "anchor.record/1",
            "entries": {f"r{i}": {"hash": "x" * 64, "text": "y" * 1300} for i in range(1500)}}
    path = tmp_path / "c"
    path.write_text(dump_signed(body, tmp_path, key), encoding="utf-8", newline="\n")
    assert path.stat().st_size > 2_000_000
    start = time.perf_counter()
    assert load_verified(path, tmp_path) is not None
    assert time.perf_counter() - start < 0.2  # en esta máquina, ~10 ms


@pytest.mark.real_key_location
def test_the_key_lives_in_the_per_user_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from anchor.store import cache_header

    monkeypatch.delenv("ANCHOR_CACHE_KEY_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    expected = tmp_path / ("local" if sys.platform == "win32" else "xdg") / "anchor" / "cache-key"
    assert cache_header.key_path() == expected


def test_the_suite_never_uses_the_real_key(tmp_path: Path) -> None:
    from anchor.store import cache_header

    override = os.environ.get("ANCHOR_CACHE_KEY_DIR", "")
    assert os.path.isabs(override)
    assert cache_header.key_path() == Path(override) / "cache-key"


def test_a_relative_override_is_ignored(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from anchor.store import cache_header

    monkeypatch.setenv("ANCHOR_CACHE_KEY_DIR", "relativa")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert cache_header.key_path() == tmp_path / "anchor" / "cache-key"


# --- F2: una edición en su sitio con la fecha restaurada ----------------------------


def test_an_in_place_same_size_edit_with_restored_dates_is_seen(tmp_path: Path) -> None:
    """Mismo archivo (mismo ino), mismo tamaño, fecha restaurada con utime: en
    Windows la firma no cambia (ctime es 0). El contenido se comprueba con su
    hash, así que se ve el cambio, también desde la caché en memoria."""
    init_project(tmp_path)
    path = RecordStore(tmp_path).save(make_record(n=1, title="AAAA"))
    _age(path)
    memo: dict = {}
    with record_store.memory_cache(memo):
        RecordStore(tmp_path).load_all()
    RecordStore(tmp_path).load_all()  # caché del disco escrita
    before = path.stat()
    with open(path, "r+b") as file:  # en su sitio: mismo ino
        data = file.read()
        file.seek(0)
        file.write(data.replace(b"AAAA", b"BBBB"))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert record_store.file_signature(path.stat())[:4] == record_store.file_signature(before)[:4]
    real = content_hash(read_record_text(path))
    [item] = RecordStore(tmp_path).load_all()
    assert item.record is not None and item.record.title == "BBBB" and item.content_hash == real
    with record_store.memory_cache(memo):
        [item] = RecordStore(tmp_path).load_all()
    assert item.record is not None and item.record.title == "BBBB" and item.content_hash == real
    [(_, cached)] = RecordStore(tmp_path).load_cached()
    assert cached is None or cached.content_hash == real


def test_the_content_check_helper_agrees_with_content_hash(tmp_path: Path) -> None:
    from anchor.store.cache_header import content_matches, file_digest

    path = _write(tmp_path / "a.md", "línea\r\nñ ⚓\n".encode())
    digest = content_hash(read_record_text(path))
    assert file_digest(path) == digest
    assert content_matches(path, {"hash": digest})
    assert not content_matches(path, {"hash": "sha256:" + "0" * 64})
    assert not content_matches(tmp_path / "no-existe.md", {"hash": digest})
    assert not content_matches(path, {"hash": 3}) and not content_matches(path, "x")


# --- N7: una cabecera rara nunca rompe nada -----------------------------------------


@pytest.mark.parametrize("data", [
    "anchor-cache hmac-sha256 é\n{}".encode(),
    b"anchor-cache hmac-sha256 \xff\xfe\n{}",
    b"anchor-cache hmac-sha256 " + b"\x00" * 64 + b"\n{}",
    b"",
    b"\x00\x01\x02\xff" * 100,
    b"anchor-cache hmac-sha256 ",
    b"anchor-cache hmac-sha256 " + b"a" * 64 + b"\n\xff\xfe",
])
def test_a_strange_cache_file_is_just_corrupt(tmp_path: Path, data: bytes) -> None:
    from anchor.store.cache_header import load_verified_reason, read_key

    _corpus(tmp_path)
    _age_all(tmp_path)
    assert read_key(create=True) is not None
    _write(_cache_file(tmp_path), data)
    assert load_verified_reason(_cache_file(tmp_path), tmp_path)[0] is None
    assert RecordStore(tmp_path).load_all() == _uncached(tmp_path)


def test_load_verified_survives_random_bytes(tmp_path: Path) -> None:
    import random

    from anchor.store.cache_header import SIGNATURE_PREFIX, verify_bytes, read_key

    assert read_key(create=True) is not None
    rng = random.Random(1234)
    hexdigits = b"0123456789abcdef"
    for i in range(5000):
        noise = rng.randbytes(rng.randrange(0, 200))
        if i % 3 == 1:
            noise = SIGNATURE_PREFIX + noise
        elif i % 3 == 2:  # firma con buena forma, cuerpo cualquiera
            noise = SIGNATURE_PREFIX + bytes(rng.choice(hexdigits) for _ in range(64)) + b"\n" + noise
        data, reason = verify_bytes(noise, tmp_path)
        assert data is None and reason in ("corrupt", "bad-signature")


# --- N9: una caché enorme no se lee ---------------------------------------------------


def test_an_oversized_cache_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from anchor.store import cache_header

    assert cache_header.MAX_CACHE_BYTES == 64 * 1024 * 1024
    _corpus(tmp_path)
    _age_all(tmp_path)
    RecordStore(tmp_path).load_all()
    size = _cache_file(tmp_path).stat().st_size
    monkeypatch.setattr(cache_header, "MAX_CACHE_BYTES", size - 1)
    reads: list[int] = []
    real_open = open

    def watch(file: object, *args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        if str(file) == str(_cache_file(tmp_path)) and "r" in str(args[0] if args else kwargs.get("mode", "r")):
            reads.append(1)
        return real_open(file, *args, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr("builtins.open", watch)
    assert cache_header.load_verified_reason(_cache_file(tmp_path), tmp_path) == (None, "too-large")
    assert reads == []
    monkeypatch.undo()
    assert RecordStore(tmp_path).load_all() == _uncached(tmp_path)
