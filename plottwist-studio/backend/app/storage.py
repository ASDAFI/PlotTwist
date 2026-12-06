from contextlib import contextmanager
from pathlib import Path
import sqlite3

SCHEMA = '''
CREATE TABLE IF NOT EXISTS workspaces (
 id TEXT PRIMARY KEY, dataset_rel TEXT NOT NULL UNIQUE, responses_rel TEXT,
 mapping_json TEXT NOT NULL DEFAULT '{}', active_import_id TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces(id),
 relative_key TEXT NOT NULL, original_bytes BLOB NOT NULL, source_hash TEXT NOT NULL,
 image_hash TEXT NOT NULL, data_json TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
 modified INTEGER NOT NULL DEFAULT 0, deleted INTEGER NOT NULL DEFAULT 0,
 editor_json TEXT, image_edits_json TEXT NOT NULL DEFAULT '[]', updated_at TEXT NOT NULL,
 source_status TEXT NOT NULL DEFAULT 'paired',
 UNIQUE(workspace_id, relative_key)
);
CREATE TABLE IF NOT EXISTS history (
 id INTEGER PRIMARY KEY, item_id TEXT NOT NULL REFERENCES items(id),
 previous_data TEXT NOT NULL, previous_deleted INTEGER NOT NULL,
 previous_image_edits TEXT NOT NULL DEFAULT '[]', actor_json TEXT NOT NULL,
 version INTEGER NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces(id), kind TEXT NOT NULL,
 status TEXT NOT NULL, progress INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL DEFAULT 0,
 cancel_requested INTEGER NOT NULL DEFAULT 0, request_json TEXT NOT NULL,
 result_json TEXT, error TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS response_rows (
 id INTEGER PRIMARY KEY, import_id TEXT NOT NULL REFERENCES jobs(id), item_id TEXT REFERENCES items(id),
 filename TEXT NOT NULL, line_number INTEGER NOT NULL, model TEXT NOT NULL,
 match_status TEXT NOT NULL, parse_status TEXT NOT NULL,
 visible_output TEXT, answer TEXT, reasoning TEXT, raw_json TEXT, error TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_workspace ON items(workspace_id);
CREATE INDEX IF NOT EXISTS idx_history_item ON history(item_id, version);
CREATE INDEX IF NOT EXISTS idx_response_import_item ON response_rows(import_id, item_id);
CREATE INDEX IF NOT EXISTS idx_jobs_workspace ON jobs(workspace_id, created_at);
CREATE TABLE IF NOT EXISTS blind_sessions (
 token TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces(id),
 item_id TEXT NOT NULL REFERENCES items(id), clue_id TEXT NOT NULL,
 stimulus_revision TEXT NOT NULL, rater TEXT NOT NULL, clean_response TEXT,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clue_votes (
 id TEXT PRIMARY KEY, session_token TEXT NOT NULL UNIQUE REFERENCES blind_sessions(token),
 item_id TEXT NOT NULL REFERENCES items(id), clue_id TEXT NOT NULL,
 stimulus_revision TEXT NOT NULL, rater TEXT NOT NULL,
 clean_response TEXT NOT NULL, vote_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clue_adjudications (
 id TEXT PRIMARY KEY, item_id TEXT NOT NULL REFERENCES items(id), clue_id TEXT NOT NULL,
 stimulus_revision TEXT NOT NULL, decision_json TEXT NOT NULL, actor_json TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_clue_votes_item ON clue_votes(item_id, clue_id, stimulus_revision);
CREATE INDEX IF NOT EXISTS idx_clue_adjudications_item ON clue_adjudications(item_id, clue_id, stimulus_revision);
'''

class Store:
    def __init__(self, root: Path):
        self.path = root / 'workspace.sqlite'
        with self.connection() as db:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version > 3:
                raise RuntimeError('State was created by a newer PlotTwist version.')
            db.executescript(SCHEMA)
            item_columns = {row['name'] for row in db.execute('PRAGMA table_info(items)')}
            if 'image_edits_json' not in item_columns:
                db.execute("ALTER TABLE items ADD COLUMN image_edits_json TEXT NOT NULL DEFAULT '[]'")
            if 'source_status' not in item_columns:
                db.execute("ALTER TABLE items ADD COLUMN source_status TEXT NOT NULL DEFAULT 'paired'")
            if 'experiment_json' not in item_columns:
                db.execute("ALTER TABLE items ADD COLUMN experiment_json TEXT NOT NULL DEFAULT '{}'")
            history_columns = {row['name'] for row in db.execute('PRAGMA table_info(history)')}
            if 'previous_image_edits' not in history_columns:
                db.execute("ALTER TABLE history ADD COLUMN previous_image_edits TEXT NOT NULL DEFAULT '[]'")
            if 'previous_experiment' not in history_columns:
                db.execute("ALTER TABLE history ADD COLUMN previous_experiment TEXT NOT NULL DEFAULT '{}'")
            db.execute('PRAGMA user_version = 3')
            db.execute('PRAGMA optimize')

    @contextmanager
    def connection(self, *, immediate=False):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('PRAGMA synchronous=FULL')
        try:
            if immediate:
                db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
