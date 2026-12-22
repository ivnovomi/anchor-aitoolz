"""Pruebas de humo: el paquete se instala, se importa y el CLI responde."""

import anchor
from anchor.interfaces.cli import main

def test_version_matches_package_metadata() -> None:
    assert anchor.__version__ == "0.1.0"

def test_cli_prints_version(capsys) -> None:
    exit_code = main(["--version"])

    assert exit_code == 0
    assert capsys.readouterr().out == "anchor 0.1.0\n"

def test_cli_rejects_unknown_args(capsys) -> None:
    exit_code = main(["foo"])

    assert exit_code == 2
    assert "usage:" in capsys.readouterr().err