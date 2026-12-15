"""Request-local retention policy. Guest photos and extracted text stay in RAM."""
from contextvars import ContextVar
from contextlib import contextmanager

_persistent=ContextVar('eyes_persistent_user_data',default=True)


@contextmanager
def retention_scope(persistent):
    token=_persistent.set(bool(persistent))
    try:yield
    finally:_persistent.reset(token)


def write_cache(path,text):
    if not _persistent.get():return False
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(text,encoding='utf-8')
    return True
