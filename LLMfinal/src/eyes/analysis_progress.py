"""Bounded, in-memory analysis status. No images, profiles or disk persistence."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
import threading
import time
import uuid

MESSAGES = {
    'preparing': '사진을 분석할 수 있도록 준비하고 있어요.',
    'ocr': '사진의 글자를 읽고 있어요.',
    'catalog': '읽은 상품명과 용량으로 상품 DB를 찾고 있어요.',
    'detail': '작은 글자와 표시사항을 확대해서 확인하고 있어요.',
    'waiting': '다른 분석이 끝나기를 기다리고 있어요.',
    'cache': '저장된 분석과 사진의 근거를 확인하고 있어요.',
    'model': 'AI가 상품 표시정보를 분석하고 있어요.',
    'evidence': '인식한 성분과 알레르기 표시의 근거를 대조하고 있어요.',
    'personalizing': '등록한 확인 항목에 맞춰 안내를 정리하고 있어요.',
    'complete': '분석을 마쳤어요.',
    'failed': '분석을 완료하지 못했어요.',
}
_reporter = ContextVar('eyes_analysis_progress', default=None)


def emit(phase):
    reporter = _reporter.get()
    if reporter is not None:
        reporter(phase)


@contextmanager
def tracking(reporter):
    token = _reporter.set(reporter)
    try:
        yield
    finally:
        _reporter.reset(token)


class RequestConflict(ValueError):
    pass


class CapacityError(RuntimeError):
    pass


class ProgressStore:
    def __init__(self, *, ttl=600, capacity=64, clock=time.monotonic):
        self.ttl, self.capacity, self.clock = ttl, capacity, clock
        self._rows = {}
        self._lock = threading.Lock()

    def _prune(self):
        now = self.clock()
        for key in list(self._rows):
            row = self._rows[key]
            if row['state'] != 'running' and now-row['finished_at'] >= self.ttl:
                del self._rows[key]

    def begin(self, key, owner, fingerprint):
        """Return a private lease once; duplicates never run another analysis."""
        with self._lock:
            self._prune()
            row = self._rows.get(key)
            if row is not None:
                if row['owner'] != owner:
                    raise KeyError(key)
                if row['fingerprint'] != fingerprint:
                    raise RequestConflict('이 요청 번호는 다른 사진이나 확인 항목에 사용됐습니다.')
                return None
            if len(self._rows) >= self.capacity:
                finished = [k for k,r in self._rows.items() if r['state'] != 'running']
                if not finished:
                    raise CapacityError('진행 중인 분석이 많아요. 잠시 후 다시 시도해 주세요.')
                del self._rows[finished[0]]
            lease=uuid.uuid4().hex
            self._rows[key] = {'owner':owner, 'fingerprint':fingerprint, 'lease':lease, 'started_at':self.clock(),
                               'state':'running', 'phase':'preparing'}
            return lease

    def update(self, key, lease, phase):
        if phase not in MESSAGES:
            raise ValueError('Unknown analysis phase')
        with self._lock:
            row = self._rows.get(key)
            if row and row['lease']==lease and row['state'] == 'running':
                row['phase'] = phase

    def finish(self, key, lease, *, result=None, error=None, status_code=None):
        with self._lock:
            row = self._rows.get(key)
            if not row or row['lease']!=lease or row['state'] != 'running':
                return
            row.update(state='failed' if error is not None else 'complete',
                       phase='failed' if error is not None else 'complete', finished_at=self.clock())
            if error is not None:
                row.update(error=error, status_code=status_code)
            else:
                row['result'] = deepcopy(result)

    def get(self, key, owner):
        with self._lock:
            self._prune()
            row = self._rows.get(key)
            if row is None or row['owner'] != owner:
                raise KeyError(key)
            result = {'state':row['state'], 'phase':row['phase'], 'message':MESSAGES[row['phase']],
                      'elapsed_seconds':round((row.get('finished_at',self.clock())-row['started_at']),1)}
            for name in ['result','error','status_code']:
                if name in row:
                    result[name] = deepcopy(row[name])
            return result

    def forget_owner(self, owner):
        with self._lock:
            for key in [k for k,r in self._rows.items() if r['owner'] == owner]:
                del self._rows[key]
