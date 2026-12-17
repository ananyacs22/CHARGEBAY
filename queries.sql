-- Analytics queries. The web app reads the @tags below and shows each query on the Insights page.
-- @id: station_revenue
-- @title: Revenue and energy per station
-- @bar: revenue_inr
-- @concepts: 4-table JOIN, SUM, COUNT, GROUP BY
-- @insight: Shows which locations earn the most and where energy is actually delivered, so the operator can decide where to add chargers.
SELECT s.name AS station, s.city,
       COUNT(cs.session_id)          AS sessions,
       ROUND(SUM(cs.energy_kwh), 1)  AS energy_kwh,
       ROUND(SUM(p.amount), 0)       AS revenue_inr
FROM station s
JOIN charger c           ON c.station_id = s.station_id
JOIN charging_session cs ON cs.charger_id = c.charger_id
JOIN payment p           ON p.session_id = cs.session_id
GROUP BY s.station_id
ORDER BY revenue_inr DESC;

-- @id: peak_hours
-- @title: Charging demand by hour of day
-- @bar: sessions
-- @concepts: date functions, GROUP BY, AVG
-- @insight: Demand peaks in the morning and the evening. Societal angle: shifting charging to midday solar hours with cheaper tariffs eases grid stress and uses more renewable power.
SELECT CAST(strftime('%H', start_time) AS INTEGER) AS hour_of_day,
       COUNT(*)                   AS sessions,
       ROUND(AVG(energy_kwh), 1)  AS avg_kwh
FROM charging_session
GROUP BY hour_of_day
ORDER BY hour_of_day;

-- @id: monthly_growth
-- @title: Monthly sessions, energy and revenue
-- @bar: sessions
-- @concepts: GROUP BY on date, JOIN, SUM
-- @insight: Month-on-month growth in sessions is a direct measure of EV adoption in the served cities.
SELECT strftime('%Y-%m', cs.start_time) AS month,
       COUNT(*)                         AS sessions,
       ROUND(SUM(cs.energy_kwh), 0)     AS energy_kwh,
       ROUND(SUM(p.amount), 0)          AS revenue_inr
FROM charging_session cs
JOIN payment p ON p.session_id = cs.session_id
GROUP BY month
ORDER BY month;

-- @id: co2_by_source
-- @title: CO2 avoided versus petrol, by energy source
-- @bar: net_co2_avoided_kg
-- @concepts: JOIN, SUM, arithmetic on aggregates
-- @insight: Assumes 1 kWh drives a petrol-equivalent distance that emits 0.9 kg CO2. Chargers on solar or wind avoid far more CO2 per kWh than chargers on the grid mix, which supports investing in renewable-powered stations.
SELECT es.name AS energy_source,
       es.is_renewable,
       ROUND(SUM(cs.energy_kwh), 0)                               AS energy_kwh,
       ROUND(SUM(cs.energy_kwh) * 0.9, 0)                         AS petrol_equivalent_kg,
       ROUND(SUM(cs.energy_kwh) * es.co2_kg_per_kwh, 0)           AS charging_emissions_kg,
       ROUND(SUM(cs.energy_kwh) * (0.9 - es.co2_kg_per_kwh), 0)   AS net_co2_avoided_kg
FROM energy_source es
JOIN station s           ON s.source_id = es.source_id
JOIN charger c           ON c.station_id = s.station_id
JOIN charging_session cs ON cs.charger_id = c.charger_id
GROUP BY es.source_id
ORDER BY net_co2_avoided_kg DESC;

-- @id: renewable_share_city
-- @title: Share of energy from renewable sources, by city
-- @bar: renewable_pct
-- @concepts: JOIN, conditional aggregation (CASE), GROUP BY
-- @insight: Cities with a low renewable share are the best targets for solar canopies or green power purchase agreements.
SELECT s.city,
       ROUND(SUM(cs.energy_kwh), 0) AS total_kwh,
       ROUND(100.0 * SUM(CASE WHEN es.is_renewable = 1 THEN cs.energy_kwh ELSE 0 END) / SUM(cs.energy_kwh), 1) AS renewable_pct
FROM station s
JOIN energy_source es    ON es.source_id = s.source_id
JOIN charger c           ON c.station_id = s.station_id
JOIN charging_session cs ON cs.charger_id = c.charger_id
GROUP BY s.city
ORDER BY renewable_pct DESC;

-- @id: access_equity
-- @title: Charger access and use by locality type
-- @bar: sessions_per_charger
-- @concepts: LEFT JOIN, COUNT DISTINCT, ratio of aggregates
-- @insight: Compares urban stations with highway, residential and Tier-2 town stations. Low use in small towns shows an access gap; fair EV access outside big cities is a social equity goal.
SELECT s.locality_type,
       COUNT(DISTINCT s.station_id)  AS stations,
       COUNT(DISTINCT c.charger_id)  AS chargers,
       COUNT(cs.session_id)          AS sessions,
       ROUND(1.0 * COUNT(cs.session_id) / COUNT(DISTINCT c.charger_id), 1) AS sessions_per_charger
FROM station s
LEFT JOIN charger c           ON c.station_id = s.station_id
LEFT JOIN charging_session cs ON cs.charger_id = c.charger_id
GROUP BY s.locality_type
ORDER BY sessions_per_charger DESC;

-- @id: vehicle_mix
-- @title: Energy use by vehicle type
-- @bar: energy_kwh
-- @concepts: JOIN, COUNT DISTINCT, AVG, GROUP BY
-- @insight: Two-wheelers and three-wheelers make up the bulk of everyday Indian EV use. Low-cost AC charging for them helps affordable, clean transport reach more people.
SELECT v.vehicle_type,
       COUNT(DISTINCT v.vehicle_id)   AS vehicles,
       COUNT(cs.session_id)           AS sessions,
       ROUND(SUM(cs.energy_kwh), 0)   AS energy_kwh,
       ROUND(AVG(cs.energy_kwh * cs.price_per_kwh), 1) AS avg_cost_inr
FROM vehicle v
JOIN charging_session cs ON cs.vehicle_id = v.vehicle_id
GROUP BY v.vehicle_type
ORDER BY energy_kwh DESC;

-- @id: top_customers
-- @title: Customers who charge more than the average customer
-- @bar: total_kwh
-- @concepts: Subquery inside HAVING, multi-level aggregation
-- @insight: Heavy users are candidates for subscription or loyalty plans that make regular EV use cheaper.
SELECT cu.name, COUNT(cs.session_id) AS sessions, ROUND(SUM(cs.energy_kwh), 1) AS total_kwh
FROM customer cu
JOIN vehicle v           ON v.customer_id = cu.customer_id
JOIN charging_session cs ON cs.vehicle_id = v.vehicle_id
GROUP BY cu.customer_id
HAVING SUM(cs.energy_kwh) > (SELECT AVG(t.kwh)
                             FROM (SELECT SUM(cs2.energy_kwh) AS kwh
                                   FROM charging_session cs2
                                   JOIN vehicle v2 ON v2.vehicle_id = cs2.vehicle_id
                                   GROUP BY v2.customer_id) t)
ORDER BY total_kwh DESC
LIMIT 10;

-- @id: underused_chargers
-- @title: Chargers used less than the network average
-- @bar: sessions
-- @concepts: LEFT JOIN, HAVING with scalar subquery
-- @insight: Idle chargers waste capital and still draw maintenance cost. Moving them to busier sites uses public money and land more efficiently.
SELECT c.charger_id, s.name AS station, ct.name AS connector, c.power_kw,
       COUNT(cs.session_id) AS sessions
FROM charger c
JOIN station s         ON s.station_id = c.station_id
JOIN connector_type ct ON ct.type_id = c.type_id
LEFT JOIN charging_session cs ON cs.charger_id = c.charger_id
GROUP BY c.charger_id
HAVING COUNT(cs.session_id) < (SELECT 1.0 * COUNT(*) / (SELECT COUNT(*) FROM charger) FROM charging_session)
ORDER BY sessions;

-- @id: reliability
-- @title: Breakdowns, repair time and cost by station
-- @bar: faults
-- @concepts: JOIN, COUNT, AVG with julianday, SUM
-- @insight: Reliable chargers build public trust in EVs. Stations with many faults or slow repairs need better maintenance contracts.
SELECT s.name AS station,
       COUNT(m.log_id)                                   AS faults,
       SUM(CASE WHEN m.resolved_on IS NULL THEN 1 ELSE 0 END) AS still_open,
       ROUND(AVG(julianday(m.resolved_on) - julianday(m.reported_on)), 1) AS avg_days_to_fix,
       COALESCE(SUM(m.cost), 0)                          AS repair_cost_inr
FROM station s
JOIN charger c         ON c.station_id = s.station_id
JOIN maintenance_log m ON m.charger_id = c.charger_id
GROUP BY s.station_id
ORDER BY faults DESC;

-- @id: connector_usage
-- @title: Connector types: use, duration and speed
-- @bar: sessions
-- @concepts: JOIN, AVG, date arithmetic
-- @insight: Shows which connector standards drivers actually use, helping plan standard-compliant, interoperable public charging.
SELECT ct.name AS connector, ct.current_kind,
       COUNT(cs.session_id) AS sessions,
       ROUND(AVG(c.power_kw), 1) AS avg_power_kw,
       ROUND(AVG((julianday(cs.end_time) - julianday(cs.start_time)) * 24 * 60), 0) AS avg_minutes
FROM connector_type ct
JOIN charger c           ON c.type_id = ct.type_id
JOIN charging_session cs ON cs.charger_id = c.charger_id
WHERE cs.end_time IS NOT NULL
GROUP BY ct.type_id
ORDER BY sessions DESC;

-- @id: payment_methods
-- @title: Payment method share
-- @bar: payments
-- @concepts: GROUP BY, SUM, window-free percentage with subquery
-- @insight: A high UPI share shows digital payments are accessible to most users, which supports cash-free, inclusive service.
SELECT method,
       COUNT(*)                                                 AS payments,
       ROUND(SUM(amount), 0)                                    AS total_inr,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM payment), 1) AS pct_of_payments
FROM payment
GROUP BY method
ORDER BY payments DESC;
