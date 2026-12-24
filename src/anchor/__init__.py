""" ANCHOR: Infraestructura local para la continuidad de proyectos para agentes de IA. """


def __getattr__(name: str) -> str:
    # `__version__` se lee de los metadatos del paquete solo cuando se pide:
    # importar importlib.metadata cuesta milisegundos en cada arranque del CLI.
    if name == "__version__":
        from importlib.metadata import version

        return version("anchor-aitoolz")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
