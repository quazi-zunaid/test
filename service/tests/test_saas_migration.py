"""Migrate a private schema inside a transaction, leaving the host database intact."""

from uuid import uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from alembic import command
from app.db import engine


def test_fresh_and_existing():
    config = Config("alembic.ini")
    assert ScriptDirectory.from_config(config).get_heads() == ["2fae18cb501a"]
    with engine.connect() as conn:
        config.attributes["connection"] = conn
        for legacy in (False, True):
            schema = "migration_" + uuid4().hex
            conn.execute(text(f"CREATE SCHEMA {schema}"))
            conn.execute(text(f"SET LOCAL search_path TO {schema}"))
            if legacy:
                command.upgrade(config, "0a4b77f5e112")
                conn.execute(
                    text("""
                    INSERT INTO clients (id,name,adapter_type,region,timezone,currency,settings)
                    VALUES ('demo-commerce','Legacy','synthetic','IN','Asia/Kolkata','INR','{"stored": true}')
                """)
                )
                conn.execute(
                    text("""
                    INSERT INTO products (client_id,sku,external_product_id,name,category,category_path,active,currency,unit_of_measure)
                    VALUES ('demo-commerce','old','old','Prior row','Existing','{Existing}',true,'INR','EA')
                """)
                )
            command.upgrade(config, "head")
            assert (
                conn.scalar(text("SELECT version_num FROM alembic_version"))
                == "2fae18cb501a"
            )
            if legacy:
                assert conn.scalar(text("SELECT settings FROM clients")) == {
                    "stored": True
                }
                assert conn.scalar(text("SELECT name FROM products")) == "Prior row"
                assert (
                    conn.scalar(text("SELECT status FROM client_integrations"))
                    == "active"
                )
            else:
                assert conn.scalar(text("SELECT count(*) FROM users")) == 0
