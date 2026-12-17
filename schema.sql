-- EV Charging Station Management System : schema (3NF)
-- Written for SQLite (runs with Python's built-in sqlite3). MySQL notes are in README.md.
PRAGMA foreign_keys = ON;

CREATE TABLE operator (
    operator_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL UNIQUE,
    contact_email TEXT NOT NULL
);

CREATE TABLE energy_source (
    source_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT NOT NULL UNIQUE,
    is_renewable     INTEGER NOT NULL CHECK (is_renewable IN (0,1)),
    co2_kg_per_kwh   REAL NOT NULL CHECK (co2_kg_per_kwh >= 0)
);

CREATE TABLE connector_type (
    type_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL UNIQUE,
    current_kind TEXT NOT NULL CHECK (current_kind IN ('AC','DC'))
);

CREATE TABLE station (
    station_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    city          TEXT NOT NULL,
    locality_type TEXT NOT NULL CHECK (locality_type IN ('Urban','Residential','Highway','Tier-2 town')),
    operator_id   INTEGER NOT NULL REFERENCES operator(operator_id),
    source_id     INTEGER NOT NULL REFERENCES energy_source(source_id),
    opened_on     DATE NOT NULL
);

CREATE TABLE charger (
    charger_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    station_id    INTEGER NOT NULL REFERENCES station(station_id) ON DELETE CASCADE,
    type_id       INTEGER NOT NULL REFERENCES connector_type(type_id),
    power_kw      REAL NOT NULL CHECK (power_kw > 0),
    price_per_kwh REAL NOT NULL CHECK (price_per_kwh > 0),
    status        TEXT NOT NULL DEFAULT 'Available' CHECK (status IN ('Available','In Use','Faulty')),
    installed_on  DATE NOT NULL
);

CREATE TABLE customer (
    customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    email       TEXT NOT NULL UNIQUE,
    phone       TEXT NOT NULL UNIQUE,
    joined_on   DATE NOT NULL
);

CREATE TABLE vehicle (
    vehicle_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id  INTEGER NOT NULL REFERENCES customer(customer_id) ON DELETE CASCADE,
    reg_no       TEXT NOT NULL UNIQUE,
    make_model   TEXT NOT NULL,
    vehicle_type TEXT NOT NULL CHECK (vehicle_type IN ('2W','3W','4W','Bus')),
    battery_kwh  REAL NOT NULL CHECK (battery_kwh > 0)
);

CREATE TABLE charging_session (
    session_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id    INTEGER NOT NULL REFERENCES vehicle(vehicle_id),
    charger_id    INTEGER NOT NULL REFERENCES charger(charger_id),
    start_time    DATETIME NOT NULL,
    end_time      DATETIME,                       -- NULL while the session is running
    energy_kwh    REAL CHECK (energy_kwh IS NULL OR energy_kwh >= 0),
    price_per_kwh REAL NOT NULL CHECK (price_per_kwh > 0),   -- tariff snapshot at start (history must not change)
    CHECK (end_time IS NULL OR end_time >= start_time)
);

CREATE TABLE payment (
    payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL UNIQUE REFERENCES charging_session(session_id),
    amount     REAL NOT NULL CHECK (amount >= 0),
    method     TEXT NOT NULL CHECK (method IN ('UPI','Card','Wallet','Cash')),
    paid_on    DATETIME NOT NULL
);

CREATE TABLE maintenance_log (
    log_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    charger_id  INTEGER NOT NULL REFERENCES charger(charger_id) ON DELETE CASCADE,
    reported_on DATE NOT NULL,
    issue       TEXT NOT NULL,
    resolved_on DATE,
    cost        REAL CHECK (cost IS NULL OR cost >= 0),
    CHECK (resolved_on IS NULL OR resolved_on >= reported_on)
);

CREATE INDEX idx_session_charger ON charging_session(charger_id);
CREATE INDEX idx_session_vehicle ON charging_session(vehicle_id);
CREATE INDEX idx_session_start   ON charging_session(start_time);
CREATE INDEX idx_charger_station ON charger(station_id);

-- ---------- Triggers: keep charger status consistent with sessions ----------
CREATE TRIGGER trg_block_busy_charger
BEFORE INSERT ON charging_session
WHEN NEW.end_time IS NULL AND (SELECT status FROM charger WHERE charger_id = NEW.charger_id) <> 'Available'
BEGIN
    SELECT RAISE(ABORT, 'Charger is not available');
END;

CREATE TRIGGER trg_session_start
AFTER INSERT ON charging_session
WHEN NEW.end_time IS NULL
BEGIN
    UPDATE charger SET status = 'In Use' WHERE charger_id = NEW.charger_id;
END;

CREATE TRIGGER trg_session_end
AFTER UPDATE OF end_time ON charging_session
WHEN OLD.end_time IS NULL AND NEW.end_time IS NOT NULL
BEGIN
    UPDATE charger SET status = 'Available' WHERE charger_id = NEW.charger_id AND status = 'In Use';
END;

-- ---------- View used by the front end ----------
CREATE VIEW v_session_detail AS
SELECT cs.session_id, cs.start_time, cs.end_time, cs.energy_kwh, cs.price_per_kwh,
       ROUND(cs.energy_kwh * cs.price_per_kwh, 2) AS cost,
       cu.name AS customer, v.reg_no, v.make_model, v.vehicle_type,
       s.name AS station, s.city, c.charger_id, ct.name AS connector, c.power_kw,
       p.method AS payment_method
FROM charging_session cs
JOIN vehicle v        ON v.vehicle_id   = cs.vehicle_id
JOIN customer cu      ON cu.customer_id = v.customer_id
JOIN charger c        ON c.charger_id   = cs.charger_id
JOIN connector_type ct ON ct.type_id    = c.type_id
JOIN station s        ON s.station_id   = c.station_id
LEFT JOIN payment p   ON p.session_id   = cs.session_id;
