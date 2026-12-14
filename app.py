import argparse, csv, json, os, sqlite3, multiprocessing as mp, time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from flask import Flask, jsonify, render_template, request

HANDOVER = "NOC-5149"
MIN_DOWN = 3  # consecutive down intervals that make an incident
BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
DB_PATH = BASE / "netpulse.db"
UTC = ZoneInfo("UTC")
IST = ZoneInfo("Asia/Kolkata")
app = Flask(__name__)

def connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def response(data, status=200):
    payload = {"handover_ref": HANDOVER, **data}
    return jsonify(payload), status

def normalize_chunk(frame):
    """Worker: normalize one bounded CSV chunk; never receives the full file."""
    out = []
    for r in frame.itertuples(index=False, name=None):
        seq, ts, cell, counter, prb, rrc, drops, attempts, avail = r
        try:
            stamp = pd.Timestamp(ts)
            if stamp.tzinfo is None:
                stamp = stamp.tz_localize("UTC")
            else:
                stamp = stamp.tz_convert("UTC")
            out.append((str(cell), stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        int(seq), int(counter) if pd.notna(counter) else None,
                        float(prb) if pd.notna(prb) else None,
                        int(rrc) if pd.notna(rrc) else 0,
                        int(drops) if pd.notna(drops) else 0,
                        int(attempts) if pd.notna(attempts) else 0,
                        int(avail) if pd.notna(avail) else None))
        except (ValueError, TypeError, OverflowError):
            continue
    return out

def init_db():
    with connect() as con:
        con.executescript("""
        DROP TABLE IF EXISTS readings;
        DROP TABLE IF EXISTS traffic;
        DROP TABLE IF EXISTS incidents;
        DROP TABLE IF EXISTS sleeping;
        DROP TABLE IF EXISTS cells;
        DROP TABLE IF EXISTS maintenance;
        CREATE TABLE cells(cell_id TEXT PRIMARY KEY, site_id TEXT, cluster TEXT, vendor TEXT,
          band_mhz INTEGER, status TEXT, decommissioned_at TEXT);
        CREATE TABLE maintenance(ticket TEXT, site_id TEXT, activity TEXT, start_utc TEXT, end_utc TEXT);
        CREATE TABLE readings(cell_id TEXT, ts TEXT, ingest_seq INTEGER, dl_bytes_total INTEGER,
          prb_util REAL, rrc_conn INTEGER, drop_calls INTEGER, call_attempts INTEGER, avail_sec INTEGER,
          PRIMARY KEY(cell_id, ts));
        CREATE INDEX idx_readings_ts ON readings(ts);
        CREATE INDEX idx_readings_cell_ts ON readings(cell_id, ts);
        CREATE TABLE traffic(cell_id TEXT, ts TEXT, volume_bytes INTEGER, prb_util REAL,
          avail_sec INTEGER, rrc_conn INTEGER, drop_calls INTEGER, call_attempts INTEGER,
          PRIMARY KEY(cell_id, ts));
        CREATE TABLE incidents(id INTEGER PRIMARY KEY, site_id TEXT, start_utc TEXT, end_utc TEXT,
          duration_min INTEGER, classification TEXT, cells TEXT, tickets TEXT);
        CREATE TABLE sleeping(cell_id TEXT, site_id TEXT, start_utc TEXT, end_utc TEXT,
          zero_intervals INTEGER, baseline_bytes INTEGER, evidence TEXT);
        """)

def parse_maintenance(path):
    df = pd.read_csv(path)
    rows = []
    for r in df.itertuples(index=False):
        start = datetime.strptime(r.start_ist, "%Y-%m-%d %H:%M").replace(tzinfo=IST).astimezone(UTC)
        end = datetime.strptime(r.end_ist, "%Y-%m-%d %H:%M").replace(tzinfo=IST).astimezone(UTC)
        rows.append((r.ticket, r.site_id, r.activity, start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                     end.strftime("%Y-%m-%dT%H:%M:%SZ")))
    return rows

def run_pipeline(kpi_path, cells_path, maintenance_path, workers=None, chunk_size=10000):
    started = time.time()
    workers = workers or max(1, min(4, os.cpu_count() or 1))
    if workers < 1:
        raise ValueError("workers must be at least 1")
    if chunk_size < 1:
        raise ValueError("chunk_size must be at least 1")
    init_db()
    with connect() as con:
        cells_df = pd.read_csv(cells_path)
        cells_df = cells_df.astype(object).where(pd.notna(cells_df), None)
        con.executemany("INSERT INTO cells VALUES(?,?,?,?,?,?,?)",
            cells_df.itertuples(index=False, name=None))
        con.executemany("INSERT INTO maintenance VALUES(?,?,?,?,?)", parse_maintenance(maintenance_path))
        con.commit()

    total_in = 0
    def chunks():
        nonlocal total_in
        for frame in pd.read_csv(kpi_path, chunksize=chunk_size):
            total_in += len(frame)
            yield frame

    # Bounded streaming: only a small number of chunks are in flight at once.
    with ProcessPoolExecutor(max_workers=workers) as pool, connect() as con:
        for rows in pool.map(normalize_chunk, chunks(), chunksize=1):
            con.executemany("""
                INSERT INTO readings VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(cell_id, ts) DO UPDATE SET
                  ingest_seq=excluded.ingest_seq, dl_bytes_total=excluded.dl_bytes_total,
                  prb_util=excluded.prb_util, rrc_conn=excluded.rrc_conn,
                  drop_calls=excluded.drop_calls, call_attempts=excluded.call_attempts,
                  avail_sec=excluded.avail_sec
                WHERE excluded.ingest_seq > readings.ingest_seq
            """, rows)
            con.commit()

    compute_traffic()
    compute_incidents()
    compute_sleeping()
    with connect() as con:
        unique_rows = con.execute("SELECT COUNT(*) FROM readings").fetchone()[0]
        dupes = total_in - unique_rows
        cells_count = con.execute("SELECT COUNT(*) FROM cells").fetchone()[0]
        summary = {
            "rows_ingested": total_in, "unique_readings": unique_rows,
            "duplicates_removed": dupes, "cells": cells_count, "workers": workers,
            "duration_seconds": round(time.time()-started, 2),
            "completed_at": datetime.now(IST).isoformat()
        }
        (BASE / "pipeline_status.json").write_text(json.dumps(summary, indent=2))
    return summary

def compute_traffic(cells=None):
    """Rebuild traffic for every cell, or only for the cells given."""
    with connect() as con:
        only = "" if cells is None else f" WHERE cell_id IN ({','.join('?' for _ in cells)})"
        args = [] if cells is None else list(cells)
        con.execute("DELETE FROM traffic" + only, args)
        cur = con.execute("SELECT cell_id, ts, dl_bytes_total, prb_util, avail_sec, rrc_conn, drop_calls, call_attempts FROM readings" + only + " ORDER BY cell_id, ts", args)
        prev_cell, prev_counter = None, None
        batch = []
        for row in cur:
            cell, ts, counter = row[0], row[1], row[2]
            if cell != prev_cell:
                volume = 0
            elif counter is None or prev_counter is None:
                volume = 0
            elif counter < prev_counter:
                volume = max(0, counter)  # restart: current counter is this interval's traffic
            else:
                volume = counter - prev_counter
            batch.append((cell, ts, volume, row[3], row[4], row[5], row[6], row[7]))
            prev_cell, prev_counter = cell, counter
            if len(batch) >= 10000:
                con.executemany("INSERT OR REPLACE INTO traffic VALUES(?,?,?,?,?,?,?,?)", batch)
                batch.clear()
        if batch:
            con.executemany("INSERT OR REPLACE INTO traffic VALUES(?,?,?,?,?,?,?,?)", batch)
        con.commit()

def compute_incidents():
    with connect() as con:
        con.execute("DELETE FROM incidents")
        meta = {r["cell_id"]: r["site_id"] for r in con.execute("SELECT cell_id,site_id FROM cells")}
        maint = {}
        for r in con.execute("SELECT * FROM maintenance"):
            maint.setdefault(r["site_id"], []).append(r)
        per_site = {}
        # Missing rows break a run; only consecutive 5-minute down readings count.
        cur = con.execute("SELECT cell_id,ts,avail_sec FROM readings ORDER BY cell_id,ts")
        current_cell, run = None, []
        def flush(cell, run_rows):
            if len(run_rows) < MIN_DOWN: return
            site = meta.get(cell)
            start = datetime.strptime(run_rows[0][0], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
            end = datetime.strptime(run_rows[-1][0], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC) + timedelta(minutes=5)
            per_site.setdefault(site, []).append({"start":start,"end":end,"cells":{cell}})
        for r in cur:
            cell, ts, avail = r["cell_id"], r["ts"], r["avail_sec"]
            stamp = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
            if cell != current_cell:
                flush(current_cell, run)
                current_cell, run = cell, []
            if avail == 0:
                if run:
                    prev = datetime.strptime(run[-1][0], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
                    if stamp - prev != timedelta(minutes=5):
                        flush(cell, run); run=[]
                run.append((ts,))
            else:
                flush(cell, run); run=[]
        flush(current_cell, run)

        out = []
        for site, spans in per_site.items():
            spans.sort(key=lambda x:x["start"])
            merged=[]
            for span in spans:
                if merged and span["start"] < merged[-1]["end"]:
                    merged[-1]["end"] = max(merged[-1]["end"], span["end"])
                    merged[-1]["cells"].update(span["cells"])
                else:
                    merged.append({"start":span["start"],"end":span["end"],"cells":set(span["cells"])})
            for item in merged:
                planned = [m for m in maint.get(site, [])
                           if item["start"] >= datetime.strptime(m["start_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
                           and item["end"] <= datetime.strptime(m["end_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)]
                tickets = [m["ticket"] for m in planned]
                out.append((site, item["start"].strftime("%Y-%m-%dT%H:%M:%SZ"),
                    item["end"].strftime("%Y-%m-%dT%H:%M:%SZ"),
                    int((item["end"]-item["start"]).total_seconds()/60),
                    "PLANNED" if tickets else "UNPLANNED",
                    json.dumps(sorted(item["cells"])), json.dumps(tickets)))
        con.executemany("INSERT INTO incidents(site_id,start_utc,end_utc,duration_min,classification,cells,tickets) VALUES(?,?,?,?,?,?,?)", out)
        con.commit()

def compute_sleeping():
    with connect() as con:
        con.execute("DELETE FROM sleeping")
        # Compare day 2 to the same 5-minute UTC slot on day 1.
        rows = con.execute("""
          SELECT t.cell_id,t.ts,t.volume_bytes,t.avail_sec,
                 b.volume_bytes AS baseline,b.avail_sec AS baseline_avail,
                 c.site_id,c.status
          FROM traffic t JOIN cells c ON c.cell_id=t.cell_id
          LEFT JOIN traffic b ON b.cell_id=t.cell_id
            AND b.ts=(replace(datetime(t.ts,'-1 day'),' ','T') || 'Z')
          WHERE date(t.ts)=(SELECT date(MAX(ts)) FROM traffic)
          ORDER BY t.cell_id,t.ts
        """).fetchall()
        groups={}
        for r in rows:
            if r["status"] == "decommissioned": continue
            # Evidence requires service available now, zero traffic, and meaningful traffic at the same time yesterday.
            baseline = r["baseline"] or 0
            if r["avail_sec"] and r["avail_sec"] > 0 and (r["volume_bytes"] or 0) == 0 and baseline >= 10_000_000:
                groups.setdefault(r["cell_id"], []).append((r["ts"], baseline))
        for cell, vals in groups.items():
            vals.sort()
            runs=[]; run=[]
            for ts, base in vals:
                stamp=datetime.strptime(ts,"%Y-%m-%dT%H:%M:%SZ")
                if run and stamp-datetime.strptime(run[-1][0],"%Y-%m-%dT%H:%M:%SZ") != timedelta(minutes=5):
                    if len(run)>=12: runs.append(run)
                    run=[]
                run.append((ts,base))
            if len(run)>=12: runs.append(run)
            for run in runs:
                start=run[0][0]; end=(datetime.strptime(run[-1][0],"%Y-%m-%dT%H:%M:%SZ")+timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
                total_base=sum(x[1] for x in run)
                con.execute("INSERT INTO sleeping VALUES(?,?,?,?,?,?,?)",
                    (cell, next((r["site_id"] for r in rows if r["cell_id"]==cell), None),
                     start,end,len(run),total_base,
                     f'{len(run)} consecutive available intervals carried zero traffic; same-time previous-day baseline {total_base/1e6:.2f} MB.'))
        con.commit()

def has_data():
    return DB_PATH.exists()

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/summary")
def api_summary():
    if not has_data(): return response({"error":"Pipeline has not been run. Run python app.py --process first."}, 503)
    with connect() as con:
        total_gb=con.execute("SELECT COALESCE(SUM(volume_bytes),0)/1000000000.0 FROM traffic").fetchone()[0]
        avg_prb=con.execute("SELECT AVG(prb_util) FROM traffic WHERE prb_util IS NOT NULL").fetchone()[0]
        unplanned=con.execute("SELECT COUNT(*) FROM incidents WHERE classification='UNPLANNED'").fetchone()[0]
        planned=con.execute("SELECT COUNT(*) FROM incidents WHERE classification='PLANNED'").fetchone()[0]
        sleeping=con.execute("SELECT COUNT(DISTINCT cell_id) FROM sleeping").fetchone()[0]
        down=con.execute("SELECT COUNT(*) FROM readings WHERE avail_sec=0").fetchone()[0]
        active=con.execute("SELECT COUNT(*) FROM cells WHERE status!='decommissioned'").fetchone()[0]
        vendors=[dict(r) for r in con.execute("SELECT vendor,COUNT(*) AS cells FROM cells GROUP BY vendor ORDER BY vendor")]
        traffic=[dict(r) for r in con.execute("SELECT substr(ts,1,13) AS hour, SUM(volume_bytes)/1000000000.0 AS gb FROM traffic GROUP BY hour ORDER BY hour")]
        total_cells=con.execute("SELECT COUNT(*) FROM cells").fetchone()[0]
        return response({"total_traffic_gb":round(total_gb,3),"avg_prb_util":round(avg_prb or 0,2),
          "unplanned_incidents":unplanned,"planned_incidents":planned,"sleeping_suspects":sleeping,
          "down_readings":down,"active_cells":active,"total_cells":total_cells,"vendors":vendors,"hourly_traffic":traffic})

@app.route("/api/incidents")
def api_incidents():
    with connect() as con:
        rows=con.execute("SELECT * FROM incidents ORDER BY start_utc DESC").fetchall()
        data=[{"id":r["id"],"site_id":r["site_id"],"start":r["start_utc"],"end":r["end_utc"],
          "duration_min":r["duration_min"],"classification":r["classification"],
          "cells":json.loads(r["cells"]),"tickets":json.loads(r["tickets"])} for r in rows]
        return response({"incidents":data})

@app.route("/api/incidents/<int:incident_id>")
def api_incident_detail(incident_id):
    """Return a focused investigation window for one merged site incident."""
    with connect() as con:
        incident = con.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
        if incident is None:
            return response({"error": "Incident not found."}, 404)

        cells = json.loads(incident["cells"])
        start = datetime.strptime(incident["start_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        end = datetime.strptime(incident["end_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        window_start = (start - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        window_end = (end + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        placeholders = ",".join("?" for _ in cells)

        cell_meta = [dict(r) for r in con.execute(
            f"SELECT cell_id,site_id,cluster,vendor,band_mhz,status FROM cells WHERE cell_id IN ({placeholders}) ORDER BY cell_id", cells)] if cells else []
        readings = [dict(r) for r in con.execute(f"""
            SELECT t.cell_id,t.ts,t.volume_bytes,t.prb_util,t.avail_sec,t.rrc_conn,
                   t.drop_calls,t.call_attempts
            FROM traffic t
            WHERE t.cell_id IN ({placeholders}) AND t.ts>=? AND t.ts<=?
            ORDER BY t.ts,t.cell_id
        """, [*cells, window_start, window_end])]
        maintenance = [dict(r) for r in con.execute("""
            SELECT ticket,activity,start_utc,end_utc FROM maintenance
            WHERE site_id=? AND end_utc>=? AND start_utc<=?
            ORDER BY start_utc
        """, (incident["site_id"], incident["start_utc"], incident["end_utc"]))]

    down_rows = [r for r in readings if r["avail_sec"] == 0 and incident["start_utc"] <= r["ts"] < incident["end_utc"]]
    traffic_during = sum((r["volume_bytes"] or 0) for r in readings
                         if incident["start_utc"] <= r["ts"] < incident["end_utc"])
    prb_values = [r["prb_util"] for r in readings if r["prb_util"] is not None
                  and incident["start_utc"] <= r["ts"] < incident["end_utc"]]
    planned_text = ("The complete merged incident window falls inside a maintenance window."
                    if incident["classification"] == "PLANNED" else
                    "The complete merged incident window is not contained in a single maintenance window; it is therefore classified as unplanned.")
    return response({
        "incident": {"id": incident["id"], "site_id": incident["site_id"],
                     "start": incident["start_utc"], "end": incident["end_utc"],
                     "duration_min": incident["duration_min"],
                     "classification": incident["classification"],
                     "cells": cells, "tickets": json.loads(incident["tickets"])},
        "window": {"start": window_start, "end": window_end, "timezone": "UTC"},
        "cell_details": cell_meta,
        "timeline": readings,
        "maintenance": maintenance,
        "analysis": {"down_readings_during_incident": len(down_rows),
                     "traffic_gb_during_incident": round(traffic_during / 1e9, 6),
                     "average_prb_during_incident": round(sum(prb_values) / len(prb_values), 2) if prb_values else None,
                     "classification_reason": planned_text}
    })

@app.route("/api/sleeping")
def api_sleeping():
    with connect() as con:
        rows=con.execute("SELECT * FROM sleeping ORDER BY baseline_bytes DESC").fetchall()
        return response({"suspects":[dict(r) for r in rows]})

@app.route("/api/cells")
def api_cells():
    q=request.args.get("q","").strip()
    vendor=request.args.get("vendor","")
    with connect() as con:
        sql="""SELECT c.*,COALESCE(SUM(t.volume_bytes),0)/1000000000.0 AS traffic_gb,
          AVG(t.prb_util) AS avg_prb, SUM(CASE WHEN t.avail_sec=0 THEN 1 ELSE 0 END) AS down_slots
          FROM cells c LEFT JOIN traffic t ON c.cell_id=t.cell_id WHERE 1=1"""
        args=[]
        if q: sql+=" AND (c.cell_id LIKE ? OR c.site_id LIKE ?)"; args += [f"%{q}%",f"%{q}%"]
        if vendor: sql+=" AND c.vendor=?"; args.append(vendor)
        sql+=" GROUP BY c.cell_id ORDER BY c.cell_id"
        rows=con.execute(sql,args).fetchall()
        return response({"cells":[dict(r) for r in rows]})

@app.route("/api/heatmap")
def api_heatmap():
    with connect() as con:
        cells=[r["cell_id"] for r in con.execute("SELECT cell_id FROM cells ORDER BY cell_id")]
        times=[r["ts"] for r in con.execute("SELECT DISTINCT ts FROM readings ORDER BY ts")]
        data={}
        for r in con.execute("SELECT cell_id,ts,avail_sec,volume_bytes FROM traffic ORDER BY cell_id,ts"):
            data.setdefault(r["cell_id"],{})[r["ts"]]=[r["avail_sec"],r["volume_bytes"]]
        matrix=[]
        for cell in cells:
            vals=[]
            for ts in times:
                v=data.get(cell,{}).get(ts)
                vals.append(0 if v is None else (2 if v[0]==0 else (1 if (v[1] or 0)==0 else 3)))
            matrix.append(vals)
        return response({"cells":cells,"times":times,"matrix":matrix,
          "legend":{"0":"Missing reading","1":"Available, zero traffic","2":"Down","3":"Available, traffic"}})

@app.route("/api/pipeline")
def api_pipeline():
    status={}
    p=BASE/"pipeline_status.json"
    if p.exists(): status=json.loads(p.read_text())
    with connect() as con:
        status["unique_readings"]=con.execute("SELECT COUNT(*) FROM readings").fetchone()[0]
        status["traffic_records"]=con.execute("SELECT COUNT(*) FROM traffic").fetchone()[0]
    return response({"pipeline":status})

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--process",action="store_true",help="Run the streaming ETL pipeline and exit")
    parser.add_argument("--workers",type=int,default=None)
    args=parser.parse_args()
    if args.process:
        required=[DATA/"kpi_5min.csv",DATA/"cells.csv",DATA/"maintenance.csv"]
        missing=[str(p) for p in required if not p.exists()]
        if missing: raise SystemExit("Missing data files: "+", ".join(missing))
        print(json.dumps(run_pipeline(*required,workers=args.workers),indent=2))
    else:
        app.run(host="127.0.0.1",port=5000,debug=False)
