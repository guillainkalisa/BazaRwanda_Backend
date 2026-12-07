# Deployment

Nothing is deployed yet. This is what a production installation needs.

1. **PostgreSQL** and its address in `DATABASE_URL`. Never `devdb`: it is for development.
2. **Settings:** `SECRET_KEY` (long, random, secret), `ALLOWED_HOSTS`, `FRONTEND_ORIGINS`
   (the real address of the site), `SITE_URL` when it differs from the first of
   `FRONTEND_ORIGINS`, and no `DEBUG`.
3. **Install and prepare:**
   ```bash
   pip install -r requirements.txt
   python manage.py migrate
   python manage.py collectstatic --no-input
   python manage.py seed                # the topics
   python manage.py createsuperuser     # the first moderator
   ```
4. **Run:** `gunicorn config.wsgi --bind 0.0.0.0:8000` behind HTTPS. The proxy must send
   `X-Forwarded-Proto`; plain HTTP is redirected to HTTPS.
5. **Google sign-in (optional):** create an OAuth client at Google, give it the redirect
   address `https://<api host>/api/auth/google/callback`, and set the two `GOOGLE_` values.

Never run `seed --demo` in production: it refuses unless `DEBUG` is true, because the sample
accounts share a public password.

## Link previews and search engines

WhatsApp and Google read a page before any JavaScript runs. For them, this server makes the
page of each question: it fetches the frontend's `index.html` from `SITE_URL` (again every
five minutes) and puts the question's title, preview tags and text into it.

For this to work, the host of the **frontend** must pass three kinds of addresses on to
this server, keeping the address the visitor sees (a "rewrite" or "proxy", not a redirect):

| Address on the site | Passed on to |
|---|---|
| `/questions/<number>` and `/questions/<number>/<anything>` | the same path on this server |
| `/sitemap.xml` | `/sitemap.xml` on this server |
| `/robots.txt` | `/robots.txt` on this server |

This is a requirement for choosing the frontend's host. The exact configuration is written
when the host is chosen.

Things to know:

- `/index.html` itself must not be passed on: this server reads it from the site.
- If this server is asleep or down, the host should fall back to the plain app. The app
  works without these pages; only previews and search engines lose the text.
- After a new frontend is published, this server may serve the previous `index.html` for up
  to five minutes. Check that the chosen host keeps the previous build's files that long.
- To check: `curl https://<site>/questions/1` must show the question's title in `<title>`.
  Then test a link in WhatsApp, and in Google's Rich Results Test for the structured data.

## To decide before launch

- Where it is hosted, and backups of the database.
- Request limits are counted per server process. With several processes, give Django a
  shared cache (Redis) so the limits hold.
- Sending email (password reset, notifications) is not built yet.
