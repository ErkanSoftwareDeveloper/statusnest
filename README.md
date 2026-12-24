# StatusNest

StatusNest checks websites every five minutes and groups consecutive failures into a single incident. When the next check succeeds, the worker closes the incident and keeps the full check history.

**v0.1.0** · Backend MVP · [MIT license](LICENSE)

## Accounts and sign-in

New passwords need at least 12 characters, five different ones, and must not contain the name part of the email address. Existing accounts keep their passwords.

After 5 failed sign-ins for one account from one address, or 20 from one address, `POST /auth/login` returns 429 with `Retry-After` for up to 15 minutes. Counters are held in the API process: they reset on restart and are not shared between several instances. Behind a reverse proxy, configure Uvicorn's `--forwarded-allow-ips` so clients are not all seen as the proxy.

## Run locally

Install Docker with Compose. Copy [.env.example](.env.example) to `.env` and replace the placeholder values.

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
| `GET /monitors/{monitor_id}/checks` | Check results, newest first. Page with `limit` (up to 1000, the default) and `offset` |
| `GET /monitors/{monitor_id}/stats` | Availability and response statistics |
| `GET /monitors/{monitor_id}/incidents` | Open and resolved incidents |

You can delete a monitor until it has check or incident history. After that, deletion returns HTTP 409. Send `{"is_active": false}` to `PATCH /monitors/{monitor_id}` to stop scheduled checks and keep the history.

## How scheduled checks work

[Celery Beat](app/worker.py) queues a scheduling task through Redis every five minutes. The [worker](app/tasks.py) reads the active monitor IDs from MySQL and queues one task per monitor.

The [checker](app/services/checker.py) resolves the hostname once, rejects non-public addresses and connects to an address it has validated. It does not follow redirects and reads at most 1 MiB of a response.

Each task performs the HTTP request before locking the monitor row. This keeps the network wait outside the write transaction. The worker then saves the result and updates the incident in that transaction. If the URL changed during the request, the worker discards the result. A manual check reports HTTP 409 in this case.

| Check | Incident before the check | Action |
| --- | --- | --- |
| Failed | None open | Open an incident |
| Failed | Open | Keep the same incident open |
| Successful | Open | Record the recovery time |
| Successful | None open | Save only the check result |

## Tests

Create a virtual environment and run the test suite.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -v
```

The tests use SQLite and simulated HTTP responses. They cover URL validation, monitor ownership, uptime calculations, incident handling and edits during a check. They run without MySQL or Redis.

Locking tests in [tests/test_mysql.py](tests/test_mysql.py) need a migrated database and are skipped unless `MYSQL_TEST_URL` is set. CI runs them against MySQL 8.4, checks that the migrations match the models and starts the Compose stack.

## Deployment limits

This version is intended for local development. The [checker](app/services/checker.py) validates target addresses, disables redirects and counts HTTP 200–399 responses as available. Review outbound network restrictions, rate limits and secrets before exposing it to public traffic. The local Compose configuration publishes MySQL on port 3306 of the loopback interface only.
