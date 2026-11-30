"""
Example local environment file.

Copy this file to env.py (which is git-ignored) and fill in your own values:

    cp env.example.py env.py

settings.py imports env.py automatically when it exists. Never commit env.py.

setdefault() is used so a value exported in your shell wins over this file,
e.g. `DEBUG=False python manage.py check --deploy`.

In production (Heroku), set these as Config Vars instead. When DEBUG is off,
the app refuses to start if any variable marked [required in production] is
missing.
"""
import os

# --- Local development switches ---------------------------------------------

# Only "true", "1", "yes" or "on" (any case) turn debug on. Never set in
# production.
os.environ.setdefault("DEBUG", "True")

# If this variable exists at all (any value, even "False"), emails are printed
# to the terminal instead of being sent. Delete the line to send real emails.
os.environ.setdefault("DEVELOPMENT", "True")

# --- Hosts ------------------------------------------------------------------

# [required in production] Domain only, no https://
# e.g. "your-app-name.herokuapp.com". Leave unset locally unless needed.
# os.environ.setdefault("HOST", "your-app-name.herokuapp.com")

# Only needed locally if HOST is set above (Django then stops allowing
# localhost automatically).
# os.environ.setdefault("LOCALHOST", "127.0.0.1")

# --- Django -----------------------------------------------------------------

# [required in production] Generate one with:
# python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
os.environ.setdefault("SECRET_KEY", "replace-with-a-long-random-secret-key")

# [required in production] PostgreSQL connection string.
# Leave commented out locally to use db.sqlite3 instead, so local work and
# test runs never touch the live database.
# os.environ.setdefault("DATABASE_URL", "postgres://USER:PASSWORD@HOST:5432/DBNAME")

# Optional: Django log level (default INFO).
# os.environ.setdefault("DJANGO_LOG_LEVEL", "INFO")

# --- Cloudinary (product images) --------------------------------------------

# [required in production] From your Cloudinary dashboard.
os.environ.setdefault("CLOUDINARY_URL", "cloudinary://API_KEY:API_SECRET@CLOUD_NAME")

# --- Stripe (use test-mode keys locally) ------------------------------------

# [required in production]
os.environ.setdefault("STRIPE_PUBLIC_KEY", "pk_test_replace_me")
os.environ.setdefault("STRIPE_SECRET_KEY", "sk_test_replace_me")
# Signing secret of the webhook endpoint (https://<host>/checkout/wh/), or
# the one printed by `stripe listen` when testing locally.
os.environ.setdefault("STRIPE_WH_SECRET", "whsec_replace_me")

# --- Email (Gmail SMTP with an app password) --------------------------------

# [required in production] Sending address; also used as DEFAULT_FROM_EMAIL.
os.environ.setdefault("EMAIL_HOST_USER", "your-address@gmail.com")
# [required in production unless DEVELOPMENT is set] Gmail app password.
os.environ.setdefault("EMAIL_HOST_PASS", "your-gmail-app-password")
# [required in production] Store owner's address for purchase notifications.
os.environ.setdefault("TEMP_EMAIL", "owner-address@example.com")
