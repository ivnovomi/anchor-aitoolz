"""Presentación en texto compartida por el CLI y el servidor MCP.

Vive aparte para que el servidor MCP no tenga que importar el CLI (antes
usaba una función privada suya).
"""

from anchor.domain.record import Record


def render_record(record: Record) -> str:
    """Vista legible de un registro, pensada para una terminal."""
    fields = [
        ("type", record.type),
        ("status", f"{record.status} / {record.verification}"),
        ("importance", f"{record.importance}/5"),
        ("confidence", f"{record.confidence:g}"),
        ("category", record.category or "-"),
        ("actor", record.provenance.actor),
        ("source", record.provenance.source or "-"),
        ("created", f"{record.created_at:%Y-%m-%d %H:%M %Z}"),
        ("updated", f"{record.updated_at:%Y-%m-%d %H:%M %Z}"),
        ("scope", ", ".join(record.scope) or "-"),
        ("links", ", ".join(f"{link.type} -> {link.target}" for link in record.links) or "-"),
    ]
    width = max(len(name) for name, _ in fields)
    lines = [str(record.id), record.title, ""]
    lines += [f"  {name.ljust(width)}  {value}" for name, value in fields]
    if record.body.strip():
        lines += ["", "-" * 60, record.body.rstrip()]
    return "\n".join(lines)
