"""Apply late rows to the existing database without re-reading kpi_5min.csv."""
import json, sys
import pandas as pd
import app

def apply(path):
    rows = app.normalize_chunk(pd.read_csv(path))
    filled = replaced = ignored = 0
    with app.connect() as con:
        for r in rows:
            old = con.execute("SELECT ingest_seq FROM readings WHERE cell_id=? AND ts=?", r[:2]).fetchone()
            if old and r[2] <= old[0]:
                ignored += 1          # R1: highest ingest_seq wins
                continue
            filled += not old
            replaced += bool(old)
            con.execute("INSERT OR REPLACE INTO readings VALUES(?,?,?,?,?,?,?,?,?)", r)
    cells = sorted({r[0] for r in rows})
    app.compute_traffic(cells)        # only affected cells
    app.compute_incidents()           # rule changed, read from the database
    app.compute_sleeping()
    return {"late_rows": len(rows), "filled": filled, "replaced": replaced,
            "ignored": ignored, "cells_recomputed": len(cells)}

if __name__ == "__main__":
    print(json.dumps(apply(sys.argv[1] if len(sys.argv) > 1 else app.DATA / "kpi_late.csv")))
