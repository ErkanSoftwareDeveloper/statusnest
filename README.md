# StatusNest

StatusNest checks websites every five minutes and groups consecutive failures into a single incident. When the next check succeeds, the worker closes the incident and keeps the full check history.

**v0.1.0** · Backend MVP · [MIT license](LICENSE)

## Run locally

Install Docker with Compose. Copy [.env.example](.env.example) to `.env` and fill in the values below. The MySQL container also needs the four `MYSQL_*` entries shown here.

```dotenv
JWT_SECRET_KEY=replace_with_generated_key
MYSQL_ROOT_PASSWORD=replace_with_root_password
MYSQL_DATABASE=statusnest
MYSQL_USER=statusnest
MYSQL_PASSWORD=replace_with_app_password
DATABASE_URL=mysql+asyncmy://statusnest:replace_with_app_password@db:3306/statusnest
DATABASE_SYNC_URL=mysql+pymysql://statusnest:replace_with_app_password@db:3306/statusnest
CELERY_BROKER_URL=redis://redis:6379/0
```

Use the same application password in both database URLs and `MYSQL_PASSWORD`. Generate separate values for the signing key and passwords, for example with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep `.env` out of Git.

```bash
docker compose up --build -d
docker compose ps
```

Once MySQL is ready, apply the migrations and check both the API and database connection.

```bash
docker compose exec api alembic upgrade head
curl http://localhost:8000/health
curl http://localhost:8000/health/db
```

## Try a monitor

1. Open the [API docs](http://localhost:8000/docs). Create an account at `POST /auth/register` and sign in at `POST /auth/login`.
2. Authenticate with the returned bearer token. Send the JSON below to `POST /monitors`.
3. Use the returned ID in `POST /monitors/{monitor_id}/check` to run a check immediately.

```json
{
  "name": "Example",
  "url": "https://example.com/"
}
```

| Request | Result |
| --- | --- |
| `GET /monitors` | Monitors belonging to the signed-in user |
| `GET /monitors/{monitor_id}/checks` | Individual check results |
| `GET /monitors/{monitor_id}/stats` | Availability and response statistics |
| `GET /monitors/{monitor_id}/incidents` | Open and resolved incidents |

You can delete a monitor until it has check or incident history. After that, deletion returns HTTP 409. Send `{"is_active": false}` to `PATCH /monitors/{monitor_id}` to stop scheduled checks and keep the history.

## How scheduled checks work

[Celery Beat](app/worker.py) queues a scheduling task through Redis every five minutes. The [worker](app/tasks.py) reads the active monitor IDs from MySQL and queues one task per monitor.

Each task performs the HTTP request before locking the monitor row. This keeps the network wait outside the write transaction. The worker then saves the result and updates the incident in that transaction. If the URL changed during the request, the worker discards the result. A manual check reports HTTP 409 in this case.

| Check | Incident before the check | Action |
| --- | --- | --- |
| Failed | None open | Open an incident |
| Failed | Open | Keep the same incident open |
| Successful | Open | Record the recovery time |
| Successful | None open | Save only the check result |

## Tests

In an activated Python virtual environment, run

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -v
```

The tests use SQLite and simulated HTTP responses. They cover URL validation, monitor ownership, uptime calculations, incident handling and edits during a check. They run without MySQL or Redis.

## Deployment limits

This version is intended for local development. The [checker](app/services/checker.py) validates target URLs, disables redirects and counts HTTP 200–399 responses as available. Review outbound network restrictions, rate limits and secrets before exposing it to public traffic. The local Compose configuration publishes MySQL on port 3306.
