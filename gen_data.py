"""Generates sample_data.sql (deterministic: same output every run).  Usage: python gen_data.py"""
import random
from datetime import datetime, timedelta

random.seed(7)
out = []
def q(v):
    if v is None: return "NULL"
    if isinstance(v, (int, float)): return str(v)
    return "'" + str(v).replace("'", "''") + "'"
def ins(table, cols, rows):
    for r in rows:
        out.append(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(q(x) for x in r)});")

operators = [("VoltWay Energy", "ops@voltway.example"), ("GreenPlug Networks", "hello@greenplug.example"),
             ("Karnataka Charge Co-op", "support@kcc.example"), ("City Transit EV", "fleet@citytransit.example")]
sources = [("Grid Mix", 0, 0.71), ("Rooftop Solar", 1, 0.05), ("Wind-Solar Hybrid", 1, 0.03), ("Grid + Solar", 0, 0.40)]
connectors = [("CCS2", "DC"), ("Type 2 AC", "AC"), ("CHAdeMO", "DC"), ("LECCS", "AC")]
COMPAT = {"CCS2": ["4W", "Bus"], "CHAdeMO": ["4W"], "Type 2 AC": ["4W", "2W", "3W"], "LECCS": ["2W", "3W"]}
# name, city, locality, operator, source, opened
stations = [("Koramangala EV Hub", "Bengaluru", "Urban", 1, 2, "2024-03-10"),
            ("Electronic City Fast Plaza", "Bengaluru", "Urban", 1, 4, "2024-06-21"),
            ("Whitefield Mall Chargers", "Bengaluru", "Urban", 2, 1, "2024-09-02"),
            ("Hebbal Residential Point", "Bengaluru", "Residential", 2, 2, "2025-01-15"),
            ("NH48 Tumakuru Highway Stop", "Tumakuru", "Highway", 3, 4, "2025-02-11"),
            ("Mysuru Palace Road", "Mysuru", "Tier-2 town", 3, 3, "2025-05-30"),
            ("Hosur Road Bus Depot", "Bengaluru", "Urban", 4, 1, "2025-08-18"),
            ("Hassan Town Centre", "Hassan", "Tier-2 town", 3, 1, "2025-11-05")]
# station index -> list of (connector name, power kW, price)
layout = {1: [("CCS2", 60, 18), ("Type 2 AC", 7.4, 12), ("Type 2 AC", 7.4, 12), ("LECCS", 3.3, 8)],
          2: [("CCS2", 120, 21), ("CCS2", 60, 18), ("CHAdeMO", 50, 18), ("Type 2 AC", 22, 14)],
          3: [("CCS2", 60, 20), ("Type 2 AC", 22, 14), ("Type 2 AC", 7.4, 12)],
          4: [("Type 2 AC", 7.4, 11), ("Type 2 AC", 7.4, 11), ("LECCS", 3.3, 7), ("LECCS", 3.3, 7)],
          5: [("CCS2", 120, 22), ("CCS2", 60, 19), ("CHAdeMO", 50, 19)],
          6: [("CCS2", 60, 17), ("Type 2 AC", 7.4, 11), ("LECCS", 3.3, 7)],
          7: [("CCS2", 120, 16), ("CCS2", 120, 16), ("CCS2", 60, 16)],
          8: [("CCS2", 60, 17), ("Type 2 AC", 7.4, 11), ("LECCS", 3.3, 7)]}
conn_id = {c[0]: i + 1 for i, c in enumerate(connectors)}

ins("operator", ["name", "contact_email"], operators)
ins("energy_source", ["name", "is_renewable", "co2_kg_per_kwh"], sources)
ins("connector_type", ["name", "current_kind"], connectors)
ins("station", ["name", "city", "locality_type", "operator_id", "source_id", "opened_on"], stations)

chargers = []  # (id, station_id, conn_name, power, price)
cid = 0
for sid in range(1, 9):
    for cn, kw, pr in layout[sid]:
        cid += 1
        chargers.append((cid, sid, cn, kw, pr))
        ins("charger", ["station_id", "type_id", "power_kw", "price_per_kwh", "status", "installed_on"],
            [(sid, conn_id[cn], kw, pr, "Available", stations[sid - 1][5])])

first = ["Aarav", "Vivaan", "Aditya", "Ishaan", "Rohan", "Karthik", "Suresh", "Manoj", "Naveen", "Pradeep",
         "Ananya", "Diya", "Meera", "Kavya", "Priya", "Divya", "Sneha", "Lakshmi", "Deepa", "Shreya"]
last = ["Rao", "Shetty", "Gowda", "Nair", "Iyer", "Reddy", "Hegde", "Patil", "Kulkarni", "Bhat"]
names = set()
while len(names) < 40:
    names.add(f"{random.choice(first)} {random.choice(last)}")
names = sorted(names)
phones, custs = set(), []
for i, n in enumerate(names, 1):
    ph = "9" + "".join(random.choice("0123456789") for _ in range(9))
    while ph in phones: ph = "9" + "".join(random.choice("0123456789") for _ in range(9))
    phones.add(ph)
    joined = (datetime(2025, 1, 1) + timedelta(days=random.randint(0, 540))).strftime("%Y-%m-%d")
    custs.append((n, n.lower().replace(" ", ".") + f"{i}@mail.example", ph, joined))
ins("customer", ["name", "email", "phone", "joined_on"], custs)

models = {"2W": [("Ather 450X", 3.7), ("Ola S1 Pro", 4.0), ("TVS iQube", 3.4), ("Bajaj Chetak", 3.0)],
          "3W": [("Mahindra Treo", 7.4), ("Piaggio Ape E-City", 8.0)],
          "4W": [("Tata Nexon EV", 40.5), ("Tata Tiago EV", 24.0), ("MG ZS EV", 50.3), ("Mahindra XUV400", 39.4),
                 ("BYD Atto 3", 60.0)],
          "Bus": [("Tata Starbus EV", 200.0), ("Eicher Skyline Pro-E", 186.0)]}
vtypes = ["2W"] * 26 + ["4W"] * 24 + ["3W"] * 6 + ["Bus"] * 3
random.shuffle(vtypes)
regs, vehicles = set(), []  # (id, type, battery)
for i, vt in enumerate(vtypes, 1):
    reg = f"KA{random.choice(['01','02','03','05','09','51'])}{random.choice('ABCDEFGH')}{random.choice('ABCDEFGH')}{random.randint(1000, 9999)}"
    while reg in regs: reg += "X"
    regs.add(reg)
    mm, bat = random.choice(models[vt])
    owner = random.randint(1, 40)
    vehicles.append((i, vt, bat))
    ins("vehicle", ["customer_id", "reg_no", "make_model", "vehicle_type", "battery_kwh"], [(owner, reg, mm, vt, bat)])

HOUR_W = [1, 1, 1, 1, 1, 2, 4, 7, 9, 8, 6, 5, 5, 5, 5, 6, 8, 11, 12, 10, 7, 4, 2, 1]  # morning + evening peaks
MONTH_W = [3, 3, 4, 4, 5, 5, 6, 7, 8, 9, 10]    # Jan..Nov : adoption grows
ST_W = {1: 1.5, 2: 1.4, 3: 1.2, 4: 0.9, 5: 0.8, 6: 0.5, 7: 0.7, 8: 0.4}
CAP = {"2W": 3.0, "3W": 3.3, "4W": 100, "Bus": 120}
FAULTY = [4, 12]   # charger ids that end up faulty
methods = ["UPI"] * 6 + ["Card"] * 3 + ["Wallet"] * 2 + ["Cash"]

sessions, payments = [], []
for sid in range(1, 431):
    vid, vt, bat = random.choice(vehicles)
    opts = [c for c in chargers if vt in COMPAT[c[2]]]
    ch = random.choices(opts, weights=[ST_W[c[1]] * (0.15 if c[0] in FAULTY else 1) *
                                       (6 if vt == "Bus" and c[1] == 7 else 1) for c in opts])[0]
    month = random.choices(range(1, 12), weights=MONTH_W)[0]
    day = random.randint(1, 28)
    hour = random.choices(range(24), weights=HOUR_W)[0]
    start = datetime(2026, month, day, hour, random.randint(0, 59))
    energy = round(bat * random.uniform(0.25, 0.8), 2)
    eff = min(ch[3] * 0.8, CAP[vt])
    end = start + timedelta(minutes=max(10, round(energy / eff * 60)))
    sessions.append((vid, ch[0], start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S"), energy, ch[4]))
sessions.sort(key=lambda r: r[2])
ins("charging_session", ["vehicle_id", "charger_id", "start_time", "end_time", "energy_kwh", "price_per_kwh"], sessions)
for i, s in enumerate(sessions, 1):
    paid = datetime.strptime(s[3], "%Y-%m-%d %H:%M:%S") + timedelta(minutes=1)
    payments.append((i, round(s[4] * s[5], 2), random.choice(methods), paid.strftime("%Y-%m-%d %H:%M:%S")))
ins("payment", ["session_id", "amount", "method", "paid_on"], payments)

# two sessions currently running (trigger flips those chargers to 'In Use')
run_rows = []  # CCS2 chargers 1 and 6 with a 4W vehicle each
used = set()
for vt_need, cand in (("4W", [1, 5]), ("4W", [9, 6])):
    v = next(v for v in vehicles if v[1] == vt_need)
    ch = next(c for c in chargers if c[0] in cand and c[0] not in FAULTY and c[0] not in used)
    used.add(ch[0])
    run_rows.append((v[0], ch[0], "2026-12-05 09:%02d:00" % (10 + 20 * len(used)), None, None, ch[4]))
ins("charging_session", ["vehicle_id", "charger_id", "start_time", "end_time", "energy_kwh", "price_per_kwh"], run_rows)

# faults: the two faulty chargers get open logs; others are resolved history
for c in FAULTY:
    out.append(f"UPDATE charger SET status = 'Faulty' WHERE charger_id = {c};")
issues = ["Connector overheating", "Payment terminal offline", "Cable damage", "Firmware crash", "Contactor failure", "Display fault"]
logs = []
for c in range(1, len(chargers) + 1):
    if random.random() < 0.45 and c not in FAULTY:
        rep = datetime(2026, 1, 1) + timedelta(days=random.randint(0, 300))
        logs.append((c, rep.strftime("%Y-%m-%d"), random.choice(issues),
                     (rep + timedelta(days=random.randint(1, 9))).strftime("%Y-%m-%d"), random.randint(2000, 25000)))
for c in FAULTY:
    logs.append((c, "2026-11-28", random.choice(issues), None, None))
ins("maintenance_log", ["charger_id", "reported_on", "issue", "resolved_on", "cost"], logs)

with open("sample_data.sql", "w") as f:
    f.write("-- Generated by gen_data.py\n" + "\n".join(out) + "\n")
print(len(out), "statements written to sample_data.sql")
