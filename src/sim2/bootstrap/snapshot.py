"""Operation-scoped cache for authored and expanded package documents."""

from contextvars import ContextVar
from copy import deepcopy
from functools import wraps
from pathlib import Path


_documents = ContextVar("world_package_documents", default=None)


def package_snapshot(operation):
    @wraps(operation)
    def run(*args, **kwargs):
        if _documents.get() is not None:
            return operation(*args, **kwargs)
        token = _documents.set({})
        try:
            return operation(*args, **kwargs)
        finally:
            _documents.reset(token)
    return run


def package_document(reader):
    @wraps(reader)
    def read(root, name, *args):
        cache = _documents.get()
        if cache is None:
            return reader(root, name, *args)
        key = (reader, Path(root), name, repr(args))
        if key not in cache:
            cache[key] = reader(root, name, *args)
        return deepcopy(cache[key])
    return read


def package_bytes(root: Path, name: str, *, limit: int | None = None) -> bytes:
    path = root / name
    cache = _documents.get()
    key = (package_bytes, path)
    if cache is not None and key in cache:
        return cache[key]
    with path.open("rb") as file:
        data = file.read() if limit is None else file.read(limit)
    if cache is not None and (limit is None or len(data) < limit):
        cache[key] = data
    return data


def record_generated(root: Path, reference: str, path: tuple, collection: str, item_id: str) -> None:
    cache = _documents.get()
    if cache is not None:
        generated = cache.setdefault(("generated", root), {})
        filename, marker, section = reference.partition("#")
        generated.setdefault(f"{collection}/{item_id}", (filename, ((section,) if marker else ()) + path))


def generated_origins(root: Path) -> dict:
    cache = _documents.get()
    return (cache or {}).get(("generated", root), {})
