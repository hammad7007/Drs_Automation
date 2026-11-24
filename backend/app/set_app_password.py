"""Deploy step: give the restricted application role its password (APP_DB_PASSWORD).

Run after migrations:  python -m app.set_app_password
The API connects as this role, which cannot bypass row-level security.
"""
import os

from sqlalchemy import create_engine, text

engine = create_engine(os.environ["MIGRATION_DATABASE_URL"])
with engine.begin() as connection:
    # ALTER ROLE takes no bind parameters, so Postgres quotes the password itself (%L).
    statement = connection.scalar(
        text("SELECT format('ALTER ROLE doccontent_app LOGIN PASSWORD %L', CAST(:password AS text))"),
        {"password": os.environ["APP_DB_PASSWORD"]},
    )
    connection.exec_driver_sql(statement)
print("application database role is ready")
