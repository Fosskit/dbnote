from __future__ import annotations

import csv
import io
import json

from dbnote_types import NotebookSnapshot


def snapshot_to_json(snapshot: NotebookSnapshot) -> str:
    records = [dict(zip(snapshot.columns, row, strict=False)) for row in snapshot.rows]
    return json.dumps(
        {
            "id": snapshot.id,
            "createdAt": snapshot.created_at,
            "sql": snapshot.sql,
            "totalRows": snapshot.total_rows,
            "columns": snapshot.columns,
            "data": records,
        },
        indent=2,
        default=str,
    )


def snapshot_to_csv(snapshot: NotebookSnapshot) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(snapshot.columns)
    writer.writerows(snapshot.rows)
    return buf.getvalue()
