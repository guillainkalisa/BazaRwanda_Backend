# Development

## Setup

See the README. You need Python 3.12. PostgreSQL does not have to be installed:
`python manage.py devdb` starts a private one inside the project (folder `.pgdata`, never
committed) and prints the `DATABASE_URL` for `.env`. After a restart of the computer, run
`python manage.py devdb` again. If you prefer your own PostgreSQL, put its address in
`DATABASE_URL` instead.

## Settings (`.env`)

| Name | Meaning |
|---|---|
| `DEBUG` | `true` on your machine only |
| `SECRET_KEY` | Required when `DEBUG` is not true |
| `DATABASE_URL` | PostgreSQL address |
| `ALLOWED_HOSTS` | Names this server answers to (production) |
| `FRONTEND_ORIGINS` | Sites allowed to call the API from a browser; the first receives Google sign-ins |
| `SITE_URL` | Public address of the site, for link previews and the sitemap. Default: the first of `FRONTEND_ORIGINS` |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Switch Google sign-in on |
| `THROTTLE_ANON`, `_USER`, `_LOGIN`, `_SIGNUP`, `_WRITE` | Request limits, e.g. `120/min` |

## Tests

```bash
python manage.py test tests            # everything
python manage.py test tests.test_answers
```

Tests create and remove their own database on the same PostgreSQL server. Each area has one
file; `tests/base.py` gives every test three people (a member, a verified professional, a
moderator), two topics and `as_user()` to act as one of them.

Before every push: `./check` (lint, formatting, missing migrations, tests). CI on GitHub runs
the same checks on every push and pull request.

## With the frontend

1. Start this backend on a port, for example `python manage.py runserver 8010`.
2. Make sure the frontend's address is in `FRONTEND_ORIGINS` (default `http://localhost:5173`).
3. In the frontend's `.env.local`: `VITE_BACKEND_HOST=http://localhost:8010`, and set the
   `VITE_FEATURE_*` flags to `true`: this backend has all of them.

To try the pages for link previews, `SITE_URL` must be the address the frontend really runs
on, and the frontend needs `VITE_PROXY_QUESTION_PAGES=true`. Then
`curl http://localhost:5173/questions/1` shows what WhatsApp and Google receive.

To start again from clean sample data: `python manage.py flush --no-input && python manage.py seed --demo`.

## Changing what is stored

Edit `baza/models.py`, then `python manage.py makemigrations` and commit the new migration
with the change. CI fails when a migration is missing.

## Staff site

`/admin` is for topics (name and description in three languages, order), badges (`Badge` on a user) and moderators
(`is_moderator`). `is_staff` lets someone open `/admin` itself.
