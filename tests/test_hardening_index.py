"""Endurecimiento del índice SQLite: varios procesos a la vez y bloqueos."""

import sqlite3
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from anchor.index.sqlite_index import RecordIndex
from anchor.store.project import init_project
from anchor.store.record_store import RecordStore

from helpers import make_record

# Cada proceso avisa de que está listo y espera a que exista el archivo de
# salida, para empezar todos a la vez (arrancar Python tarda más que la
# carrera que se quiere provocar).
_SYNC = """
    import sys, time
    from pathlib import Path
    from anchor.index.sqlite_index import RecordIndex
    go = Path(sys.argv[2])
    print("ready", flush=True)
    while not go.exists():
        time.sleep(0.001)
    RecordIndex(Path(sys.argv[1])).sync()
"""


def _project(root: Path, count: int, start: int = 0) -> None:
    store = RecordStore(root)
    for n in range(start, start + count):
        store.save(make_record(n=n, title=f"Regla {n} del almacén", body="texto " * 30))


def _sync_in_parallel(root: Path, processes: int = 6) -> None:
    go = root / "go"
    running = [
        subprocess.Popen([sys.executable, "-c", textwrap.dedent(_SYNC), str(root), str(go)],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for _ in range(processes)
    ]
    for process in running:
        assert process.stdout is not None and process.stdout.readline().strip() == "ready"
    go.write_text("")
    failures = []
    for process in running:
        _, err = process.communicate(timeout=120)
        if process.returncode != 0:
            failures.append(err.strip().splitlines()[-1])
    assert failures == []


def _indexed(root: Path) -> int:
    with sqlite3.connect(RecordIndex(root).path) as db:
        return db.execute("SELECT count(*) FROM records").fetchone()[0]


@pytest.mark.slow
def test_cold_index_synced_by_six_processes(tmp_path: Path) -> None:
    # Con muchos registros cada proceso tiene el índice abierto más tiempo:
    # así aparecía el PermissionError al sustituir un índice en uso. 600 es
    # lo mínimo con lo que fallaba 3 de 3 veces antes del arreglo.
    init_project(tmp_path)
    _project(tmp_path, 600)
    _sync_in_parallel(tmp_path)
    assert RecordIndex(tmp_path).status().fresh
    assert _indexed(tmp_path) == 600


@pytest.mark.slow
def test_warm_index_with_new_files_synced_by_six_processes(tmp_path: Path) -> None:
    init_project(tmp_path)
    _project(tmp_path, 10)
    RecordIndex(tmp_path).sync()
    _project(tmp_path, 40, start=10)
    _sync_in_parallel(tmp_path)
    assert RecordIndex(tmp_path).status().fresh
    assert _indexed(tmp_path) == 50


def test_a_locked_index_is_not_mistaken_for_a_broken_one(tmp_path: Path) -> None:
    init_project(tmp_path)
    _project(tmp_path, 3)
    index = RecordIndex(tmp_path)
    index.sync()
    holder = sqlite3.connect(index.path, isolation_level=None)
    holder.execute("INSERT INTO meta VALUES ('sentinel', 'kept')")
    holder.execute("BEGIN EXCLUSIVE")
    try:
        index.busy_timeout = 0.2
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            index.sync()
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    # El archivo es el mismo: no se borró ni se recreó.
    with sqlite3.connect(index.path) as db:
        assert db.execute("SELECT value FROM meta WHERE key = 'sentinel'").fetchone() == ("kept",)
    assert index.sync().changed == 0


def test_rebuild_replaces_the_file_and_leaves_no_temporaries(tmp_path: Path) -> None:
    init_project(tmp_path)
    _project(tmp_path, 5)
    index = RecordIndex(tmp_path)
    index.sync()
    report = index.rebuild()
    assert report.rebuilt and report.added == 5
    assert index.status().fresh
    leftovers = [p.name for p in index.path.parent.iterdir() if p.name != index.path.name]
    assert leftovers == []


def test_corrupt_index_is_rebuilt(tmp_path: Path) -> None:
    init_project(tmp_path)
    _project(tmp_path, 2)
    index = RecordIndex(tmp_path)
    index.path.parent.mkdir(parents=True, exist_ok=True)
    index.path.write_bytes(b"not a database at all" * 100)
    assert index.sync().rebuilt
    assert _indexed(tmp_path) == 2


# --- QA cycle 1: N4 rebuild con búsquedas y sync a la vez -------------------------

_BUSY = """
    import sys, time
    from pathlib import Path
    from anchor.index.sqlite_index import RecordIndex
    root, stop = Path(sys.argv[1]), Path(sys.argv[2])
    index = RecordIndex(root)
    ready = False
    while not stop.exists():
        index.sync()
        index.search("regla almacén")
        if not ready:
            print("ready", flush=True)
            ready = True
"""


@pytest.mark.slow
def test_rebuild_survives_concurrent_search_and_sync(tmp_path: Path) -> None:
    init_project(tmp_path)
    _project(tmp_path, 60)
    RecordIndex(tmp_path).sync()
    stop = tmp_path / "stop"
    busy = [subprocess.Popen([sys.executable, "-c", textwrap.dedent(_BUSY), str(tmp_path), str(stop)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(3)]
    try:
        for process in busy:  # que estén en marcha
            assert process.stdout is not None and process.stdout.readline().strip() == "ready"
        reports = [RecordIndex(tmp_path).rebuild() for _ in range(3)]
    finally:
        stop.write_text("")
        errors = [p.communicate(timeout=60)[1] for p in busy]
    assert [p.returncode for p in busy] == [0, 0, 0], errors
    assert all(r.rebuilt and r.added == 60 for r in reports)
    assert RecordIndex(tmp_path).status().fresh and _indexed(tmp_path) == 60
