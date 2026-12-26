# Kudos

An employee recognition dashboard built from the [approved specification](SPECIFICATION.md). Employees can thank a colleague, browse the team feed and search by name. Moderators can hide, restore or permanently clear a message and review past actions. Only the source code is public.

## Run locally

Tested with Python 3.12 and PostgreSQL 16. Use a fresh PostgreSQL database owned by your development role. The example assumes PostgreSQL client tools and a local server. Replace the example connection values before sourcing them. For a local Unix socket, use its directory as PGHOST.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
# Edit .env for your PostgreSQL installation, then:
set -a; source .env; set +a
createdb "$PGDATABASE"  # skip if already created
python manage.py migrate
read -rs -p 'Choose a demo password: ' DEMO_PASSWORD
DEMO_PASSWORD="$DEMO_PASSWORD" python manage.py demo
unset DEMO_PASSWORD
python manage.py runserver
```

Visit http://127.0.0.1:8000. Sign in as **maya**, choose **sam**, and send a thank-you. Sign out and sign in as **jo** with the same demo password. Choose **Review visible**, expand **Moderate**, enter a reason and hide the post. Switch to **Review hidden** to restore it. The demo command only creates missing accounts. Never use it on production data.

## How requests work

1. Django authenticates the session and verifies CSRF tokens. Only the moderators group receives the dedicated moderation permission in the demo.
2. [The browser](kudos/static/app.js) keeps the same UUID when retrying an unchanged draft. [The submission service](kudos/services.py) locks the sender row and checks the UUID before counting posts. This prevents a lost response from consuming a second quota slot. A different UUID with identical text to the same recipient within one minute is rejected.
3. A rolling window allows five posts in any 60 seconds, avoiding bursts across clock-minute boundaries. The sender index limits the lookup to five recent rows. Hidden and deleted records still count.
4. [The API](kudos/views.py) orders posts by timestamp, breaking ties by ID. Signed cursors resume after the last displayed pair rather than skipping a fixed number of rows. Refresh to see new posts.
5. A moderator supplies the last event ID they saw. The service locks the post and rejects stale decisions. State and history commit together. Deleting clears the message from the live row, not historical backups; metadata and audit events remain.

## Verify

The PostgreSQL test role needs permission to create a temporary test database. Browser testing is opt-in.

```bash
python manage.py test
python -m pip install playwright
python -m playwright install chromium
BROWSER_TESTS=1 python manage.py test
```

[Backend tests](kudos/tests.py) cover concurrency, input limits, rate expiry, pagination, authorization and audit rollback. [The browser test](kudos/test_browser.py) exercises two employees and a moderator, including a dropped response, keyboard selection, plain-text rendering and a 320px viewport.

## Deployment checklist

Set DEBUG=0, a unique random SECRET_KEY, comma-separated ALLOWED_HOSTS and private PostgreSQL credentials via environment variables. Use HTTPS and a production WSGI/ASGI server, configure trusted proxy handling if needed, run migrations and collectstatic, serve static files separately and run manage.py check --deploy. Replace the process-local login throttle cache with a shared atomic cache for multiple workers. Restrict database access, agree audit/backup retention, and test backup restoration. Never publish credentials or employee records.
