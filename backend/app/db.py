from __future__ import annotations

import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / 'mobilya_planlama.db'


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        '''
        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_file TEXT NOT NULL,
            source_sheet TEXT NOT NULL,
            plan_month TEXT,
            plan_date TEXT NOT NULL,
            day_name TEXT,
            siparis_no TEXT,
            sira_no TEXT,
            urun_adi TEXT,
            adet REAL DEFAULT 0,
            kp REAL DEFAULT 0,
            durum TEXT DEFAULT 'BEKLİYOR',
            status_changed_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        '''
    )
    cur.execute(
        'CREATE INDEX IF NOT EXISTS idx_jobs_plan_date ON jobs(plan_date)'
    )
    cur.execute(
        'CREATE INDEX IF NOT EXISTS idx_jobs_durum ON jobs(durum)'
    )
    cur.execute(
        '''
        CREATE TABLE IF NOT EXISTS status_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id INTEGER NOT NULL,
            old_status TEXT,
            new_status TEXT NOT NULL,
            changed_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(job_id) REFERENCES jobs(id)
        )
        '''
    )
    conn.commit()
    conn.close()
