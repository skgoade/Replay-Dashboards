# Replay Dashboards

Coach intelligence dashboard + public lobby leaderboard for Replay Baseball.

Reads live from Cloud SQL `PlayerDev` (Blast, HitTrax, VALD, HEAT assessments). No separate ETL.

## Surfaces

| Path | Audience | Notes |
|------|----------|--------|
| `/coach/` | Staff | Password-gated (`COACH_DASHBOARD_PASSWORD`) |
| `/board/` | Lobby TV | Public, auto-rotating leaderboard |
| `/health` | Ops | Liveness |

## Live (Cloud Run)

- Service: `https://replay-dashboards-gyhwqhslwq-uk.a.run.app`
- Board: https://replay-dashboards-gyhwqhslwq-uk.a.run.app/board/
- Coach: https://replay-dashboards-gyhwqhslwq-uk.a.run.app/coach/

Coach auth is open until you attach `COACH_DASHBOARD_PASSWORD` (and ideally `FLASK_SECRET_KEY`) via Secret Manager.

## Local run

```bash
# From repo root, with Cloud SQL Auth Proxy on 3306 and env set:
set DB_HOST=127.0.0.1
set DB_USER=...
set DB_PASS=...
set DB_NAME_PROD=PlayerDev
set COACH_DASHBOARD_PASSWORD=changeme

cd backend
pip install -r requirements.txt
python main.py
```

Open http://127.0.0.1:8080/coach/ and http://127.0.0.1:8080/board/

## Deploy (Cloud Run)

```bash
# Create secrets once:
#   COACH_DASHBOARD_PASSWORD, FLASK_SECRET_KEY
# Reuses DB_HOST / DB_USER / DB_PASS / DB_NAME_PROD

gcloud builds submit --config cloudbuild.yaml .
```

Lobby TV: open the service URL `/board/` in fullscreen/kiosk mode.
