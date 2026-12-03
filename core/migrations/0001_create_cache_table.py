"""
Create the database cache table used by settings.CACHES (rate limiting).

Equivalent to running `python manage.py createcachetable`, but done as a
migration so the normal `migrate` step on Heroku takes care of it.
"""
from django.core.management import call_command
from django.db import migrations


def create_cache_table(_apps, schema_editor):
    call_command(
        'createcachetable',
        database=schema_editor.connection.alias,
        verbosity=0,
    )


class Migration(migrations.Migration):

    dependencies = []

    operations = [
        migrations.RunPython(create_cache_table, migrations.RunPython.noop),
    ]
