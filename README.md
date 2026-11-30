# Aagman

Aagman is a voice-first reception kiosk for organisations in India. It includes a touch-friendly React kiosk, Hindi/Marathi/English speech support, a Flask API, staff tools, ticket tracking, and a local demo history.

## Run the complete demo with Docker

Requirements: Docker Desktop with Docker Compose.

```powershell
docker compose up --build
```

Open [http://localhost:3000](http://localhost:3000). The container builds the React kiosk, starts Flask with Socket.IO, creates the SQLite database, and seeds demo entries on first startup. No `.env` file or API key is required. Demo sign-in credentials are `admin / admin123`, `receptionist / front123`, and `staff / staff123`; change them before exposing this demo to a network. The SQLite database persists in a Docker volume. Stop the app with `Ctrl+C`; run `docker compose down` to stop and remove its container.

The Docker files are an optional local/demo path. The existing Vercel build and routing configuration remain unchanged.

## Run locally

Requirements: Node.js 20+ and Python 3.10+.

```powershell
npm install
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:FLASK_APP = "backend:create_app"
python -m flask seed
```

Open two PowerShell windows from the project folder. In the first, start the API:

```powershell
$env:FLASK_APP = "backend:create_app"
python -m flask run --port 5000
```

In the second, start the kiosk:

```powershell
npm run dev -- --host 0.0.0.0 --port 5177 --strictPort
```

Open http://localhost:5177. The Vite development server proxies `/api` to port 5000. `run-local.ps1` can start both services for local-network testing.

The demo seed creates known demo accounts: `admin / admin123`, `receptionist / front123`, and `staff / staff123`. The Department Staff demo account is scoped to Admissions Office. Do not use these credentials on a public deployment.

## Build check

```powershell
npm run build
```

## Deploy to Vercel

The repository is configured as a Vercel Flask project. The Vite build writes static kiosk files into `public/`; Flask runs as a Python Function from `api/index.py`. Vercel serves the built frontend assets and routes API requests to Flask.

The production API needs persistent PostgreSQL storage because Vercel function files are temporary. Before deployment, create a hosted PostgreSQL database and set these Vercel Project Settings environment variables for Preview and Production:

- `DATABASE_URL`: PostgreSQL connection URL.
- `SECRET_KEY`: a long random secret.
- `JWT_SECRET_KEY`: a different long random secret.
- `RETENTION_DAYS`: optional; defaults to `365`.
- `VITE_PUBLIC_TRACKING_URL`: optional public site origin used in ticket QR links; it defaults to the deployed site origin.
- `LLM_API_URL` and `LLM_API_KEY`: optional classification and summarisation provider.

Generate secrets locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Never commit `.env` files or production credentials. The app intentionally refuses to start on Vercel with development secrets or SQLite.

Push this repository to GitHub, then import it at [vercel.com/new](https://vercel.com/new). Keep the detected Flask preset. The build command is `npm run build`; dependencies are read from root `requirements.txt` and `package.json`. Python is pinned to 3.12 in `pyproject.toml`.

Initialize the database once from a local PowerShell session with Python dependencies installed. Use your hosted database URL and unique passwords for all three seeded accounts; this command creates demo visitor data as well as accounts and departments:

```powershell
$env:DATABASE_URL = "<hosted PostgreSQL URL>"
$env:FLASK_APP = "backend:create_app"
$env:BOOTSTRAP_ADMIN_PASSWORD = "<unique strong password>"
$env:BOOTSTRAP_RECEPTIONIST_PASSWORD = "<unique strong password>"
$env:BOOTSTRAP_STAFF_PASSWORD = "<unique strong password>"
python -m pip install -r requirements.txt
python -m flask seed
```

The default demo passwords in the local seed are public and must never be used on a public deployment. Set the three bootstrap password variables before seeding production; existing accounts are not overwritten by a later seed. The admin dashboard is available at `/?admin`; it is deliberately not linked from the visitor kiosk header.

Vercel production refreshes staff requests through authenticated API polling. Local development uses Socket.IO. The Past entries panel includes demo-only browser records and places new registrations at the top; visitor records are stored in PostgreSQL when the API is configured.

## Voice and kiosk behavior

The browser Speech Recognition API is used when available, with `hi-IN`, `mr-IN` and `en-IN` recognition and speech output. Microphone access requires a supported browser and a secure context (localhost or HTTPS). Visitors can type if speech recognition is unavailable. The kiosk validates Indian mobile numbers, keeps confirmed answers during retries, lets visitors correct name, number, and purpose, and submits registrations only after confirmation. The organisation selector changes the available departments. A successful visit resets after 30 seconds.

The Past entries panel starts with demo visitors and shows new registrations at the top. That kiosk history is stored in the current browser; the staff dashboard uses the Flask database API.

## API overview

- `POST /api/staff/login` issues a JWT. Staff routes enforce role and department scope.
- `GET /api/staff/requests` supports date, department, purpose, status and search filters.
- `GET /api/staff/requests/<id>` returns request history and audit entries.
- `PATCH /api/staff/requests/<id>`, `POST .../decision`, and `POST .../forward` update requests and record edits.
- `GET /api/admin/stats`, `/api/admin/report.csv`, `/api/admin/audit`, and `/api/admin/staff` provide reports and admin views.
- `/api/kiosk/classify`, `/summarise`, `/register`, and `/staff-alert` support the kiosk workflow.
- `flask purge-retention` removes records older than the configured retention period.

## Flow checks

```powershell
python -m unittest backend.test_flows -v
```

The checks cover a confirmed registration, invalid number correction, staff escalation, mixed-language classification, and confirmation gating. Install `backend/requirements.txt` first.
