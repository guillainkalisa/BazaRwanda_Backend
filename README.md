# Baza Rwanda — backend

The API behind [Baza Rwanda](../BazaRwanda_Frontend), the place where Rwandans ask how things
work, where to go and which steps to take. Django, Django REST Framework and PostgreSQL.

It implements the contract the frontend was built against
(`BazaRwanda_Frontend/docs/api-contract.md`): the same addresses, the same JSON.

## Start in five minutes

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt

python manage.py devdb                 # starts a private PostgreSQL and prints DATABASE_URL
cp .env.example .env                   # paste the DATABASE_URL line into it
python manage.py migrate
python manage.py seed --demo           # topics and sample data (development only)
python manage.py runserver 8010
```

Then, in the frontend, put `VITE_BACKEND_HOST=http://localhost:8010` in `.env.local`.
Sample accounts all use the password `password123`: `demo@`, `aline@`, `eric@`, `desk@`
and `admin@bazarwanda.test` (moderator, and may open `/admin`).

## Every day

| Command | What it does |
|---|---|
| `./check` | Everything to run before a push: lint, formatting, migrations, tests |
| `python manage.py test tests` | Runs the tests |
| `ruff check . && ruff format --check .` | Lint and formatting |
| `python manage.py devdb` / `devdb --stop` | Start or stop the development database |
| `python manage.py seed` | Creates the ten topics (safe anywhere, safe to repeat) |
| `python manage.py createsuperuser` | A first moderator for a real installation |

## Documentation

- [docs/architecture.md](docs/architecture.md): how the code is organised and why
- [docs/api.md](docs/api.md): every address, and where it differs from the contract
- [docs/development.md](docs/development.md): setup, tests, working with the frontend
- [docs/deployment.md](docs/deployment.md): what a production installation needs
- [docs/changelog.md](docs/changelog.md): what changed and when
