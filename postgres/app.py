import os
import datetime as dt
import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv

from sqlalchemy import create_engine, text
from pymongo import MongoClient

load_dotenv()

#Postgres schema helper
PG_SCHEMA = os.getenv("PG_SCHEMA", "public")   # CHANGE: "public" to your own schema name
def qualify(sql: str) -> str:
    # Replace occurrences of {S}.<table> with <schema>.<table>
    return sql.replace("{S}.", f"{PG_SCHEMA}.")

# CONFIG: Postgres and Mongo Queries
CONFIG = {
    "postgres": {
        "enabled": True,
        "uri": os.getenv("PG_URI", "postgresql+psycopg2://postgres:password@localhost:5432/postgres"),  # Will read from your .env file
        "queries": {
            #CHANGE: Replace all the following Postgres queries with your own queries, for each user you identified for your project's Information System
            # Each query must have a unique name, an SQL string, a chart specification, tags (for user roles), and optional params (parameters)
            # :doctor_id, :nurse_id, :patient_name, etc., are placeholders. Their values will come from the dashboard sidebar.
            
            #User 1: PERSONAL USERS 
            "Personal User: Weekend Events Based on Preferences (table)": {
                "sql": """
                    SELECT e.event_id, e.event_name, e.start_time, e.price, v.venue_name, v.city
                    FROM {S}.event e 
                    JOIN {S}.venue v ON e.venue_id = v.venue_id
                    JOIN {S}.app_user u ON u.user_id = :user_id
                    WHERE EXTRACT(DOW FROM e.start_time) IN (0, 6) 
                    AND e.price <= u.max_price
                    ORDER BY e.start_time;
                """,
                "chart": {"type": "table"},
                "tags": ["personal_user"],
                "params": ["user_id"]
            },
            "Personal User: Affordable Events Matching Preferences (bar)": {
                "sql": """
                    SELECT e.event_id, e.event_name, e.start_time, e.price
                    FROM {S}.event e
                    JOIN {S}.app_user u ON u.user_id = :user_id
                    WHERE e.price <= u.max_price * 0.7 
                    AND (e.event_name ILIKE '%' || SPLIT_PART(u.pref_genres, ',', 1) || '%')
                    ORDER BY e.price ASC;
                """,
                "chart": {"type": "bar", "x": "event_name", "y": "price"},
                "tags": ["personal_user"],
                "params": ["user_id"]
            },
            "Personal User: Common Interests with Friends (table)": {
                "sql": """
                    SELECT e.event_name, COUNT(ue.user_id) as friend_count
                    FROM {S}.user_event ue
                    JOIN {S}.event e ON ue.event_id = e.event_id
                    JOIN {S}.user_friends uf ON ue.user_id = uf.user2_id
                    WHERE uf.user1_id = :user_id AND uf.friend_status = 'accepted'
                    GROUP BY e.event_id, e.event_name
                    HAVING COUNT(ue.user_id) > 0
                    ORDER BY friend_count DESC;
                """,
                "chart": {"type": "table"},
                "tags": ["personal_user"],
                "params": ["user_id"]
            },

            #User 2: STUDENTS 
            "Student: Budget-Friendly Events (table)": {
                "sql": """
                    SELECT e.event_id, e.event_name, e.price, v.venue_name, v.venue_address
                    FROM {S}.event e
                    JOIN {S}.venue v ON e.venue_id = v.venue_id
                    JOIN {S}.app_user u ON u.user_id = :user_id
                    WHERE e.price <= 80  
                    AND e.price <= u.max_price
                    ORDER BY e.price ASC
                    LIMIT 10;
                """,
                "chart": {"type": "table"},
                "tags": ["student"],
                "params": ["user_id"]
            },
            "Student: Campus Area Events (table)": {
                "sql": """
                    SELECT e.event_id, e.event_name, e.start_time, v.venue_name, v.venue_address, v.city
                    FROM {S}.event e
                    JOIN {S}.venue v ON e.venue_id = v.venue_id
                    JOIN {S}.user_location ul ON ul.user_id = :user_id
                    WHERE v.city = (SELECT city FROM {S}.venue WHERE venue_name LIKE '%University%' OR venue_name LIKE '%College%' LIMIT 1)
                       OR v.city = 'CityA'  
                    ORDER BY e.start_time;
                """,
                "chart": {"type": "table"},
                "tags": ["student"],
                "params": ["user_id"]
            },
            "Student: Schedule Compatibility Check (table)": {
                "sql": """
                    SELECT e.event_id, e.event_name, e.start_time, e.end_time,
                           CASE 
                               WHEN EXTRACT(DOW FROM e.start_time) BETWEEN 1 AND 5 
                               AND EXTRACT(HOUR FROM e.start_time) BETWEEN 18 AND 23 THEN 'Evening - No Conflict'
                               WHEN EXTRACT(DOW FROM e.start_time) IN (0, 6) THEN 'Weekend - No Conflict'
                               ELSE 'Potential Conflict'
                           END as schedule_compatibility
                    FROM {S}.user_event ue
                    JOIN {S}.event e ON ue.event_id = e.event_id
                    WHERE ue.user_id = :user_id
                    AND ue.interest_level = 'high'
                    ORDER BY e.start_time;
                """,
                "chart": {"type": "table"},
                "tags": ["student"],
                "params": ["user_id"]
            },

            #User 3: OFFICE WORKERS 
            "Office Worker: After-Work & Weekend Events (table)": {
                "sql": """
                    SELECT e.event_id, e.event_name, e.start_time, v.venue_name, v.city,
                           CASE 
                               WHEN EXTRACT(DOW FROM e.start_time) BETWEEN 1 AND 5 
                               AND EXTRACT(HOUR FROM e.start_time) >= 18 THEN 'After Work'
                               WHEN EXTRACT(DOW FROM e.start_time) IN (0, 6) THEN 'Weekend'
                               ELSE 'Other'
                           END as timing_category
                    FROM {S}.event e
                    JOIN {S}.venue v ON e.venue_id = v.venue_id
                    JOIN {S}.app_user u ON u.user_id = :user_id
                    WHERE (EXTRACT(DOW FROM e.start_time) BETWEEN 1 AND 5 AND EXTRACT(HOUR FROM e.start_time) >= 18)
                       OR EXTRACT(DOW FROM e.start_time) IN (0, 6)
                    AND e.price <= u.max_price
                    ORDER BY e.start_time;
                """,
                "chart": {"type": "table"},
                "tags": ["office_worker"],
                "params": ["user_id"]
            },
            "Office Worker: Professional Networking Events (table)": {
                "sql": """
                    SELECT e.event_id, e.event_name, e.start_time, v.venue_name, e.price,
                           CASE 
                               WHEN e.price > 100 THEN 'Premium'
                               WHEN e.price BETWEEN 50 AND 100 THEN 'Standard'
                               ELSE 'Budget'
                           END as price_category
                    FROM {S}.event e
                    JOIN {S}.venue v ON e.venue_id = v.venue_id
                    WHERE (e.event_name ILIKE '%gala%' OR e.event_name ILIKE '%premiere%' 
                           OR e.event_name ILIKE '%opening%' OR v.venue_name ILIKE '%hotel%'
                           OR v.venue_name ILIKE '%conference%')
                    AND e.price BETWEEN 50 AND 200 
                    ORDER BY e.start_time;
                """,
                "chart": {"type": "table"},
                "tags": ["office_worker"]
            },
            "Office Worker: Vacation Period Events (table)": {
                "sql": """
                    SELECT e.event_id, e.event_name, e.start_time, e.end_time, v.venue_name, 
                           EXTRACT(DAY FROM e.end_time - e.start_time) as event_duration
                    FROM {S}.event e
                    JOIN {S}.venue v ON e.venue_id = v.venue_id
                    WHERE (e.start_time BETWEEN '2024-12-20' AND '2024-12-31'  
                        OR e.start_time BETWEEN '2024-07-01' AND '2024-07-10'  
                        OR e.start_time BETWEEN '2024-03-01' AND '2024-03-10') 
                    AND (e.event_name ILIKE '%festival%' OR e.event_name ILIKE '%celebration%'
                         OR e.event_name ILIKE '%fair%' OR e.event_name ILIKE '%carnival%')
                    ORDER BY e.start_time;
                """,
                "chart": {"type": "table"},
                "tags": ["office_worker"]
            },

            #User 4: ENTERTAINMENT INDUSTRY PRACTITIONERS 
            "Analyst: Vendor Performance Overview (bar)": {
                "sql": """
                    SELECT vd.vendor_id, vd.vendor_name, 
                           COUNT(e.event_id) as total_events,
                           AVG(e.price) as average_ticket_price,
                           COUNT(ue.user_id) as total_user_interest,
                           ROUND(COUNT(ue.user_id)::DECIMAL / GREATEST(COUNT(e.event_id), 1), 2) as interest_per_event
                    FROM {S}.vendor vd
                    LEFT JOIN {S}.event e ON vd.vendor_id = e.vendor_id
                    LEFT JOIN {S}.user_event ue ON e.event_id = ue.event_id
                    GROUP BY vd.vendor_id, vd.vendor_name
                    HAVING COUNT(e.event_id) > 0
                    ORDER BY total_user_interest DESC, total_events DESC;
                """,
                "chart": {"type": "bar", "x": "vendor_name", "y": "total_events"},
                "tags": ["analyst"]
            },
            "Analyst: Emerging Artists Analysis (bar)": {
                "sql": """
                    SELECT p.performer_id, p.performer_name, p.performer_type, p.genre,
                           COUNT(ep.event_id) as performance_count,
                           COUNT(DISTINCT ue.user_id) as fan_count,
                           ROUND(COUNT(DISTINCT ue.user_id)::DECIMAL / GREATEST(COUNT(ep.event_id), 1), 2) as fans_per_performance
                    FROM {S}.performer p
                    JOIN {S}.event_performer ep ON p.performer_id = ep.performer_id
                    LEFT JOIN {S}.user_event ue ON ep.event_id = ue.event_id
                    WHERE ue.interest_level IN ('high', 'medium')
                    GROUP BY p.performer_id, p.performer_name, p.performer_type, p.genre
                    HAVING COUNT(ep.event_id) BETWEEN 1 AND 10  
                    ORDER BY fan_count DESC, fans_per_performance DESC
                    LIMIT 15;
                """,
                "chart": {"type": "bar", "x": "performer_name", "y": "fan_count"},
                "tags": ["analyst"]
            },
            "Analyst: Partner Capability Assessment (table)": {
                "sql": """
                    SELECT vd.vendor_id, vd.vendor_name, vd.phone, vd.website,
                           COUNT(e.event_id) as events_hosted,
                           MIN(e.start_time) as first_event_date,
                           MAX(e.start_time) as latest_event_date,
                           COUNT(DISTINCT EXTRACT(YEAR FROM e.start_time)) as years_active,
                           ROUND(AVG(e.price), 2) as average_event_price,
                           COUNT(ue.user_id) as total_audience_interest
                    FROM {S}.vendor vd
                    LEFT JOIN {S}.event e ON vd.vendor_id = e.vendor_id
                    LEFT JOIN {S}.user_event ue ON e.event_id = ue.event_id
                    WHERE vd.vendor_id IN ('VD01', 'VD02', 'VD03', 'V005')  
                    GROUP BY vd.vendor_id, vd.vendor_name, vd.phone, vd.website
                    ORDER BY events_hosted DESC, total_audience_interest DESC;
                """,
                "chart": {"type": "table"},
                "tags": ["analyst"]
            }
        }
    },

    "mongo": {
        "enabled": True,
        "uri": os.getenv("MONGO_URI", "mongodb://localhost:27017"),  # Will read from the .env file
        "db_name": os.getenv("MONGO_DB", "eldercare"),               # Will read from the .env file
        
        # CHANGE: Just like above, replace all the following Mongo queries with your own, for the different users you identified
        "queries": {
            "TS: Hourly avg heart rate (resident 501, last 24h)": {
                "collection": "bracelet_readings_ts",
                "aggregate": [
                    {"$match": {
                        "meta.resident_id": 501,
                        "ts": {"$gte": dt.datetime.utcnow() - dt.timedelta(hours=24)}
                    }},
                    {"$project": {
                        "hour": {"$dateTrunc": {"date": "$ts", "unit": "hour"}},
                        "hr": "$heart_rate_bpm"
                    }},
                    {"$group": {"_id": "$hour", "avg_hr": {"$avg": "$hr"}, "n": {"$count": {}}}},
                    {"$sort": {"_id": 1}}
                ],
                "chart": {"type": "line", "x": "_id", "y": "avg_hr"}
            },

            "TS: Exceedance counts (SpO2 < 92, last 7 days) by resident": {
                "collection": "bracelet_readings_ts",
                "aggregate": [
                    {"$match": {
                        "ts": {"$gte": dt.datetime.utcnow() - dt.timedelta(days=7)},
                        "spo2_pct": {"$lt": 92}
                    }},
                    {"$group": {"_id": "$meta.resident_id", "hits": {"$count": {}}}},
                    {"$sort": {"hits": -1}}
                ],
                "chart": {"type": "bar", "x": "_id", "y": "hits"}
            },

            "Telemetry: Latest reading per device": {
                "collection": "bracelet_data",
                "aggregate": [
                    {"$sort": {"ts": -1, "_id": -1}},
                    {"$group": {"_id": "$device_id", "doc": {"$first": "$$ROOT"}}},
                    {"$replaceRoot": {"newRoot": "$doc"}},
                    {"$project": {
                        "_id": 0, "device_id": 1, "resident_id": 1, "ts": 1,
                        "hr": "$metrics.heart_rate_bpm", "spo2": "$metrics.spo2_pct",
                        "status": 1
                    }}
                ],
                "chart": {"type": "table"}
            },

            "Telemetry: Battery status distribution": {
                "collection": "bracelet_data",
                "aggregate": [
                    {"$project": {
                        "battery": {"$ifNull": ["$battery_pct", None]},
                        "bucket": {
                            "$switch": {
                                "branches": [
                                    {"case": {"$gte": ["$battery_pct", 80]}, "then": "80–100"},
                                    {"case": {"$gte": ["$battery_pct", 60]}, "then": "60–79"},
                                    {"case": {"$gte": ["$battery_pct", 40]}, "then": "40–59"},
                                    {"case": {"$gte": ["$battery_pct", 20]}, "then": "20–39"},
                                ],
                                "default": "<20 or null"
                            }
                        }
                    }},
                    {"$group": {"_id": "$bucket", "cnt": {"$count": {}}}},
                    {"$sort": {"cnt": -1}}
                ],
                "chart": {"type": "pie", "names": "_id", "values": "cnt"}
            },

            "TS Treemap: readings count by resident and device (last 24h)": {
                "collection": "bracelet_readings_ts",
                "aggregate": [
                    {"$match": {"ts": {"$gte": dt.datetime.utcnow() - dt.timedelta(hours=24)}}},
                    {"$group": {"_id": {"resident": "$meta.resident_id", "device": "$meta.device_id"}, "cnt": {"$count": {}}}},
                    {"$project": {"resident": "$_id.resident", "device": "$_id.device", "cnt": 1, "_id": 0}}
                ],
                "chart": {"type": "treemap", "path": ["resident", "device"], "values": "cnt"}
            }
        }
    }
}

# The following block of code will create a simple Streamlit dashboard page
st.set_page_config(page_title="GalaGo Event Recommendation Dashboard", layout="wide")
st.title("GalaGo Event Recommendation Dashboard")

def metric_row(metrics: dict):
    cols = st.columns(len(metrics))
    for (k, v), c in zip(metrics.items(), cols):
        c.metric(k, v)

@st.cache_resource
def get_pg_engine(uri: str):
    return create_engine(uri, pool_pre_ping=True, future=True)

@st.cache_data(ttl=60)
def run_pg_query(_engine, sql: str, params: dict | None = None):
    with _engine.connect() as conn:
        return pd.read_sql(text(sql), conn, params=params or {})

@st.cache_resource
def get_mongo_client(uri: str):
    return MongoClient(uri)

def mongo_overview(client: MongoClient, db_name: str):
    info = client.server_info()
    db = client[db_name]
    colls = db.list_collection_names()
    stats = db.command("dbstats")
    total_docs = sum(db[c].estimated_document_count() for c in colls) if colls else 0
    return {
        "DB": db_name,
        "Collections": f"{len(colls):,}",
        "Total docs (est.)": f"{total_docs:,}",
        "Storage": f"{round(stats.get('storageSize',0)/1024/1024,1)} MB",
        "Version": info.get("version", "unknown")
    }

@st.cache_data(ttl=60)
def run_mongo_aggregate(_client, db_name: str, coll: str, stages: list):
    db = _client[db_name]
    docs = list(db[coll].aggregate(stages, allowDiskUse=True))
    return pd.json_normalize(docs) if docs else pd.DataFrame()

def render_chart(df: pd.DataFrame, spec: dict):
    if df.empty:
        st.info("No rows.")
        return
    ctype = spec.get("type", "table")
    # light datetime parsing for x axes
    for c in df.columns:
        if df[c].dtype == "object":
            try:
                df[c] = pd.to_datetime(df[c])
            except Exception:
                pass

    if ctype == "table":
        st.dataframe(df, use_container_width=True)
    elif ctype == "line":
        st.plotly_chart(px.line(df, x=spec["x"], y=spec["y"]), use_container_width=True)
    elif ctype == "bar":
        st.plotly_chart(px.bar(df, x=spec["x"], y=spec["y"]), use_container_width=True)
    elif ctype == "pie":
        st.plotly_chart(px.pie(df, names=spec["names"], values=spec["values"]), use_container_width=True)
    elif ctype == "heatmap":
        pivot = pd.pivot_table(df, index=spec["rows"], columns=spec["cols"], values=spec["values"], aggfunc="mean")
        st.plotly_chart(px.imshow(pivot, aspect="auto", origin="upper",
                                  labels=dict(x=spec["cols"], y=spec["rows"], color=spec["values"])),
                        use_container_width=True)
    elif ctype == "treemap":
        st.plotly_chart(px.treemap(df, path=spec["path"], values=spec["values"]), use_container_width=True)
    else:
        st.dataframe(df, use_container_width=True)

# The following block of code is for the dashboard sidebar, where you can pick your users, provide parameters, etc.
with st.sidebar:
    st.header("Connections")
    # These fields are pre-filled from .env file
    pg_uri = st.text_input("Postgres URI", CONFIG["postgres"]["uri"])     
    mongo_uri = st.text_input("Mongo URI", CONFIG["mongo"]["uri"])        
    mongo_db = st.text_input("Mongo DB name", CONFIG["mongo"]["db_name"]) 
    st.divider()
    auto_run = st.checkbox("Auto-run on selection change", value=False, key="auto_run_global")

    st.header("Role & Parameters")
    # CHANGE: Change the different roles, the specific attributes, parameters used, etc., to match your own Information System
    role = st.selectbox("User role", ["personal_user","student","office_worker","analyst","all"], index=4)
    user_id = st.number_input("user_id", min_value=1, value=1, step=1)

    PARAMS_CTX = {
        "user_id": int(user_id),
    }

#Postgres part of the dashboard
st.subheader("Postgres")
try:
    
    eng = get_pg_engine(pg_uri)

    with st.expander("Run Postgres query", expanded=True):
        # The following will filter queries by role
        def filter_queries_by_role(qdict: dict, role: str) -> dict:
            def ok(tags):
                t = [s.lower() for s in (tags or ["all"])]
                return "all" in t or role.lower() in t
            return {name: q for name, q in qdict.items() if ok(q.get("tags"))}

        pg_all = CONFIG["postgres"]["queries"]
        pg_q = filter_queries_by_role(pg_all, role)

        names = list(pg_q.keys()) or ["(no queries for this role)"]
        sel = st.selectbox("Choose a saved query", names, key="pg_sel")

        if sel in pg_q:
            q = pg_q[sel]
            sql = qualify(q["sql"])   
            st.code(sql, language="sql")

            run  = auto_run or st.button("▶ Run Postgres", key="pg_run")
            if run:
                wanted = q.get("params", [])
                params = {k: PARAMS_CTX[k] for k in wanted}
                df = run_pg_query(eng, sql, params=params)
                render_chart(df, q["chart"])
        else:
            st.info("No Postgres queries tagged for this role.")
except Exception as e:
    st.error(f"Postgres error: {e}")

# Mongo panel
if CONFIG["mongo"]["enabled"]:
    st.subheader("🍃 MongoDB")
    try:
        mongo_client = get_mongo_client(mongo_uri)   
        metric_row(mongo_overview(mongo_client, mongo_db))

        with st.expander("Run Mongo aggregation", expanded=True):
            mongo_query_names = list(CONFIG["mongo"]["queries"].keys())
            selm = st.selectbox("Choose a saved aggregation", mongo_query_names, key="mongo_sel")
            q = CONFIG["mongo"]["queries"][selm]
            st.write(f"**Collection:** `{q['collection']}`")
            st.code(str(q["aggregate"]), language="python")
            runm = auto_run or st.button("▶ Run Mongo", key="mongo_run")
            if runm:
                dfm = run_mongo_aggregate(mongo_client, mongo_db, q["collection"], q["aggregate"])
                render_chart(dfm, q["chart"])
    except Exception as e:
        st.error(f"Mongo error: {e}")