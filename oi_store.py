
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DB_PATH = Path(__file__).with_name("market_history.db")

def _connect():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.execute("""CREATE TABLE IF NOT EXISTS option_snapshots (
        captured_at TEXT NOT NULL, symbol TEXT NOT NULL, expiry TEXT NOT NULL,
        strike REAL NOT NULL, side TEXT NOT NULL, ltp REAL, oi REAL, volume REAL,
        PRIMARY KEY(captured_at, symbol, expiry, strike, side)
    )""")
    conn.execute("""CREATE INDEX IF NOT EXISTS idx_option_history
        ON option_snapshots(symbol, expiry, strike, side, captured_at)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS live_ticks (
        captured_at TEXT NOT NULL, security_id TEXT NOT NULL, segment TEXT,
        ltp REAL, raw_json TEXT
    )""")
    conn.commit()
    return conn

def save_option_snapshot(symbol, expiry, df):
    now = datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds")
    conn = _connect()
    rows = []
    for _, r in df.iterrows():
        for side in ("ce", "pe"):
            rows.append((now, symbol, str(expiry), float(r["strike"]), side,
                         float(r.get(f"{side}_ltp", 0) or 0),
                         float(r.get(f"{side}_oi", 0) or 0),
                         float(r.get(f"{side}_volume", 0) or 0)))
    conn.executemany("INSERT OR REPLACE INTO option_snapshots VALUES (?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()
    return now

def previous_option_snapshot(symbol, expiry):
    conn = _connect()
    cur = conn.execute("""
        SELECT strike, side, ltp, oi, volume, captured_at
        FROM option_snapshots
        WHERE symbol=? AND expiry=?
          AND captured_at=(SELECT MAX(captured_at) FROM option_snapshots
                           WHERE symbol=? AND expiry=?)
    """, (symbol, str(expiry), symbol, str(expiry)))
    rows = cur.fetchall()
    conn.close()
    if not rows:
        return {}
    return {(float(x[0]), x[1]): {"ltp": float(x[2] or 0), "oi": float(x[3] or 0),
                                  "volume": float(x[4] or 0), "captured_at": x[5]}
            for x in rows}

def save_live_tick(security_id, segment, ltp, raw):
    conn = _connect()
    conn.execute("INSERT INTO live_ticks VALUES (?,?,?,?,?)",
                 (datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds"),
                  str(security_id), str(segment), float(ltp or 0), json.dumps(raw, default=str)))
    conn.commit()
    conn.close()

def load_live_price_history(security_id, limit=20000):
    conn = _connect()
    cur = conn.execute(
        "SELECT captured_at, ltp FROM live_ticks WHERE security_id=? ORDER BY captured_at DESC LIMIT ?",
        (str(security_id), int(limit)))
    rows = cur.fetchall()
    conn.close()
    if not rows:
        return []
    return list(reversed(rows))

def latest_live_ticks():
    conn = _connect()
    cur = conn.execute("""
        SELECT t.security_id, t.segment, t.ltp, t.captured_at
        FROM live_ticks t
        INNER JOIN (SELECT security_id, MAX(captured_at) ts FROM live_ticks GROUP BY security_id) x
        ON t.security_id=x.security_id AND t.captured_at=x.ts
        ORDER BY t.security_id
    """)
    rows = cur.fetchall()
    conn.close()
    return rows
