# CivicPulse

CivicPulse is a geospatial reporting portal for local infrastructure issues. Citizens submit reports with coordinates and optional photographs. The backend groups nearby reports into clusters and calculates urgency scores. Planners manage work orders, while Administrators have read-only system and user monitoring.

## Technology

- Python with FastAPI
- PostgreSQL with PostGIS
- Psycopg
- HTML, CSS, JavaScript, and Leaflet

## Prerequisites

- Python 3.10 or later
- PostgreSQL with PostGIS enabled
- A database containing the `clusters`, `reports`, and `work_orders` tables

The project currently does not include a complete database migration or schema initialization script. The backend creates the `users` table if needed, but the other application tables must already exist.

## Local setup

From the project directory, create and activate a virtual environment, then install the Python dependencies:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Set `DATABASE_URL` in the PowerShell session to the connection string for a local or test database. Set `API_BASE` to `http://127.0.0.1:8000` for local use. Do not commit real connection details.

To provision the initial Admin account, configure `ADMIN_EMAIL` and `ADMIN_PASSWORD` locally before startup. The password must be at least 12 characters. Do not place the password in source control or screenshots.

Start the backend:

```powershell
Set-Location backend
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

With the backend running, open `frontend/index.html` in a browser. The frontend connects to the API at `http://127.0.0.1:8000`.

## Roles

- **Citizen:** submits infrastructure reports and optional photographs.
- **Planner:** creates work orders and updates their status.
- **Admin:** views system status and user records; Admin access does not grant Planner work-order permissions.

Citizen and Planner demo accounts are seeded for local testing when absent. They are for test environments only and must not be used in a production deployment.

## Documentation

- [System implementation and testing chapter](./CivicPulse_Chapter_3.md)
- [Word version of Chapter 3](./CivicPulse_Chapter_3.docx)

## Security notes

- `DATABASE_URL` is required at runtime; no database password is stored in this repository.
- Keep uploaded photos, local database files, virtual environments, and editor-specific settings out of commits.
- Use a dedicated test database for demonstrations. Do not connect this project to production data without a security and deployment review.
