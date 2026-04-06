from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .db import get_connection, init_db
from .excel_parser import parse_workbook

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_EXCEL = BASE_DIR / "data" / "MOBİLYA CİLA PLANI.xlsx"

app = FastAPI(
    title="Mobilya Planlama API",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class StatusUpdate(BaseModel):
    durum: str


VALID_STATUSES = {"BEKLİYOR", "BAŞLANDI", "BİTTİ"}


def bulk_insert_jobs(job_rows: list[dict], source_file_name: str, clear_existing: bool = True) -> int:
    conn = get_connection()
    cur = conn.cursor()

    if clear_existing:
        cur.execute("DELETE FROM jobs WHERE source_file = ?", (source_file_name,))

    cur.executemany(
        """
        INSERT INTO jobs (
            source_file,
            source_sheet,
            plan_month,
            plan_date,
            day_name,
            siparis_no,
            sira_no,
            urun_adi,
            adet,
            kp,
            durum
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                row.get("source_file"),
                row.get("source_sheet"),
                row.get("plan_month"),
                row.get("plan_date"),
                row.get("day_name"),
                row.get("siparis_no"),
                row.get("sira_no"),
                row.get("urun_adi"),
                row.get("adet"),
                row.get("kp"),
                row.get("durum", "BEKLİYOR"),
            )
            for row in job_rows
        ],
    )

    conn.commit()
    count = cur.rowcount
    conn.close()
    return count


@app.on_event("startup")
def startup() -> None:
    init_db()


@app.get("/")
def root() -> dict:
    return {"message": "Mobilya Planlama API çalışıyor"}


@app.get("/test")
def test() -> dict:
    return {"status": "ok"}


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "time": datetime.utcnow().isoformat()}


@app.post("/api/import-default-excel")
def import_default_excel() -> dict:
    if not DEFAULT_EXCEL.exists():
        raise HTTPException(status_code=404, detail="Varsayılan Excel bulunamadı")

    rows = parse_workbook(DEFAULT_EXCEL)
    inserted = bulk_insert_jobs(rows, DEFAULT_EXCEL.name, clear_existing=True)

    return {
        "message": "Varsayılan Excel içeri aktarıldı",
        "inserted_rows": inserted,
        "file_name": DEFAULT_EXCEL.name,
    }


@app.post("/api/import-excel")
async def import_excel(file: UploadFile = File(...)) -> dict:
    target_dir = BASE_DIR / "data"
    target_dir.mkdir(parents=True, exist_ok=True)

    file_path = target_dir / file.filename
    content = await file.read()
    file_path.write_bytes(content)

    rows = parse_workbook(file_path)
    inserted = bulk_insert_jobs(rows, file.filename, clear_existing=True)

    return {
        "message": "Excel içeri aktarıldı",
        "inserted_rows": inserted,
        "file_name": file.filename,
    }


@app.get("/api/jobs")
def get_jobs(
    durum: Optional[str] = None,
    plan_month: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = Query(default=500, le=5000),
) -> dict:
    conn = get_connection()
    cur = conn.cursor()

    where = []
    params: list = []

    if durum:
        where.append("durum = ?")
        params.append(durum)
    if plan_month:
        where.append("plan_month = ?")
        params.append(plan_month)
    if date_from:
        where.append("plan_date >= ?")
        params.append(date_from)
    if date_to:
        where.append("plan_date <= ?")
        params.append(date_to)
    if search:
        where.append("(siparis_no LIKE ? OR urun_adi LIKE ?)")
        like = f"%{search}%"
        params.extend([like, like])

    sql = "SELECT * FROM jobs"
    if where:
        sql += " WHERE " + " AND ".join(where)

    sql += " ORDER BY plan_date, id LIMIT ?"
    params.append(limit)

    rows = [dict(r) for r in cur.execute(sql, params).fetchall()]
    conn.close()

    return {"items": rows, "count": len(rows)}


@app.patch("/api/jobs/{job_id}/status")
def update_job_status(job_id: int, payload: StatusUpdate) -> dict:
    new_status = payload.durum.upper()

    if new_status not in VALID_STATUSES:
        raise HTTPException(status_code=400, detail="Geçersiz durum")

    conn = get_connection()
    cur = conn.cursor()

    row = cur.execute("SELECT id, durum FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        conn.close()
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı")

    old_status = row["durum"]

    cur.execute(
        """
        UPDATE jobs
        SET durum = ?, status_changed_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (new_status, job_id),
    )

    cur.execute(
        "INSERT INTO status_logs (job_id, old_status, new_status) VALUES (?, ?, ?)",
        (job_id, old_status, new_status),
    )

    conn.commit()
    conn.close()

    return {
        "message": "Durum güncellendi",
        "job_id": job_id,
        "old_status": old_status,
        "new_status": new_status,
    }


@app.get("/api/summary")
def get_summary() -> dict:
    conn = get_connection()
    cur = conn.cursor()

    totals = cur.execute(
        """
        SELECT
            COUNT(*) AS total_rows,
            COALESCE(SUM(adet), 0) AS total_adet,
            COALESCE(SUM(kp), 0) AS total_kp,
            COALESCE(SUM(CASE WHEN durum = 'BİTTİ' THEN kp ELSE 0 END), 0) AS done_kp,
            COALESCE(SUM(CASE WHEN durum = 'BAŞLANDI' THEN kp ELSE 0 END), 0) AS started_kp,
            COALESCE(SUM(CASE WHEN durum = 'BEKLİYOR' THEN kp ELSE 0 END), 0) AS waiting_kp,
            COALESCE(SUM(CASE WHEN durum = 'BİTTİ' THEN adet ELSE 0 END), 0) AS done_adet
        FROM jobs
        """
    ).fetchone()

    monthly_capacity_low = 350
    monthly_capacity_high = 400
    total_kp = totals["total_kp"]

    by_status = [dict(r) for r in cur.execute(
        "SELECT durum, COUNT(*) AS satir_sayisi, SUM(kp) AS toplam_kp FROM jobs GROUP BY durum"
    ).fetchall()]

    by_day = [dict(r) for r in cur.execute(
        """
        SELECT
            plan_date,
            SUM(kp) AS toplam_kp,
            SUM(CASE WHEN durum = 'BİTTİ' THEN kp ELSE 0 END) AS gerceklesen_kp
        FROM jobs
        GROUP BY plan_date
        ORDER BY plan_date
        """
    ).fetchall()]

    by_order = [dict(r) for r in cur.execute(
        """
        SELECT siparis_no, SUM(kp) AS toplam_kp, COUNT(*) AS satir_sayisi
        FROM jobs
        GROUP BY siparis_no
        ORDER BY toplam_kp DESC
        LIMIT 10
        """
    ).fetchall()]

    by_product = [dict(r) for r in cur.execute(
        """
        SELECT urun_adi, SUM(kp) AS toplam_kp, COUNT(*) AS satir_sayisi
        FROM jobs
        GROUP BY urun_adi
        ORDER BY toplam_kp DESC
        LIMIT 10
        """
    ).fetchall()]

    conn.close()

    return {
        "totals": dict(totals),
        "capacity": {
            "monthly_capacity_low": monthly_capacity_low,
            "monthly_capacity_high": monthly_capacity_high,
            "occupancy_vs_350": round((total_kp / monthly_capacity_low) * 100, 2) if monthly_capacity_low else 0,
            "occupancy_vs_400": round((total_kp / monthly_capacity_high) * 100, 2) if monthly_capacity_high else 0,
            "overflow_days_vs_350": round(max(total_kp - monthly_capacity_low, 0) / (monthly_capacity_low / 22), 2),
            "overflow_days_vs_400": round(max(total_kp - monthly_capacity_high, 0) / (monthly_capacity_high / 22), 2),
        },
        "by_status": by_status,
        "by_day": by_day,
        "top_orders": by_order,
        "top_products": by_product,
    }


@app.get("/api/bottlenecks")
def get_bottlenecks() -> dict:
    conn = get_connection()
    cur = conn.cursor()

    heavy_days = [dict(r) for r in cur.execute(
        """
        SELECT plan_date, SUM(kp) AS daily_kp
        FROM jobs
        GROUP BY plan_date
        HAVING daily_kp > 18.2
        ORDER BY daily_kp DESC
        """
    ).fetchall()]

    waiting_heavy = [dict(r) for r in cur.execute(
        """
        SELECT siparis_no, urun_adi, plan_date, kp, adet, durum
        FROM jobs
        WHERE durum != 'BİTTİ'
        ORDER BY kp DESC, plan_date ASC
        LIMIT 20
        """
    ).fetchall()]

    conn.close()

    return {
        "heavy_days": heavy_days,
        "waiting_heavy_jobs": waiting_heavy,
    }
