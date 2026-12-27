import os

from psycopg import sql
from sqlalchemy import text

from app.database import Base, engine
from app import models


def provision():
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE INDEX IF NOT EXISTS resident_requests_search_idx ON resident_requests
            USING gin (to_tsvector('russian', category || ' ' || description))
        """))
        conn.execute(text("""
            DO $$ BEGIN
              IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='entrances_id_building_key') THEN
                ALTER TABLE entrances ADD CONSTRAINT entrances_id_building_key UNIQUE (id, building_id);
              END IF;
              IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='apartments_entrance_building_fk') THEN
                ALTER TABLE apartments ADD CONSTRAINT apartments_entrance_building_fk
                  FOREIGN KEY (entrance_id, building_id) REFERENCES entrances (id, building_id);
              END IF;
            END $$;
        """))
        password = sql.Literal(os.environ["APP_DB_PASSWORD"])
        cursor = conn.connection.driver_connection.cursor()
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname='uk_app'")
        command = "ALTER" if cursor.fetchone() else "CREATE"
        cursor.execute(sql.SQL(command + " ROLE uk_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD {}").format(password))
        cursor.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        cursor.execute("GRANT USAGE ON SCHEMA public TO uk_app")
        cursor.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO uk_app")
        cursor.execute("REVOKE DELETE ON users FROM uk_app")
        cursor.execute("GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO uk_app")


if __name__ == "__main__":
    provision()
