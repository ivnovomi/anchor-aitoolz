"""Configuración común de las pruebas."""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _cache_key_in_tmp(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory,
                      monkeypatch: pytest.MonkeyPatch) -> Path | None:
    """La clave de la caché de registros va a una carpeta temporal por prueba
    (también para los subprocesos, que heredan el entorno): las pruebas no
    crean ni usan la clave de verdad del usuario. Con la marca
    `real_key_location`, no se toca nada."""
    if request.node.get_closest_marker("real_key_location"):
        return None
    from anchor.store import cache_header

    folder = tmp_path_factory.mktemp("cache-key")
    monkeypatch.setenv("ANCHOR_CACHE_KEY_DIR", str(folder))
    monkeypatch.setattr(cache_header, "_keys", {})
    return folder
