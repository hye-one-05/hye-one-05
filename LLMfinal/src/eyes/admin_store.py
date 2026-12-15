"""Catalog availability and anonymous operating totals; no photos or profiles."""
from contextlib import contextmanager,closing
from datetime import datetime,timezone,timedelta
import sqlite3
from .config import LOCAL


@contextmanager
def database():
    LOCAL.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(LOCAL/'service_admin.sqlite',timeout=15)) as db:
        db.row_factory=sqlite3.Row
        db.execute('CREATE TABLE IF NOT EXISTS product_controls (product_id TEXT PRIMARY KEY,disabled INTEGER NOT NULL DEFAULT 0,note TEXT NOT NULL DEFAULT \'\')')
        db.execute('CREATE TABLE IF NOT EXISTS analysis_totals (day TEXT NOT NULL,status TEXT NOT NULL,source TEXT NOT NULL,count INTEGER NOT NULL,total_seconds REAL NOT NULL,PRIMARY KEY(day,status,source))')
        yield db;db.commit()


def product_controls():
    with database() as db:return {x['product_id']:dict(x) for x in db.execute('SELECT * FROM product_controls')}


def set_product(product_id,disabled,note):
    with database() as db:db.execute('INSERT OR REPLACE INTO product_controls VALUES (?,?,?)',(product_id,int(disabled),note.strip()))


def record_analysis(status,source,seconds):
    # Only totals: no account/session/request IDs, product, allergy, photo or text.
    day=datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=9))).date().isoformat()
    with database() as db:
        db.execute('INSERT INTO analysis_totals VALUES (?,?,?,1,?) ON CONFLICT(day,status,source) DO UPDATE SET count=count+1,total_seconds=total_seconds+excluded.total_seconds',(day,status,source,max(0,seconds)))


def totals():
    with database() as db:return [dict(x) for x in db.execute('SELECT day,status,source,count,ROUND(total_seconds/count,2) AS average_seconds FROM analysis_totals ORDER BY day DESC,status,source LIMIT 200')]
