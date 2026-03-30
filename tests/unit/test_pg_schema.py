from __future__ import annotations

import json
from pathlib import Path

import pytest

from ibase.pg.schema import REQUIRED_TABLES, SchemaBootstrapError, apply_schema, main
import ibase.pg.schema as schema_module


class FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)


class FakeConnection:
    def __init__(self, select_results):
        self._select_results = list(select_results)
        self.executed: list[tuple[str, object]] = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        if "from pg_catalog.pg_tables" in sql:
            rows = self._select_results.pop(0)
            return FakeCursor([(table_name,) for table_name in rows])
        return FakeCursor([])

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class FakePsycopg:
    def __init__(self, connection):
        self.connection = connection
        self.database_url = None

    def connect(self, database_url):
        self.database_url = database_url
        return self.connection


def test_apply_schema_executes_sql_when_database_is_empty(tmp_path, monkeypatch):
    schema_file = tmp_path / "schema.sql"
    schema_file.write_text("create table public.documents ();", encoding="utf-8")
    connection = FakeConnection(
        select_results=[
            (),
            REQUIRED_TABLES,
        ]
    )
    fake_psycopg = FakePsycopg(connection)
    monkeypatch.setattr(
        schema_module,
        "_import_psycopg",
        lambda: (fake_psycopg, None, None),
    )

    summary = apply_schema("postgresql://example/ibase", schema_path=schema_file)

    assert summary.status == "applied"
    assert summary.existing_table_count == 0
    assert fake_psycopg.database_url == "postgresql://example/ibase"
    assert any(
        sql == "create table public.documents ();"
        for sql, _ in connection.executed
    )


def test_apply_schema_noops_when_schema_already_exists(tmp_path, monkeypatch):
    schema_file = tmp_path / "schema.sql"
    schema_file.write_text("select 1;", encoding="utf-8")
    connection = FakeConnection(select_results=[REQUIRED_TABLES])
    monkeypatch.setattr(
        schema_module,
        "_import_psycopg",
        lambda: (FakePsycopg(connection), None, None),
    )

    summary = apply_schema("postgresql://example/ibase", schema_path=schema_file)

    assert summary.status == "already_initialized"
    assert summary.existing_table_count == len(REQUIRED_TABLES)
    assert all(sql != "select 1;" for sql, _ in connection.executed)


def test_apply_schema_rejects_partial_existing_schema(tmp_path, monkeypatch):
    schema_file = tmp_path / "schema.sql"
    schema_file.write_text("select 1;", encoding="utf-8")
    connection = FakeConnection(select_results=[("documents", "chunks")])
    monkeypatch.setattr(
        schema_module,
        "_import_psycopg",
        lambda: (FakePsycopg(connection), None, None),
    )

    with pytest.raises(SchemaBootstrapError, match="partial iBase schema detected"):
        apply_schema("postgresql://example/ibase", schema_path=schema_file)


def test_schema_main_prints_json_summary(tmp_path, monkeypatch, capsys):
    schema_file = tmp_path / "schema.sql"
    schema_file.write_text("select 1;", encoding="utf-8")
    monkeypatch.setattr(
        schema_module,
        "apply_schema",
        lambda database_url, schema_path: schema_module.SchemaBootstrapSummary(
            status="applied",
            schema_path=str(schema_path),
            existing_table_count=0,
        ),
    )

    assert (
        main(
            [
                "--database-url",
                "postgresql://example/ibase",
                "--schema-file",
                str(schema_file),
            ]
        )
        == 0
    )

    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "applied"
    assert Path(output["schema_path"]) == schema_file
