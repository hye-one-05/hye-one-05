"""Historical cost estimates and a capped user-confirmed Free-tier ledger."""
from contextlib import contextmanager, closing
from datetime import datetime, timezone
import math
import sqlite3
import uuid

from .config import LOCAL,FREE_DAILY_CALL_LIMIT


class BudgetError(RuntimeError):
    pass


@contextmanager
def database():
    LOCAL.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(LOCAL / 'api_budget.sqlite', timeout=15)) as db:
        db.execute('CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, at TEXT, state TEXT, reserved REAL, estimate REAL, input_tokens INTEGER, output_tokens INTEGER)')
        # Earlier smoke runner had one successful generation; include it once.
        db.execute('INSERT OR IGNORE INTO requests VALUES (?,?,?,?,?,?,?)',
                   ('legacy-smoke-20261120', '2026-11-20', 'complete', 0, 2, 1477, 236))
        db.commit()
        yield db


def reserve(free: bool = False) -> str:
    with database() as db:
        db.execute('BEGIN IMMEDIATE')
        at=datetime.now(timezone.utc).isoformat()
        if free:
            count=db.execute("SELECT COUNT(*) FROM requests WHERE id LIKE 'free:%' AND at LIKE ?",(at[:10]+'%',)).fetchone()[0]
            if count>=FREE_DAILY_CALL_LIMIT:raise BudgetError('앱의 하루 무료 호출 상한에 도달했습니다. 유료 전환 없이 중지했어요. 저장된 예시를 이용해 주세요.')
        else:
            used = db.execute('SELECT COALESCE(SUM(reserved + estimate),0) FROM requests').fetchone()[0]
            if used + 100 > 8000:
                raise BudgetError('로컬 API 예산 한도에 도달했습니다. 실제 사용액을 확인해 주세요.')
        ticket = ('free:' if free else '')+uuid.uuid4().hex
        db.execute('INSERT INTO requests VALUES (?,?,?,?,?,?,?)',
                   (ticket, at, 'free_pending' if free else 'pending', 0 if free else 100, 0, 0, 0))
        db.commit()
        return ticket


def settle(ticket: str, usage: dict | None, rejected: bool = False):
    if ticket.startswith('free:'):
        incoming=int((usage or {}).get('promptTokenCount',0));outgoing=int((usage or {}).get('candidatesTokenCount',0))+int((usage or {}).get('thoughtsTokenCount',0))
        state='free_complete' if usage is not None else 'free_rejected' if rejected else 'free_uncertain'
        values=(state,0,0,incoming,outgoing,ticket)
    elif usage is not None:
        incoming = int(usage.get('promptTokenCount', 0))
        outgoing = int(usage.get('candidatesTokenCount', 0)) + int(usage.get('thoughtsTokenCount', 0))
        usd = (incoming * .25 + outgoing * 1.50) / 1_000_000
        # 2,000 KRW/USD plus 10% margin is a planning assumption, not an FX quote.
        estimate = max(1, math.ceil(usd * 2200))
        values = ('complete', 0, estimate, incoming, outgoing, ticket)
    elif rejected:
        values = ('rejected', 0, 0, 0, 0, ticket)
    else:
        values = ('uncertain', 100, 0, 0, 0, ticket)
    with database() as db:
        db.execute('UPDATE requests SET state=?,reserved=?,estimate=?,input_tokens=?,output_tokens=? WHERE id=?', values)
        db.commit()


def summary() -> dict:
    with database() as db:
        estimate, reserved, count = db.execute('SELECT COALESCE(SUM(estimate),0), COALESCE(SUM(reserved),0), COUNT(*) FROM requests').fetchone()
        free_count=db.execute("SELECT COUNT(*) FROM requests WHERE id LIKE 'free:%'").fetchone()[0]
        free_today=db.execute("SELECT COUNT(*) FROM requests WHERE id LIKE 'free:%' AND at LIKE ?",(datetime.now(timezone.utc).date().isoformat()+'%',)).fetchone()[0]
    return {'estimated_krw': estimate, 'reserved_krw': reserved, 'generation_attempts': count,
            'stop_krw': 8000, 'user_budget_krw': 10000, 'alert': estimate + reserved >= 6000,
            'free_generation_attempts':free_count,'free_calls_today_utc':free_today,'free_daily_call_limit':FREE_DAILY_CALL_LIMIT,
            'note': '기존 금액은 보수적 추정 기록이며 실제 청구액이 아닙니다. 사용자 확인 Free 모드의 새 호출은 별도 0원 기록입니다.'}

