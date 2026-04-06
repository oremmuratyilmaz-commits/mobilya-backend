from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Iterable
import re

import openpyxl

VALID_STATUSES = {'BEKLİYOR', 'BAŞLANDI', 'BİTTİ'}
BLOCK_WIDTH = 6
SECTION_HEIGHT = 17
DATA_ROWS = 14
DATE_ROW_OFFSET = 0
HEADER_ROW_OFFSET = 1
FIRST_DATA_ROW_OFFSET = 2


@dataclass
class JobRow:
    source_file: str
    source_sheet: str
    plan_month: str
    plan_date: str
    day_name: str
    siparis_no: str | None
    sira_no: str | None
    urun_adi: str | None
    adet: float
    kp: float
    durum: str


def _sheet_plan_month(sheet_name: str) -> str:
    match = re.search(r'(\d{2}\.\d{2}.*)$', sheet_name)
    return match.group(1) if match else sheet_name


def _safe_float(value: object) -> float:
    if value is None or value == '':
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    value = str(value).replace(',', '.').strip()
    try:
        return float(value)
    except ValueError:
        return 0.0


def _safe_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def parse_workbook(file_path: str | Path) -> list[dict]:
    file_path = Path(file_path)
    workbook = openpyxl.load_workbook(file_path, data_only=True)
    rows: list[dict] = []

    for ws in workbook.worksheets:
        rows.extend(parse_sheet(ws, file_path.name))
    return rows


def parse_sheet(ws: openpyxl.worksheet.worksheet.Worksheet, source_file_name: str) -> list[dict]:
    jobs: list[dict] = []
    plan_month = _sheet_plan_month(ws.title)

    for section_start in range(6, ws.max_row + 1, SECTION_HEIGHT):
        date_probe = ws.cell(section_start + DATE_ROW_OFFSET, 1).value
        if date_probe is None:
            continue

        for block_start_col in range(1, ws.max_column + 1, BLOCK_WIDTH):
            plan_date = ws.cell(section_start + DATE_ROW_OFFSET, block_start_col).value
            if not isinstance(plan_date, datetime):
                continue

            for row_idx in range(section_start + FIRST_DATA_ROW_OFFSET, section_start + FIRST_DATA_ROW_OFFSET + DATA_ROWS):
                siparis_no = _safe_str(ws.cell(row_idx, block_start_col).value)
                sira_no = _safe_str(ws.cell(row_idx, block_start_col + 1).value)
                urun_adi = _safe_str(ws.cell(row_idx, block_start_col + 2).value)
                adet = _safe_float(ws.cell(row_idx, block_start_col + 3).value)
                kp = _safe_float(ws.cell(row_idx, block_start_col + 4).value)
                durum = _safe_str(ws.cell(row_idx, block_start_col + 5).value) or 'BEKLİYOR'

                if durum not in VALID_STATUSES:
                    durum = 'BEKLİYOR'

                if not any([siparis_no, sira_no, urun_adi, adet, kp]):
                    continue

                jobs.append(
                    asdict(
                        JobRow(
                            source_file=source_file_name,
                            source_sheet=ws.title,
                            plan_month=plan_month,
                            plan_date=plan_date.date().isoformat(),
                            day_name=plan_date.strftime('%A'),
                            siparis_no=siparis_no,
                            sira_no=sira_no,
                            urun_adi=urun_adi,
                            adet=adet,
                            kp=kp,
                            durum=durum,
                        )
                    )
                )

    return jobs
