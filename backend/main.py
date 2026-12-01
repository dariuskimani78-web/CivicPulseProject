import csv
import hashlib
import io
import os
import secrets
import uuid
from datetime import datetime, timezone
from fastapi import FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import psycopg
from psycopg.rows import dict_row

app = FastAPI(title="CivicPulse API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

API_BASE = os.getenv("API_BASE", "http://127.0.0.1:8000")

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")

ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}

RADIUS_METRES = 100.0

CATEGORY_WEIGHTS = {
    "Water Leak": 3.0,
    "Pothole": 2.5,
    "Broken Streetlight": 2.0,
}

ALLOWED_WORK_ORDER_STATUSES = {"Assigned", "In Progress", "Resolved"}
ALLOWED_ROLES = {"Admin", "Citizen", "Planner"}
SESSIONS = {}


class ReportCreate(BaseModel):
    category: str = Field(..., min_length=1, max_length=64)
    description: str = Field(..., min_length=1, max_length=4000)
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    photo_url: str | None = None


class WorkOrderCreate(BaseModel):
    cluster_id: int
    assigned_crew: str = Field(..., min_length=1)
    notes: str = ""


class WorkOrderStatusUpdate(BaseModel):
    status: str


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)
    role: str


def get_conn():
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL must be configured before using the API.")
    return psycopg.connect(database_url, row_factory=dict_row)


def require_planner(x_role: str | None):
    role = (x_role or "Citizen").strip()
    if role not in ALLOWED_ROLES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid role. Allowed: {sorted(ALLOWED_ROLES)}",
        )
    if role != "Planner":
        raise HTTPException(
            status_code=403,
            detail="Planner role required to manage work orders.",
        )


def require_admin(principal: dict):
    if principal.get("role") != "Admin":
        raise HTTPException(status_code=403, detail="Admin role required.")


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100_000,
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, expected = stored_hash.split("$", 1)
    except ValueError:
        return False
    return secrets.compare_digest(hash_password(password, salt), stored_hash)


def require_session(authorization: str | None) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Login required.")
    token = authorization.removeprefix("Bearer ").strip()
    principal = SESSIONS.get(token)
    if not principal:
        raise HTTPException(status_code=401, detail="Session expired or invalid.")
    return principal


def compute_urgency(category: str, frequency_count: int, first_reported_at: datetime) -> float:
    weight = CATEGORY_WEIGHTS.get(category, 1.5)
    if first_reported_at.tzinfo is None:
        first_reported_at = first_reported_at.replace(tzinfo=timezone.utc)
    hours_elapsed = max(
        0.0,
        (datetime.now(timezone.utc) - first_reported_at).total_seconds() / 3600.0,
    )
    time_factor = min(hours_elapsed * 0.1, 5.0)
    return round((weight * frequency_count) + time_factor, 2)


def build_csv_response(headers: list[str], rows: list[dict], filename: str) -> StreamingResponse:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for r in rows:
        writer.writerow([r.get(col, "") for col in headers])
    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def configure_admin_user(cur):
    email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    password = os.getenv("ADMIN_PASSWORD", "")
    if not email and not password:
        return
    if not email or not password:
        raise RuntimeError("Both ADMIN_EMAIL and ADMIN_PASSWORD must be configured.")
    if "@" not in email:
        raise RuntimeError("ADMIN_EMAIL must be a valid email address.")
    if len(password) < 12:
        raise RuntimeError("ADMIN_PASSWORD must be at least 12 characters.")

    full_name = os.getenv("ADMIN_FULL_NAME", "System Administrator").strip()
    full_name = full_name or "System Administrator"
    cur.execute(
        "SELECT user_id, role FROM users WHERE LOWER(email) = %s;",
        (email,),
    )
    existing = cur.fetchone()
    if existing and existing["role"] != "Admin":
        raise RuntimeError(
            "ADMIN_EMAIL belongs to a non-admin account; configure a separate Admin email."
        )

    if existing:
        cur.execute(
            "UPDATE users SET full_name = %s, password_hash = %s WHERE user_id = %s;",
            (full_name, hash_password(password), existing["user_id"]),
        )
    else:
        cur.execute(
            "INSERT INTO users (full_name, email, password_hash, role) VALUES (%s, %s, %s, 'Admin');",
            (full_name, email, hash_password(password)),
        )


@app.on_event("startup")
def seed_initial_cluster():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id SERIAL PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            seed_users = (
                ("Citizen Demo", "citizen@civicpulse.local", "citizen123", "Citizen"),
                ("Planner Demo", "planner@civicpulse.local", "planner123", "Planner"),
            )
            for full_name, email, password, role in seed_users:
                cur.execute("SELECT user_id FROM users WHERE email = %s;", (email,))
                if not cur.fetchone():
                    cur.execute(
                        "INSERT INTO users (full_name, email, password_hash, role) VALUES (%s, %s, %s, %s);",
                        (full_name, email, hash_password(password), role),
                    )

            try:
                configure_admin_user(cur)
            finally:
                os.environ.pop("ADMIN_PASSWORD", None)

            cur.execute("SELECT COUNT(*) AS cnt FROM clusters;")
            row = cur.fetchone()
            if row and row["cnt"] == 0:
                now_utc = datetime.now(timezone.utc)
                lat, lon = -1.2921, 36.8219
                score = compute_urgency("Pothole", 3, now_utc)
                cur.execute(
                    """
                    INSERT INTO clusters (
                        category, latitude, longitude, geom,
                        frequency_count, first_reported_at, urgency_score, status
                    )
                    VALUES (
                        %s, %s, %s,
                        ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
                        %s, %s, %s, %s
                    );
                    """,
                    ("Pothole", lat, lon, lon, lat, 3, now_utc, score, "Open"),
                )
        conn.commit()


@app.get("/")
def home():
    return {"message": "CivicPulse backend is running"}


@app.post("/api/auth/login")
def login(payload: LoginRequest):
    email = payload.email.strip().lower()
    if payload.role not in ALLOWED_ROLES:
        raise HTTPException(status_code=400, detail="Invalid role.")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT email, password_hash, role FROM users WHERE email = %s;",
                (email,),
            )
            user = cur.fetchone()

    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if user["role"] != payload.role:
        raise HTTPException(status_code=403, detail=f"This account is not a {payload.role}.")

    token = secrets.token_urlsafe(32)
    SESSIONS[token] = {"email": user["email"], "role": user["role"]}
    return {"access_token": token, "token_type": "bearer", "email": user["email"], "role": user["role"]}


@app.post("/api/auth/logout")
def logout(authorization: str | None = Header(default=None)):
    require_session(authorization)
    token = authorization.removeprefix("Bearer ").strip()
    SESSIONS.pop(token, None)
    return {"message": "Logged out."}


@app.get("/api/users")
def list_users(authorization: str | None = Header(default=None)):
    principal = require_session(authorization)
    require_admin(principal)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT user_id, full_name, email, role, created_at
                FROM users
                ORDER BY full_name, user_id;
                """
            )
            rows = cur.fetchall()

    for row in rows:
        if isinstance(row["created_at"], datetime):
            row["created_at"] = row["created_at"].isoformat()

    return {"users": rows}


@app.get("/api/dashboard/summary")
def get_dashboard_summary():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*) AS total_clusters,
                    COUNT(*) FILTER (WHERE status <> 'Resolved') AS active_clusters,
                    COUNT(*) FILTER (WHERE status = 'Resolved') AS resolved_clusters,
                    COALESCE(SUM(frequency_count), 0) AS total_reports
                FROM clusters;
                """
            )
            cluster_stats = cur.fetchone() or {}

            cur.execute(
                """
                SELECT COUNT(*) AS active_work_orders
                FROM work_orders
                WHERE status <> 'Resolved';
                """
            )
            wo_stats = cur.fetchone() or {}

    return {
        "total_clusters": int(cluster_stats.get("total_clusters", 0)),
        "active_clusters": int(cluster_stats.get("active_clusters", 0)),
        "resolved_clusters": int(cluster_stats.get("resolved_clusters", 0)),
        "total_reports": int(cluster_stats.get("total_reports", 0)),
        "active_work_orders": int(wo_stats.get("active_work_orders", 0)),
    }


@app.post("/api/uploads/photo")
async def upload_photo(file: UploadFile = File(...)):
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Unsupported image type. Use JPG, PNG, or WEBP.",
        )

    ext = ALLOWED_IMAGE_TYPES[file.content_type]
    filename = f"{uuid.uuid4().hex}{ext}"
    filepath = os.path.join(UPLOAD_DIR, filename)

    content = await file.read()
    with open(filepath, "wb") as f:
        f.write(content)

    return {"photo_url": f"{API_BASE}/uploads/{filename}"}


@app.get("/api/dashboard/clusters")
def get_clusters(
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
):
    conditions = []
    params = []

    if category and category != "All":
        conditions.append("LOWER(category) = LOWER(%s)")
        params.append(category)

    if status and status != "All":
        conditions.append("LOWER(status) = LOWER(%s)")
        params.append(status)

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    query = f"""
        SELECT
            cluster_id,
            category,
            latitude,
            longitude,
            frequency_count,
            first_reported_at,
            urgency_score,
            status
        FROM clusters
        {where_clause}
        ORDER BY urgency_score DESC, cluster_id ASC;
    """

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()

    for r in rows:
        if isinstance(r["first_reported_at"], datetime):
            r["first_reported_at"] = r["first_reported_at"].isoformat()

    return {"clusters": rows}


@app.get("/api/export/clusters.csv")
def export_clusters_csv(
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
):
    data = get_clusters(category=category, status=status)
    headers = [
        "cluster_id",
        "category",
        "latitude",
        "longitude",
        "frequency_count",
        "first_reported_at",
        "urgency_score",
        "status",
    ]
    return build_csv_response(headers, data["clusters"], "civicpulse_clusters.csv")


@app.get("/api/clusters/{cluster_id}/reports")
def get_cluster_reports(cluster_id: int):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT cluster_id FROM clusters WHERE cluster_id = %s;",
                (cluster_id,),
            )
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Cluster not found")

            cur.execute(
                """
                SELECT
                    report_id,
                    cluster_id,
                    category,
                    description,
                    latitude,
                    longitude,
                    photo_url,
                    created_at
                FROM reports
                WHERE cluster_id = %s
                ORDER BY created_at DESC, report_id DESC;
                """,
                (cluster_id,),
            )
            rows = cur.fetchall()

    for r in rows:
        if isinstance(r["created_at"], datetime):
            r["created_at"] = r["created_at"].isoformat()

    return {"cluster_id": cluster_id, "reports": rows}


@app.post("/api/reports")
def create_report(report: ReportCreate):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT cluster_id, category, frequency_count, first_reported_at
                FROM clusters
                WHERE status <> 'Resolved'
                  AND LOWER(category) = LOWER(%s)
                  AND ST_DWithin(
                      geom,
                      ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
                      %s
                  )
                ORDER BY ST_Distance(
                    geom,
                    ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography
                ) ASC
                LIMIT 1;
                """,
                (
                    report.category,
                    report.longitude,
                    report.latitude,
                    RADIUS_METRES,
                    report.longitude,
                    report.latitude,
                ),
            )
            matched = cur.fetchone()

            if matched:
                new_freq = matched["frequency_count"] + 1
                new_score = compute_urgency(
                    matched["category"], new_freq, matched["first_reported_at"]
                )
                cur.execute(
                    """
                    UPDATE clusters
                    SET frequency_count = %s, urgency_score = %s
                    WHERE cluster_id = %s
                    RETURNING
                        cluster_id, category, latitude, longitude,
                        frequency_count, first_reported_at, urgency_score, status;
                    """,
                    (new_freq, new_score, matched["cluster_id"]),
                )
                target_cluster = cur.fetchone()
                action = "clustered_into_existing"
            else:
                created_dt = datetime.now(timezone.utc)
                init_score = compute_urgency(report.category, 1, created_dt)
                cur.execute(
                    """
                    INSERT INTO clusters (
                        category, latitude, longitude, geom,
                        frequency_count, first_reported_at, urgency_score, status
                    )
                    VALUES (
                        %s, %s, %s,
                        ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
                        1, %s, %s, 'Open'
                    )
                    RETURNING
                        cluster_id, category, latitude, longitude,
                        frequency_count, first_reported_at, urgency_score, status;
                    """,
                    (
                        report.category,
                        report.latitude,
                        report.longitude,
                        report.longitude,
                        report.latitude,
                        created_dt,
                        init_score,
                    ),
                )
                target_cluster = cur.fetchone()
                action = "created_new_cluster"

            cur.execute(
                """
                INSERT INTO reports (
                    cluster_id, category, description,
                    latitude, longitude, geom, photo_url
                )
                VALUES (
                    %s, %s, %s,
                    %s, %s,
                    ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
                    %s
                );
                """,
                (
                    target_cluster["cluster_id"],
                    report.category,
                    report.description,
                    report.latitude,
                    report.longitude,
                    report.longitude,
                    report.latitude,
                    report.photo_url,
                ),
            )
        conn.commit()

    if isinstance(target_cluster["first_reported_at"], datetime):
        target_cluster["first_reported_at"] = target_cluster["first_reported_at"].isoformat()

    return {
        "tracking_id": f"CP-{100 + target_cluster['cluster_id']}-{target_cluster['frequency_count']}",
        "action": action,
        "cluster": target_cluster,
    }


@app.get("/api/work-orders")
def list_work_orders():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    w.work_order_id,
                    w.cluster_id,
                    c.category,
                    c.urgency_score,
                    w.assigned_crew,
                    w.notes,
                    w.status,
                    w.created_at,
                    w.updated_at
                FROM work_orders w
                JOIN clusters c ON c.cluster_id = w.cluster_id
                ORDER BY w.work_order_id DESC;
                """
            )
            rows = cur.fetchall()

    for r in rows:
        for field in ("created_at", "updated_at"):
            if isinstance(r[field], datetime):
                r[field] = r[field].isoformat()

    return {"work_orders": rows}


@app.get("/api/export/work-orders.csv")
def export_work_orders_csv():
    data = list_work_orders()
    headers = [
        "work_order_id",
        "cluster_id",
        "category",
        "urgency_score",
        "assigned_crew",
        "notes",
        "status",
        "created_at",
        "updated_at",
    ]
    return build_csv_response(headers, data["work_orders"], "civicpulse_work_orders.csv")


@app.post("/api/work-orders")
def create_work_order(
    payload: WorkOrderCreate,
    authorization: str | None = Header(default=None),
):
    principal = require_session(authorization)
    require_planner(principal["role"])
    now_utc = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT cluster_id FROM clusters WHERE cluster_id = %s;",
                (payload.cluster_id,),
            )
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Cluster not found")

            cur.execute(
                """
                INSERT INTO work_orders (
                    cluster_id, assigned_crew, notes, status, created_at, updated_at
                )
                VALUES (%s, %s, %s, 'Assigned', %s, %s)
                RETURNING
                    work_order_id, cluster_id, assigned_crew, notes, status, created_at, updated_at;
                """,
                (payload.cluster_id, payload.assigned_crew.strip(), payload.notes, now_utc, now_utc),
            )
            wo = cur.fetchone()

            cur.execute(
                "UPDATE clusters SET status = 'Assigned' WHERE cluster_id = %s;",
                (payload.cluster_id,),
            )
        conn.commit()

    for field in ("created_at", "updated_at"):
        if isinstance(wo[field], datetime):
            wo[field] = wo[field].isoformat()

    return {"work_order": wo}


@app.patch("/api/work-orders/{work_order_id}/status")
def update_work_order_status(
    work_order_id: int,
    payload: WorkOrderStatusUpdate,
    authorization: str | None = Header(default=None),
):
    principal = require_session(authorization)
    require_planner(principal["role"])
    if payload.status not in ALLOWED_WORK_ORDER_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status. Allowed: {sorted(ALLOWED_WORK_ORDER_STATUSES)}",
        )

    now_utc = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE work_orders
                SET status = %s, updated_at = %s
                WHERE work_order_id = %s
                RETURNING
                    work_order_id, cluster_id, assigned_crew, notes, status, created_at, updated_at;
                """,
                (payload.status, now_utc, work_order_id),
            )
            wo = cur.fetchone()
            if not wo:
                raise HTTPException(status_code=404, detail="Work order not found")

            cur.execute(
                "UPDATE clusters SET status = %s WHERE cluster_id = %s;",
                (payload.status, wo["cluster_id"]),
            )
        conn.commit()

    for field in ("created_at", "updated_at"):
        if isinstance(wo[field], datetime):
            wo[field] = wo[field].isoformat()

    return {"work_order": wo}
