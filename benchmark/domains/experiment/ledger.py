"""SQLite reservations, attempt histories, and spending limits."""

import json
import math
import os
import sqlite3
import threading
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from benchmark.storage import utc_now

TOKEN_UNIT = 1_000_000_000


def _units(dollars, *, round_up=True):
    value = Decimal(str(dollars))
    if not value.is_finite() or value < 0:
        raise ValueError('Expected a finite nonnegative dollar amount')
    rounding = math.ceil if round_up else math.floor
    return rounding(value * TOKEN_UNIT)


def _process_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _is_transient(status):
    return status is None or status in {100, 401, 402, 408, 429} or (
        isinstance(status, int) and status >= 500
    )


def _response_status(status, raw):
    error = raw.get('error')
    code = error.get('code') if isinstance(error, dict) else None
    return code if status == 200 and isinstance(code, int) else status


def _is_finished(record):
    if not record:
        return False
    if record.get('status') == 'completed':
        return True
    status = _response_status(record.get('status_code'), record.get('raw_response') or {})
    return record.get('status') == 'missing' and not _is_transient(status)


class Ledger:
    """Record every attempt before dispatch and recycle only known unused funds."""

    def __init__(self, path, limit, *, enforce_limit=True, previous_limit=None, allow_budget_change=False):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.limit = _units(limit, round_up=False)
        self.enforce_limit = enforce_limit
        self.write_lock = threading.Lock()
        with closing(self._connect()) as db, db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS attempts (
                    request_key TEXT NOT NULL, number INTEGER NOT NULL, cost INTEGER NOT NULL,
                    status TEXT NOT NULL, owner INTEGER NOT NULL, started_at TEXT NOT NULL,
                    record TEXT, PRIMARY KEY (request_key, number)
                );
                CREATE TABLE IF NOT EXISTS account_reconciliations (
                    id INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL,
                    account_usage INTEGER NOT NULL, credit INTEGER NOT NULL,
                    attempt_count INTEGER NOT NULL
                );
            ''')
            db.execute('INSERT OR IGNORE INTO settings VALUES (?, ?)', ('limit', self.limit))
            if previous_limit is not None:
                prior = _units(previous_limit)
                if prior >= self.limit:
                    raise ValueError('The previous spending limit must be lower')
                db.execute("UPDATE settings SET value=? WHERE name='limit' AND value=?",
                           (self.limit, prior))
            if allow_budget_change:
                db.execute("UPDATE settings SET value=? WHERE name='limit'", (self.limit,))
            if db.execute("SELECT value FROM settings WHERE name='limit'").fetchone()[0] != self.limit:
                raise ValueError('This ledger has a different frozen spending limit')

    def _connect(self):
        return sqlite3.connect(self.path, timeout=30)

    @staticmethod
    def _credit(db):
        row = db.execute('SELECT credit FROM account_reconciliations ORDER BY id DESC LIMIT 1').fetchone()
        return row[0] if row else 0

    def budget(self):
        with closing(self._connect()) as db:
            rows = db.execute('SELECT status, sum(cost) FROM attempts GROUP BY status').fetchall()
            credit = self._credit(db)
        total = sum(amount for _, amount in rows) - credit
        by_status = {status: amount / TOKEN_UNIT for status, amount in rows}
        if credit:
            by_status['account_reconciliation_credit'] = -credit / TOKEN_UNIT
        return {'limit': self.limit / TOKEN_UNIT, 'reserved_or_spent': total / TOKEN_UNIT,
                'remaining': (self.limit - total) / TOKEN_UNIT,
                'by_status': by_status}

    def reconcile_account_usage(self, usage):
        """Bound historical uncertainty by total key usage while all requests are idle."""
        account_usage = _units(usage)
        with self.write_lock, closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT 1 FROM attempts WHERE status='pending' LIMIT 1").fetchone():
                raise ValueError('Drain pending requests before reconciling account usage')
            total, count = db.execute('SELECT coalesce(sum(cost), 0), count(*) FROM attempts').fetchone()
            confirmed = 0
            for cost, raw in db.execute('SELECT cost, record FROM attempts WHERE record IS NOT NULL'):
                record = json.loads(raw)
                if record.get('status') == 'completed' or record.get('usage', {}).get('cost') is not None:
                    confirmed += cost
            credit = max(0, total - max(account_usage, confirmed))
            db.execute('INSERT INTO account_reconciliations VALUES (NULL, ?, ?, ?, ?)',
                       (utc_now(), account_usage, credit, count))
        return self.budget()

    def latest(self, key):
        with closing(self._connect()) as db:
            row = db.execute('''SELECT record FROM attempts WHERE request_key=? AND record IS NOT NULL
                                ORDER BY number DESC LIMIT 1''', (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def reserve(self, key, upper, pending=None):
        with self.write_lock, closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('''SELECT number, status, owner, record FROM attempts WHERE request_key=?
                                ORDER BY number DESC LIMIT 1''', (key,)).fetchone()
            number = 1
            if row:
                number, status, owner, raw = row
                if status == 'pending' and _process_alive(owner):
                    return None, 'in_flight'
                if status == 'pending':
                    db.execute('UPDATE attempts SET status=? WHERE request_key=? AND number=?',
                               ('uncertain', key, number))
                if _is_finished(json.loads(raw) if raw else None):
                    return None, 'already_finished'
                number += 1
            if self.enforce_limit:
                used = db.execute('SELECT coalesce(sum(cost), 0) FROM attempts').fetchone()[0] - self._credit(db)
                if used + upper > self.limit:
                    return None, 'budget_limit'
            db.execute('INSERT INTO attempts VALUES (?, ?, ?, ?, ?, ?, ?)',
                       (key, number, upper, 'pending', os.getpid(), utc_now(),
                        json.dumps(pending, ensure_ascii=False) if pending else None))
            return number, None

    def settle(self, key, number, settled_cost, status, record):
        with self.write_lock, closing(self._connect()) as db, db:
            db.execute('UPDATE attempts SET cost=?, status=?, record=? WHERE request_key=? AND number=?',
                       (settled_cost, status, json.dumps(record, ensure_ascii=False), key, number))

    def records(self, keys):
        with closing(self._connect()) as db:
            rows = db.execute('''SELECT request_key, record FROM attempts WHERE record IS NOT NULL
                                 ORDER BY request_key, number''')
            latest = {key: raw for key, raw in rows if key in keys}
        return {key: json.loads(raw) for key, raw in latest.items()}
