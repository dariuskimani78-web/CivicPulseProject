# CivicPulse

CivicPulse is a web application for reporting and managing local infrastructure faults. Citizens submit geolocated reports with descriptions and optional photographs. Nearby reports are grouped into incident clusters, and planners manage work orders. Administrators have a separate, read-only monitoring view.

## Source files

- `backend/main.py` — FastAPI backend, authentication, report processing, incident clustering, and work-order endpoints.
- `frontend/index.html` — browser interface for citizens, planners, and administrators.

## Requirements

- Python 3.10 or later
- PostgreSQL with PostGIS
- A database with the `clusters`, `reports`, and `work_orders` tables. The backend creates the `users` table if needed; database migrations for the other tables are not included.

Install the backend packages:

```powershell
python -m pip install fastapi "uvicorn[standard]" "psycopg[binary]" python-multipart
```

## Run locally

Set `DATABASE_URL` in PowerShell to a local or test database connection string. To provision an initial Admin account, also set `ADMIN_EMAIL` and `ADMIN_PASSWORD`; the password must be at least 12 characters. Keep credentials out of source control.

From the project directory:

```powershell
Set-Location backend
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Open `frontend/index.html` in a browser. The frontend connects to the API at `http://127.0.0.1:8000`.

## Roles

- **Citizen:** signs in and submits infrastructure reports.
- **Planner:** manages work orders and updates their status.
- **Admin:** views system summaries and user records; Admin access does not grant Planner work-order permissions.

Use dedicated test data for demonstrations. Demo accounts are for local testing only, not production. Automated tests and database migrations are not included in this repository.
