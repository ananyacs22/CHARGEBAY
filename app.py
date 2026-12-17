"""EV Charging Station Management System - backend.
Run:  python app.py      then open http://localhost:8000
Needs only Python 3.8+ (no pip installs)."""
import json, os, re, sqlite3, subprocess, sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "evcharge.db")
now = lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    return c


def init_db():
    if os.path.exists(DB):
        return
    if not os.path.exists(os.path.join(BASE, "sample_data.sql")):
        subprocess.run([sys.executable, "gen_data.py"], cwd=BASE, check=True)
    c = sqlite3.connect(DB)
    for f in ("schema.sql", "sample_data.sql"):
        c.executescript(open(os.path.join(BASE, f), encoding="utf-8").read())
    c.commit(); c.close()
    print("Database created from schema.sql + sample_data.sql")


def load_insights():
    """Parse queries.sql: blocks start at '-- @id:' and carry @title/@bar/@concepts/@insight tags."""
    text = open(os.path.join(BASE, "queries.sql"), encoding="utf-8").read()
    items = []
    for block in re.split(r"(?m)^-- @id:", text)[1:]:
        lines = block.strip().splitlines()
        item = {"id": lines[0].strip(), "sql": ""}
        sql = []
        for ln in lines[1:]:
            m = re.match(r"-- @(\w+):\s*(.*)", ln)
            if m: item[m.group(1)] = m.group(2).strip()
            else: sql.append(ln)
        item["sql"] = "\n".join(sql).strip()
        items.append(item)
    return items


def rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args).fetchall()]


class Err(Exception):
    def __init__(self, msg, code=400): self.msg, self.code = msg, code


# ---------------- API handlers ----------------
def summary(c, _):
    r = c.execute("""SELECT COUNT(*) total,
        SUM(status='Available') available, SUM(status='In Use') in_use, SUM(status='Faulty') faulty FROM charger""").fetchone()
    t = c.execute("""SELECT COUNT(*) sessions, ROUND(COALESCE(SUM(energy_kwh),0),0) kwh,
        ROUND(COALESCE((SELECT SUM(amount) FROM payment),0),0) revenue FROM charging_session""").fetchone()
    return {**dict(r), **dict(t)}


def bays(c, _):
    return rows(c, """SELECT c.charger_id, c.station_id, s.name station, s.city, ct.name connector, c.power_kw,
        c.price_per_kwh, c.status, es.name energy_source, es.is_renewable,
        (SELECT session_id FROM charging_session x WHERE x.charger_id=c.charger_id AND x.end_time IS NULL) open_session
        FROM charger c JOIN station s ON s.station_id=c.station_id
        JOIN connector_type ct ON ct.type_id=c.type_id JOIN energy_source es ON es.source_id=s.source_id
        ORDER BY s.station_id, c.charger_id""")


def sessions(c, q):
    lim = min(int(q.get("limit", ["100"])[0]), 500)
    return rows(c, "SELECT * FROM v_session_detail ORDER BY (end_time IS NULL) DESC, start_time DESC LIMIT ?", (lim,))


def customers(c, _):
    return rows(c, """SELECT cu.*, COUNT(DISTINCT v.vehicle_id) vehicles, COUNT(cs.session_id) sessions
        FROM customer cu LEFT JOIN vehicle v ON v.customer_id=cu.customer_id
        LEFT JOIN charging_session cs ON cs.vehicle_id=v.vehicle_id GROUP BY cu.customer_id ORDER BY cu.customer_id DESC""")


def vehicles(c, _):
    return rows(c, """SELECT v.*, cu.name owner FROM vehicle v JOIN customer cu ON cu.customer_id=v.customer_id
        ORDER BY v.vehicle_id""")


def add_customer(c, b):
    c.execute("INSERT INTO customer(name,email,phone,joined_on) VALUES (?,?,?,date('now'))",
              (b["name"].strip(), b["email"].strip(), b["phone"].strip()))
    return {"ok": True}


def add_vehicle(c, b):
    c.execute("INSERT INTO vehicle(customer_id,reg_no,make_model,vehicle_type,battery_kwh) VALUES (?,?,?,?,?)",
              (b["customer_id"], b["reg_no"].strip().upper(), b["make_model"].strip(), b["vehicle_type"], b["battery_kwh"]))
    return {"ok": True}


def start_session(c, b):
    ch = c.execute("SELECT price_per_kwh FROM charger WHERE charger_id=?", (b["charger_id"],)).fetchone()
    if not ch: raise Err("Charger not found", 404)
    c.execute("INSERT INTO charging_session(vehicle_id,charger_id,start_time,price_per_kwh) VALUES (?,?,?,?)",
              (b["vehicle_id"], b["charger_id"], now(), ch["price_per_kwh"]))   # trigger sets charger 'In Use'
    return {"ok": True}


def stop_session(c, b, sid):
    s = c.execute("SELECT * FROM charging_session WHERE session_id=? AND end_time IS NULL", (sid,)).fetchone()
    if not s: raise Err("No running session with that id", 404)
    kwh = float(b["energy_kwh"])
    if kwh < 0: raise Err("Energy cannot be negative")
    t = now()
    c.execute("UPDATE charging_session SET end_time=?, energy_kwh=? WHERE session_id=?", (t, kwh, sid))  # trigger frees charger
    c.execute("INSERT INTO payment(session_id,amount,method,paid_on) VALUES (?,?,?,?)",
              (sid, round(kwh * s["price_per_kwh"], 2), b.get("method", "UPI"), t))
    return {"ok": True, "amount": round(kwh * s["price_per_kwh"], 2)}


def set_status(c, b, cid):
    status = b["status"]
    if status == "Faulty":
        cur = c.execute("UPDATE charger SET status='Faulty' WHERE charger_id=? AND status='Available'", (cid,))
        if cur.rowcount:
            c.execute("INSERT INTO maintenance_log(charger_id,reported_on,issue) VALUES (?,date('now'),?)",
                      (cid, b.get("issue", "Reported from dashboard")))
    elif status == "Available":
        c.execute("UPDATE charger SET status='Available' WHERE charger_id=? AND status='Faulty'", (cid,))
        c.execute("UPDATE maintenance_log SET resolved_on=date('now'), cost=? WHERE charger_id=? AND resolved_on IS NULL",
                  (b.get("cost", 0), cid))
    else:
        raise Err("Status can only be set to Faulty or Available")
    return {"ok": True}


def run_sql(c, b):
    sql = b["sql"].strip().rstrip(";")
    if ";" in sql or not re.match(r"(?is)^(select|with)\b", sql):
        raise Err("Only a single SELECT statement is allowed here")
    c.execute("PRAGMA query_only = ON")
    cur = c.execute(sql)
    cols = [d[0] for d in cur.description]
    data = cur.fetchmany(200)
    return {"columns": cols, "rows": [list(r) for r in data]}


def insight(c, iid):
    item = next((i for i in load_insights() if i["id"] == iid), None)
    if not item: raise Err("Unknown insight", 404)
    cur = c.execute(item["sql"])
    item["columns"] = [d[0] for d in cur.description]
    item["rows"] = [list(r) for r in cur.fetchall()]
    return item


GET = {"/api/summary": summary, "/api/bays": bays, "/api/sessions": sessions,
       "/api/customers": customers, "/api/vehicles": vehicles}


class H(BaseHTTPRequestHandler):
    def send(self, code, obj, ctype="application/json"):
        body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_api(self, method):
        u = urlparse(self.path)
        c = conn()
        try:
            body = {}
            if method == "POST":
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n) or b"{}")
            p = u.path
            if method == "GET" and p in GET: res = GET[p](c, parse_qs(u.query))
            elif method == "GET" and p == "/api/insights":
                res = [{k: v for k, v in i.items()} for i in load_insights()]
            elif method == "GET" and (m := re.fullmatch(r"/api/insights/(\w+)", p)): res = insight(c, m.group(1))
            elif method == "POST" and p == "/api/customers": res = add_customer(c, body)
            elif method == "POST" and p == "/api/vehicles": res = add_vehicle(c, body)
            elif method == "POST" and p == "/api/sessions": res = start_session(c, body)
            elif method == "POST" and p == "/api/sql": res = run_sql(c, body)
            elif method == "POST" and (m := re.fullmatch(r"/api/sessions/(\d+)/stop", p)): res = stop_session(c, body, int(m.group(1)))
            elif method == "POST" and (m := re.fullmatch(r"/api/chargers/(\d+)/status", p)): res = set_status(c, body, int(m.group(1)))
            else: raise Err("Not found", 404)
            c.commit()
            self.send(200, res)
        except Err as e:
            c.rollback(); self.send(e.code, {"error": e.msg})
        except sqlite3.Error as e:
            c.rollback(); self.send(400, {"error": str(e)})
        except (KeyError, ValueError, json.JSONDecodeError) as e:
            c.rollback(); self.send(400, {"error": f"Missing or invalid field: {e}"})
        finally:
            c.close()

    def do_GET(self):
        if self.path.startswith("/api/"): return self.handle_api("GET")
        f = os.path.join(BASE, "static", "index.html")
        self.send(200, open(f, "rb").read(), "text/html; charset=utf-8")

    def do_POST(self): self.handle_api("POST")
    def log_message(self, *a): pass


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 8000))
    print(f"Serving on http://localhost:{port}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
