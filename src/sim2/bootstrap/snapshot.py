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


@package_document
def package_bytes(root: Path, name: str) -> bytes:
    return (root / name).read_bytes()
