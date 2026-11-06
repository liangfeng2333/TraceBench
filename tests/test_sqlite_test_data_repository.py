"""测试数据 SQLite 自动存储测试。"""

import csv
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from autotesting.domain.test_data import StoredTestCell, StoredTestRow, TestAttemptTrace
from autotesting.infrastructure.sqlite_test_data_repository import (
    SqliteTestDataRepository, TestDataPersistenceError,
)


class SqliteTestDataRepositoryTest(unittest.TestCase):
    def test_table_edits_keep_history_other_projects_and_restore_row_order(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = SqliteTestDataRepository(Path(directory) / "results.sqlite3")
            cell = StoredTestCell("gain", "gain", "1.23457", 1.23456789, "dB", "passed", "准确值")
            for pn in ("A", "B", "C"):
                repository.save_cells("project", pn, [cell])
            repository.save_cells("other", "A", [cell])
            history = repository.load_attempts("project")
            original = repository.load_rows("project")
            repository.replace_current_rows("project", [StoredTestRow("C", (cell,)), StoredTestRow("B")])
            self.assertEqual(["C", "B"], [row.pn for row in repository.load_rows("project")])
            self.assertEqual(history, repository.load_attempts("project"))
            self.assertEqual(1, len(repository.load_rows("other")))
            repository.replace_current_rows("project", original)
            self.assertEqual(original, repository.load_rows("project"))
            repository.replace_current_rows("project", [])
            self.assertEqual((), repository.load_rows("project"))
            self.assertEqual(history, repository.load_attempts("project"))
            repository.ensure_row("project", "C")
            repository.ensure_row("project", "A")
            self.assertEqual([StoredTestRow("C"), StoredTestRow("A")], list(repository.load_rows("project")))

    def test_failed_table_replacement_rolls_back_and_old_schema_is_migrated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "results.sqlite3"
            repository = SqliteTestDataRepository(path)
            cell = StoredTestCell("gain", "gain", "7", 7, "dB", "passed")
            repository.save_cells("project", "001", [cell])
            original, history = repository.load_rows("project"), repository.load_attempts("project")
            with self.assertRaises(TestDataPersistenceError):
                repository.replace_current_rows("project", [StoredTestRow("002", (cell, cell))])
            self.assertEqual(original, repository.load_rows("project"))
            self.assertEqual(history, repository.load_attempts("project"))
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("ALTER TABLE test_rows DROP COLUMN table_visible")
                connection.execute("ALTER TABLE test_rows DROP COLUMN table_order")
                connection.commit()
            migrated = SqliteTestDataRepository(path)
            self.assertEqual(original, migrated.load_rows("project"))
            self.assertEqual(history, migrated.load_attempts("project"))

    def test_cancelled_attempt_has_no_cells_preserves_value_and_is_exported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "results.sqlite3"
            repository = SqliteTestDataRepository(path)
            repository.save_cells("project", "001", [StoredTestCell("Custom", "Custom", "7", 7., "W", "measured")])
            payload = {"status": "cancelled", "metadata": {"workflow_trace": [{"step": "2", "status": "cancelled"}]}}
            trace = TestAttemptTrace("Custom", "流程", "testWorkflowSteps", "cancelled", "用户停止", "a" * 64, json.dumps(payload))
            repository.save_attempt("project", "001", trace)
            restored = SqliteTestDataRepository(path)
            self.assertEqual(7., restored.load_rows("project")[0].cells[0].numeric_value)
            history = restored.load_attempts("project", "001")
            self.assertEqual(2, len(history))
            self.assertEqual("cancelled", history[0].trace.status)
            self.assertEqual((), history[0].cells)
            self.assertEqual(payload, json.loads(history[0].trace.result_json))
            destination = Path(directory) / "history.csv"
            self.assertEqual(2, restored.export_history_csv("project", destination))
            with destination.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual("cancelled", rows[-1]["result_status"])
            self.assertEqual("", rows[-1]["numeric_value"])
            self.assertEqual(payload, json.loads(rows[-1]["result_json"]))

    def test_structured_power_samples_survive_reload_export_and_legacy_migration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "results.sqlite3"
            repository = SqliteTestDataRepository(path)
            old = TestAttemptTrace("old", "旧记录", "measure", "passed", "完成", "a" * 64)
            repository.save_cells("project", "001", [StoredTestCell("old", "old", "1", 1, "W", "passed")], old)
            # 模拟上一版本已经有历史表、但尚无结构化结果列的数据库。
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("ALTER TABLE test_attempts DROP COLUMN result_json")
                connection.commit()
            repository = SqliteTestDataRepository(path)
            self.assertEqual("", repository.load_attempts("project")[0].trace.result_json)
            payload = {"value": 10, "unit": "W", "metadata": {
                "channel_statistics_w": {"1": 9, "2": 9},
                "dependency_power_samples": [
                    {"item_id": "A", "elapsed_seconds": .1, "channels": {"1": 1, "2": 9}},
                    {"item_id": "A", "elapsed_seconds": .2, "channels": {"1": 9, "2": 1}},
                ],
            }}
            trace = TestAttemptTrace("Consumption", "功耗", "testPowerConsumptionSteps", "measured",
                                     "最大值 10 W", "b" * 64, json.dumps(payload))
            repository.save_cells("project", "001", [
                StoredTestCell("Consumption", "Consumption", "10", 10, "W", "measured"),
            ], trace)
            restored = SqliteTestDataRepository(path).load_attempts("project")[0]
            self.assertEqual(payload, json.loads(restored.trace.result_json))
            destination = Path(directory) / "history.csv"
            repository.export_history_csv("project", destination)
            with destination.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(payload, json.loads(rows[-1]["result_json"]))

    def test_saves_overwrites_and_restores_rows_in_creation_order(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "results.sqlite3"
            repository = SqliteTestDataRepository(path)
            repository.ensure_row("project", "002")
            repository.ensure_row("project", "001")
            repository.save_cells(
                "project",
                "002",
                [StoredTestCell("Gain1", "Gain1", "64", 64.0, "dB", "failed", "old")],
            )
            repository.save_cells(
                "project",
                "002",
                [StoredTestCell("Gain1", "Gain1", "65", 65.0, "dB", "passed", "new")],
            )

            restored = SqliteTestDataRepository(path).load_rows("project")

            self.assertEqual(["002", "001"], [row.pn for row in restored])
            self.assertEqual(1, len(restored[0].cells))
            self.assertEqual("65", restored[0].cells[0].display_text)
            self.assertEqual("new", restored[0].cells[0].message)

            attempts = repository.load_attempts("project", "002")
            self.assertEqual(2, len(attempts))
            self.assertEqual(["65", "64"], [attempt.cells[0].display_text for attempt in attempts])
            self.assertGreater(attempts[0].attempt_id, attempts[1].attempt_id)

    def test_trace_and_csv_export_preserve_retests_and_configuration_digest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = SqliteTestDataRepository(Path(directory) / "results.sqlite3")
            trace = TestAttemptTrace("Gain1", "增益测试", "testGainSteps", "passed", "完成", "a" * 64)
            repository.save_cells(
                "project", "PN-001",
                [StoredTestCell("Gain1", "Gain1", "65", 65.0, "dB", "passed")], trace,
            )
            repository.save_cells(
                "project", "PN-001",
                [StoredTestCell("Gain1", "Gain1", "63", 63.0, "dB", "failed")],
                TestAttemptTrace("Gain1", "增益测试", "testGainSteps", "failed", "偏低", "b" * 64),
            )
            self.assertEqual("63", repository.load_rows("project")[0].cells[0].display_text)
            attempts = repository.load_attempts("project", "PN-001")
            self.assertEqual(["failed", "passed"], [attempt.trace.status for attempt in attempts])
            self.assertEqual("b" * 64, attempts[0].trace.config_sha256)
            self.assertEqual("增益测试", attempts[1].trace.item_name)

            destination = Path(directory) / "history.csv"
            self.assertEqual(2, repository.export_history_csv("project", destination))
            with destination.open("r", encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(["65", "63"], [row["display_text"] for row in rows])
            self.assertEqual(["passed", "failed"], [row["result_status"] for row in rows])
            self.assertEqual("b" * 64, rows[1]["config_sha256"])

    def test_failed_batch_rolls_back_latest_value_and_history_together(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = SqliteTestDataRepository(Path(directory) / "results.sqlite3")
            cell = StoredTestCell("Gain1", "Gain1", "65", 65.0, "dB", "passed")
            repository.save_cells("project", "001", [cell])
            with self.assertRaises(TestDataPersistenceError):
                repository.save_cells("project", "001", [cell, cell])
            self.assertEqual(1, len(repository.load_attempts("project")))
            self.assertEqual("65", repository.load_rows("project")[0].cells[0].display_text)

    def test_existing_database_gains_history_tables_without_losing_latest_values(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.sqlite3"
            with closing(sqlite3.connect(path)) as connection:
                connection.executescript("""
                    CREATE TABLE test_rows(
                        row_order INTEGER PRIMARY KEY AUTOINCREMENT,
                        project_key TEXT NOT NULL, pn TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(project_key, pn)
                    );
                    CREATE TABLE test_cells(
                        project_key TEXT NOT NULL, pn TEXT NOT NULL,
                        column_key TEXT NOT NULL, item_id TEXT NOT NULL,
                        display_text TEXT NOT NULL, numeric_value REAL,
                        unit TEXT NOT NULL, status TEXT NOT NULL,
                        message TEXT NOT NULL,
                        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY(project_key, pn, column_key)
                    );
                    INSERT INTO test_rows(project_key, pn) VALUES ('project', '001');
                    INSERT INTO test_cells(
                        project_key, pn, column_key, item_id, display_text,
                        numeric_value, unit, status, message
                    ) VALUES ('project', '001', 'Gain1', 'Gain1', '65', 65, 'dB', 'passed', 'old');
                """)
            repository = SqliteTestDataRepository(path)
            self.assertEqual("65", repository.load_rows("project")[0].cells[0].display_text)
            self.assertEqual((), repository.load_attempts("project"))


if __name__ == "__main__":
    unittest.main()
