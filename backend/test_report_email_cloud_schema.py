"""Guards for the additive migration on the private deployment."""
import importlib.util
from pathlib import Path
import sqlite3
from unittest.mock import Mock

import pytest

from auth import ensure_email_preference_schema
from report_lifecycle import ensure_schema


OVERLAY = Path(__file__).parents[1] / "deployment" / "huggingface-overrides"


def test_only_the_three_lifecycle_ddls_and_preference_ddl_are_enabled(monkeypatch):
    import sys

    probe = Mock()
    monkeypatch.setitem(sys.modules, "turso_probe", probe)
    spec = importlib.util.spec_from_file_location("email_schema_turso_under_test", OVERLAY / "turso_adapter.py")
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    remote = object.__new__(adapter.Connection)
    remote.in_transaction = False
    remote._execute = Mock()
    ensure_email_preference_schema(remote)
    ensure_schema(remote)
    created = [" ".join(c.args[0].upper().split()) for c in remote._execute.call_args_list
               if c.args[0].startswith("CREATE")]
    assert len(created) == len(set(created)) == 4
    assert set(created) == adapter._REPORT_EMAIL_DDL
    for sql in ("CREATE TABLE leak (secret TEXT)", "DROP TABLE report_jobs",
                "CREATE TRIGGER x AFTER INSERT ON users BEGIN SELECT 1; END"):
        with pytest.raises(sqlite3.NotSupportedError):
            remote.execute(sql)
    with pytest.raises(sqlite3.NotSupportedError):
        remote.execute(next(iter(adapter._REPORT_EMAIL_DDL)), ("unexpected",))
    remote.commit()
    assert remote._execute.call_args.args == ("COMMIT",)
