# Fika API (back end)

The Flask API behind the Fika school transport app. It answers the contract
in [`../api/openapi.yaml`](../api/openapi.yaml), which the React front end in
`../frontend` already speaks.

**Built so far (module 1): accounts and signing in.** All 13 Auth endpoints:
log in, the refresh cookie, log out, sign up, email confirmation, Google
sign-in, password reset, and the signed-in account (`/me`). Also ready for
the next modules: photo uploads (Pillow, signed URLs) and structured logs. The checklist
of what's left is in [`../api/README.md`](../api/README.md).

---

## Tools

| Tool | What it's for |
|---|---|
| Python 3.10+ | The language |
| [Pipenv](https://pipenv.pypa.io) | Installs the packages into the project's own environment; `Pipfile.lock` pins exact versions |
| [Flask](https://flask.palletsprojects.com) 3.1 | The web framework (app factory, blueprints) |
| PostgreSQL 16 | The database, in development and production |
| [SQLAlchemy](https://www.sqlalchemy.org) 2 + Flask-SQLAlchemy | Tables as Python classes (`app/models/`) |
| [Alembic](https://alembic.sqlalchemy.org) via Flask-Migrate | Database changes as versioned scripts (`migrations/`) |
| psycopg 3 | The PostgreSQL driver |
| Flask-JWT-Extended | Access tokens (JWT) |
| [marshmallow](https://marshmallow.readthedocs.io) 4 | Checking request bodies, with the front end's messages |
| Flask-Limiter | Slows down repeated sign-in attempts (429) |
| Flask-Cors | Only Fika's own address may call the API from a browser |
| google-auth | Checking Google's ID tokens |
| [Pillow](https://python-pillow.org) | Checking and cleaning uploaded photos (`app/photos.py`) |
| [structlog](https://www.structlog.org) | Structured logs: readable in development, JSON in production (`app/logs.py`) |
| pytest + jsonschema | Tests, and checking answers against the contract |
| [Ruff](https://docs.astral.sh/ruff/) | Lint and formatting |
| gunicorn | Serving the API in production |

---

## Getting started (WSL / Ubuntu)

**1. PostgreSQL and Pipenv**, once per computer:

```bash
sudo apt update
sudo apt install -y postgresql pipenv
sudo service postgresql start          # WSL doesn't start it by itself
sudo -u postgres psql -c "CREATE USER fika WITH PASSWORD 'fika' CREATEDB;"
sudo -u postgres psql -c "CREATE DATABASE fika OWNER fika;"
sudo -u postgres psql -c "CREATE DATABASE fika_test OWNER fika;"
```

`fika` / `fika` is only for your own computer. Production gets its own user
and a strong password.

**2. Python packages**, with Pipenv:

```bash
cd ~/Fika/backend
pipenv install --dev                   # reads Pipfile.lock; --dev adds pytest and ruff
```

Pipenv keeps the packages in their own environment. Run commands in it with
`pipenv run <command>`, or open a shell inside it with `pipenv shell` (leave
with `exit`); the commands below assume `pipenv shell`. Pipenv also loads
`.env` by itself.

**3. Settings:** copy the example and give it two secret keys:

```bash
cp .env.example .env
pipenv run python -c "import secrets; print(secrets.token_urlsafe(48))"   # twice
```

Paste the two values into `SECRET_KEY` and `JWT_SECRET_KEY` in `.env`.
`.env` is in `.gitignore`: never commit it.

**4. Create the tables and the sample accounts:**

```bash
flask db upgrade      # runs the scripts in migrations/
flask seed            # the four sample accounts, password Fika2026!
```

**5. Run it:**

```bash
flask run --debug     # http://localhost:5000/api/v1/health → {"status": "ok"}
```

### Running the front end against it

In another terminal:

```bash
cd ~/Fika/frontend
echo "VITE_API_URL=/api/v1" > .env.local
npm run dev
```

Vite passes `/api` on to Flask on port 5000, so the front end and the API
share one address, which the refresh cookie needs. Log in with a sample
account. Only sign-in works for now: the other screens show an error until
their endpoints exist. Delete `.env.local` to go back to the mock server.

**Emails** (confirmation and password-reset links) are printed in the
terminal running Flask. Copy the link into the browser.

---

## Commands

Inside `pipenv shell`, or with `pipenv run` in front. The Pipfile has
shortcuts too: `pipenv run dev`, `test`, `lint`, `format`, `migrate`, `seed`.

| Command | What it does |
|---|---|
| `pipenv install --dev` | Installs exactly what `Pipfile.lock` lists (after a pull, too) |
| `pipenv install <package>` | Adds a package to the Pipfile and the lock (`--dev` for a tool). Commit both files |
| `flask run --debug` | Runs the API on port 5000, reloading on save |
| `pytest` | Runs every test, on the `fika_test` database |
| `ruff check .` / `ruff format .` | Lint / format |
| `flask db migrate -m "what changed"` | After changing a model: writes a new migration script. Read it before committing. |
| `flask db upgrade` | Applies new migration scripts to the database |
| `flask db downgrade` | Undoes the last one |
| `flask db check` | Fails if the models and the migrations disagree |
| `flask seed` | Adds the sample accounts (development only; safe to run twice) |

Testing the whole journey in a browser, from `frontend/`:

```bash
VITE_API_URL=/api/v1 npm run test:e2e -- e2e/sign-in.spec.js
```

---

## How it's built

```
backend/
├── Pipfile, Pipfile.lock   Packages (Pipenv) and their exact versions
├── wsgi.py                 Entry point (flask run, gunicorn wsgi:app)
├── app/
│   ├── __init__.py         create_app(): settings, extensions, blueprints
│   ├── config.py           Settings per FIKA_ENV (development, testing, production)
│   ├── extensions.py       db, migrate, jwt, cors, limiter
│   ├── errors.py           ApiError and the one error format
│   ├── security.py         role_required, the X-Fika-Client check, JWT answers
│   ├── validation.py       Kenyan phone numbers, emails, passwords, names
│   ├── mail.py             Emails (terminal in development; Brevo later)
│   ├── clock.py            now(), in UTC
│   ├── logs.py             Structured logs: request id, timing, user id
│   ├── photos.py           Checking, cleaning and signing photos (Pillow)
│   ├── storage.py          Where uploaded files are kept (a folder for now)
│   ├── files/              GET /photos/<key>: photos behind signed URLs
│   ├── cli.py              flask seed
│   ├── models/             Tables: users, refresh_tokens, email_tokens
│   └── auth/               The Auth endpoints
│       ├── routes.py       One function per endpoint
│       ├── schemas.py      Request bodies
│       ├── sessions.py     Refresh tokens: start, rotate, revoke; the cookie
│       ├── email_links.py  Confirmation and password-reset links
│       └── google.py       Google ID tokens and the sign-up token
├── migrations/             Alembic scripts, one per database change
└── tests/                  pytest; contract.py checks answers against openapi.yaml
```

**The contract is the rulebook.** Paths, request bodies, status codes,
error codes and messages come from `api/openapi.yaml`. The tests check every
answer's shape against it (`tests/contract.py`), as the front end checks its
mock server. When an endpoint needs to change, change the contract first.

**Errors** always look like
`{"error": {"code": "...", "message": "...", "fields": {...} | null}}`.
Raise `ApiError(status, code, message)` anywhere; invalid bodies become
`422 VALIDATION` with one message per field. Messages for parents, drivers
and the sign-in screens are the front end's Kiswahili translation keys, so
they must match the contract word for word.

**Signing in** follows
[decision 0001](../api/decisions/0001-sign-in-tokens.md):

- The access token is a 15-minute JWT, sent in the `Authorization` header.
- The refresh token is a random string in an HttpOnly cookie
  (`fika_refresh`, `Path=/api/v1/auth`, `SameSite=Strict`). It is stored as
  a SHA-256 hash, so a copy of the database can't sign anyone in.
- Each refresh swaps it for a new one. An old one still works for 30 seconds
  (two tabs opening at once). Used after that, it looks stolen, and every
  token from that log in is revoked.
- Passwords are hashed with scrypt (Werkzeug). An unknown email takes as long
  to check as a wrong password.
- Email links are one-time and stored hashed: 24 hours to confirm an email,
  1 hour to reset a password. A reset signs out every device.
- Opening the confirmation link signs the person in (it sets the refresh
  cookie) and sends them to their home page with `?welcome=1`: no second
  log in.
- The answers never reveal which emails have accounts (log in, resend,
  forgot password).

**Photos** (`app/photos.py`). Children's and drivers' photos go through
Pillow before they are stored: they must really be a JPEG, PNG or WebP
under 5 MB (the front end's messages); they are turned upright, stripped
of EXIF data (a phone photo can carry the GPS position of a child's home),
shrunk to 640 × 640 and saved as WebP, a few dozen KB. They are never
public: answers carry signed URLs (`photo_url(key)`) that work for 6 to 12
hours and stay the same within 6 hours, so browsers can cache them. The
Fleet module (driver photos) and the Parent module (children's photos) use
`save_photo(request.files["photo"], "drivers")` and `photo_url(key)`.
Requests over 6 MB are refused with `413` before they are read.

**Logs** (`app/logs.py`, structlog). Each line is named fields:
`event`, `level`, `timestamp`, and for requests `method`, `path`,
`status`, `duration_ms`, `request_id`, and once signed in `user_id` and
`role`. Development prints them readably (`LOG_FORMAT=console`);
production writes one JSON object per line (`LOG_FORMAT=json`). Every
response carries its `X-Request-ID`, so one failed request can be traced
through all its lines. Log events with `log.info("trip.started",
trip_id=...)`; never log passwords, tokens, cookies, bodies, query strings,
emails or phone numbers (a test checks). Worth an alert in production:
`session.reuse_detected` (a copied refresh cookie) and any `level=error`.

**Who may call what.** Every endpoint except the public sign-in ones uses
`@role_required(Role.PARENT)` (or `DRIVER`, `ADMIN`, or no role for any
signed-in account). A parent or driver will only ever get their own data:
queries filter by `current_user`, never by ids from the request.

**Database conventions.** UUID primary keys; times stored with their time
zone (UTC), shown in Nairobi time by the front end; emails in lower case;
phone numbers as `+2547XXXXXXXX`. Column names are snake_case; the JSON is
camelCase (each model's `to_json()`).

---

## Next modules

Following [`../api/README.md`](../api/README.md):

1. **Admin · Fleet**: trip times, buses, drivers, routes and stops, the
   schedule. The rest needs this data.
2. **Admin · Today**: students, applications, placement, attendance.
3. **Parent**: family, children with photos, the trip, notifications.
4. **Driver**: the day's trips, marks, the boarding check, GPS positions.
5. **Payments and M-Pesa**: fees, Daraja STK push and its callback, reminders.
6. **Reports**: monthly figures from the saved runs.

Each one ports its rules from `frontend/src/lib/` with the same test cases,
and ticks off its endpoints when the front end's e2e journeys pass against
it.
