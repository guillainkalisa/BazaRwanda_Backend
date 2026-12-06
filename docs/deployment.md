# Deployment

Nothing is deployed yet. This is what a production installation needs.

1. **PostgreSQL** and its address in `DATABASE_URL`. Never `devdb`: it is for development.
2. **Settings:** `SECRET_KEY` (long, random, secret), `ALLOWED_HOSTS`, `FRONTEND_ORIGINS`
   (the real address of the site), and no `DEBUG`.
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

## To decide before launch

- Where it is hosted, and backups of the database.
- Request limits are counted per server process. With several processes, give Django a
  shared cache (Redis) so the limits hold.
- Sending email (password reset, notifications) is not built yet.
