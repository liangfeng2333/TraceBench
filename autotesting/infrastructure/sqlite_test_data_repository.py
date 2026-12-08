"""使用 SQLite 即时保存主表格测试数据。"""

import csv
import os
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional, Sequence, Tuple

from autotesting.domain.test_data import (
    StoredTestAttempt, StoredTestCell, StoredTestRow, TestAttemptTrace,
)


class TestDataPersistenceError(RuntimeError):
    """测试数据无法写入或读取本地数据库。"""


class SqliteTestDataRepository:
    """每次写入使用独立事务，程序异常退出后已提交数据仍可恢复。

    磁盘数据库沿用 pn 列名，其值是设备序列号。
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def ensure_row(self, project_key: str, pn: str) -> None:
        try:
            with self._connect() as connection:
                self._ensure_current_row(connection, project_key, pn)
        except sqlite3.Error as exc:
            raise TestDataPersistenceError(f"无法自动保存 SN 行 {pn}: {exc}") from exc

    def save_cells(
        self,
        project_key: str,
        pn: str,
        cells: Sequence[StoredTestCell],
        trace: Optional[TestAttemptTrace] = None,
    ) -> None:
        if not cells:
            return
        if trace is None:
            first = cells[0]
            trace = TestAttemptTrace(
                first.item_id, first.item_id, "", first.status, first.message, "",
            )
        try:
            with self._connect() as connection:
                self._ensure_current_row(connection, project_key, pn)
                attempt_id = connection.execute(
                    """
                    INSERT INTO test_attempts(
                        project_key, pn, item_id, item_name, step, status,
                        message, config_sha256, result_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        project_key, pn, trace.item_id, trace.item_name, trace.step,
                        trace.status, trace.message, trace.config_sha256, trace.result_json,
                    ),
                ).lastrowid
                connection.executemany(
                    """
                    INSERT INTO test_attempt_cells(
                        attempt_id, column_key, item_id, display_text,
                        numeric_value, unit, status, message
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            attempt_id, cell.column_key, cell.item_id,
                            cell.display_text, cell.numeric_value, cell.unit,
                            cell.status, cell.message,
                        )
                        for cell in cells
                    ],
                )
                connection.executemany(
                    """
                    INSERT INTO test_cells(
                        project_key, pn, column_key, item_id, display_text,
                        numeric_value, unit, status, message, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(project_key, pn, column_key) DO UPDATE SET
                        item_id = excluded.item_id,
                        display_text = excluded.display_text,
                        numeric_value = excluded.numeric_value,
                        unit = excluded.unit,
                        status = excluded.status,
                        message = excluded.message,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    [
                        (
                            project_key,
                            pn,
                            cell.column_key,
                            cell.item_id,
                            cell.display_text,
                            cell.numeric_value,
                            cell.unit,
                            cell.status,
                            cell.message,
                        )
                        for cell in cells
                    ],
                )
        except sqlite3.Error as exc:
            raise TestDataPersistenceError(f"无法自动保存 SN {pn} 的测试数据: {exc}") from exc

    def load_attempts(
        self, project_key: str, pn: Optional[str] = None, limit: int = 500,
    ) -> Tuple[StoredTestAttempt, ...]:
        """按最新在前查询重测历史；旧版仅有最新值的记录不会伪装成历史。"""
        if limit <= 0:
            return ()
        try:
            with self._connect() as connection:
                where = "project_key = ?" + (" AND pn = ?" if pn is not None else "")
                arguments = (project_key, pn) if pn is not None else (project_key,)
                records = connection.execute(
                    f"""
                    SELECT a.attempt_id, a.project_key, a.pn, a.recorded_at,
                           a.item_id, a.item_name, a.step, a.status,
                           a.message, a.config_sha256,
                           c.column_key, c.item_id, c.display_text,
                           c.numeric_value, c.unit, c.status, c.message, a.result_json
                    FROM test_attempts AS a
                    LEFT JOIN test_attempt_cells AS c ON c.attempt_id = a.attempt_id
                    WHERE a.attempt_id IN (
                        SELECT attempt_id FROM test_attempts
                        WHERE {where}
                        ORDER BY attempt_id DESC LIMIT ?
                    )
                    ORDER BY a.attempt_id DESC, c.column_key
                    """,
                    (*arguments, limit),
                ).fetchall()
                grouped = []
                for record in records:
                    if not grouped or grouped[-1][0] != record[0]:
                        grouped.append((record[0], record, []))
                    if record[10] is not None:
                        grouped[-1][2].append(self._history_cell(record))
                return tuple(
                    StoredTestAttempt(
                        attempt_id=int(attempt_id),
                        project_key=str(record[1]),
                        pn=str(record[2]),
                        recorded_at=str(record[3]),
                        trace=TestAttemptTrace(
                            str(record[4]), str(record[5]), str(record[6]),
                            str(record[7]), str(record[8]), str(record[9]),
                            result_json=str(record[17]),
                        ),
                        cells=tuple(cells),
                    )
                    for attempt_id, record, cells in grouped
                )
        except sqlite3.Error as exc:
            raise TestDataPersistenceError(f"无法读取测试历史: {exc}") from exc

    def save_attempt(self, project_key: str, pn: str, trace: TestAttemptTrace) -> None:
        """保存取消等过程记录，保留 test_cells 中原有数值。"""
        try:
            with self._connect() as connection:
                self._ensure_current_row(connection, project_key, pn)
                connection.execute("""
                    INSERT INTO test_attempts(project_key, pn, item_id, item_name, step, status,
                                              message, config_sha256, result_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (project_key, pn, trace.item_id, trace.item_name, trace.step, trace.status,
                       trace.message, trace.config_sha256, trace.result_json))
        except sqlite3.Error as exc:
            raise TestDataPersistenceError(f"无法保存中断记录: {exc}") from exc

    def export_history_csv(self, project_key: str, path: Path) -> int:
        """按一次测试一组、每个结果列一行导出全部历史。"""
        destination = Path(path)
        if destination.suffix.lower() != ".csv" or destination.resolve() == self.path.resolve():
            raise TestDataPersistenceError("导出目标必须是独立的 .csv 文件")
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary_name = ""
        count = 0
        try:
            with self._connect() as connection:
                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8-sig", newline="",
                    dir=str(destination.parent), prefix=f".{destination.name}.",
                    suffix=".tmp", delete=False,
                ) as handle:
                    temporary_name = handle.name
                    writer = csv.writer(handle)
                    writer.writerow((
                        "attempt_id", "recorded_at_utc", "project_key", "sn",
                        "item_id", "item_name", "step", "result_status",
                        "result_message", "config_sha256", "column_key",
                        "display_text", "numeric_value", "unit", "cell_status",
                        "cell_message", "result_json",
                    ))
                    for record in connection.execute(
                        """
                        SELECT a.attempt_id, a.recorded_at, a.project_key, a.pn,
                               a.item_id, a.item_name, a.step, a.status,
                               a.message, a.config_sha256, c.column_key,
                               c.display_text, c.numeric_value, c.unit,
                               c.status, c.message, a.result_json
                        FROM test_attempts AS a
                        LEFT JOIN test_attempt_cells AS c ON c.attempt_id = a.attempt_id
                        WHERE a.project_key = ?
                        ORDER BY a.attempt_id, c.column_key
                        """,
                        (project_key,),
                    ):
                        writer.writerow(record)
                        count += 1
            os.replace(temporary_name, destination)
            return count
        except (OSError, sqlite3.Error) as exc:
            if temporary_name:
                Path(temporary_name).unlink(missing_ok=True)
            raise TestDataPersistenceError(f"无法导出测试历史: {exc}") from exc

    @staticmethod
    def _history_cell(record) -> StoredTestCell:
        return StoredTestCell(
            column_key=str(record[10]), item_id=str(record[11]),
            display_text=str(record[12]),
            numeric_value=(float(record[13]) if record[13] is not None else None),
            unit=str(record[14]), status=str(record[15]), message=str(record[16]),
        )

    def load_rows(self, project_key: str) -> Tuple[StoredTestRow, ...]:
        try:
            with self._connect() as connection:
                records = connection.execute(
                    """
                    SELECT r.pn, c.column_key, c.item_id, c.display_text,
                           c.numeric_value, c.unit, c.status, c.message
                    FROM test_rows AS r
                    LEFT JOIN test_cells AS c
                        ON c.project_key = r.project_key AND c.pn = r.pn
                    WHERE r.project_key = ? AND r.table_visible = 1
                    ORDER BY r.table_order, r.row_order, c.column_key
                    """,
                    (project_key,),
                ).fetchall()
                grouped = []
                for record in records:
                    pn = str(record[0])
                    if not grouped or grouped[-1][0] != pn:
                        grouped.append((pn, []))
                    if record[1] is not None:
                        grouped[-1][1].append(StoredTestCell(
                            column_key=str(record[1]), item_id=str(record[2]),
                            display_text=str(record[3]),
                            numeric_value=(float(record[4]) if record[4] is not None else None),
                            unit=str(record[5]), status=str(record[6]),
                            message=str(record[7]),
                        ))
                return tuple(StoredTestRow(pn, tuple(cells)) for pn, cells in grouped)
        except sqlite3.Error as exc:
            raise TestDataPersistenceError(f"无法恢复项目测试数据: {exc}") from exc

    @staticmethod
    def _ensure_current_row(connection, project_key, pn):
        connection.execute("""
            INSERT INTO test_rows(project_key, pn, table_order)
            VALUES (?, ?, (SELECT COALESCE(MAX(table_order), -1) + 1 FROM test_rows WHERE project_key = ?))
            ON CONFLICT(project_key, pn) DO UPDATE SET
                table_order = CASE WHEN table_visible = 0 THEN excluded.table_order ELSE table_order END,
                table_visible = 1
        """, (project_key, pn, project_key))

    def replace_current_rows(self, project_key: str, rows: Sequence[StoredTestRow]) -> None:
        """原子替换当前表，历史记录的 SN、时间与测量值保持原样。"""
        try:
            with self._connect() as connection:
                # test_attempts 引用 test_rows，保留行身份以免级联删除历史。
                connection.execute("UPDATE test_rows SET table_visible = 0 WHERE project_key = ?", (project_key,))
                connection.execute("DELETE FROM test_cells WHERE project_key = ?", (project_key,))
                for order, row in enumerate(rows):
                    self._ensure_current_row(connection, project_key, row.pn)
                    connection.execute("UPDATE test_rows SET table_order = ? WHERE project_key = ? AND pn = ?",
                                       (order, project_key, row.pn))
                    connection.executemany("""
                        INSERT INTO test_cells(project_key, pn, column_key, item_id, display_text,
                                               numeric_value, unit, status, message)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, [(project_key, row.pn, cell.column_key, cell.item_id, cell.display_text,
                            cell.numeric_value, cell.unit, cell.status, cell.message) for cell in row.cells])
        except sqlite3.Error as exc:
            raise TestDataPersistenceError(f"无法保存结果表编辑: {exc}") from exc

    def _initialize(self) -> None:
        try:
            with self._connect() as connection:
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS test_rows(
                        row_order INTEGER PRIMARY KEY AUTOINCREMENT,
                        project_key TEXT NOT NULL,
                        pn TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(project_key, pn)
                    );

                    CREATE TABLE IF NOT EXISTS test_cells(
                        project_key TEXT NOT NULL,
                        pn TEXT NOT NULL,
                        column_key TEXT NOT NULL,
                        item_id TEXT NOT NULL,
                        display_text TEXT NOT NULL,
                        numeric_value REAL,
                        unit TEXT NOT NULL,
                        status TEXT NOT NULL,
                        message TEXT NOT NULL,
                        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY(project_key, pn, column_key),
                        FOREIGN KEY(project_key, pn)
                            REFERENCES test_rows(project_key, pn)
                            ON DELETE CASCADE
                    );

                    CREATE TABLE IF NOT EXISTS test_attempts(
                        attempt_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        project_key TEXT NOT NULL,
                        pn TEXT NOT NULL,
                        item_id TEXT NOT NULL,
                        item_name TEXT NOT NULL,
                        step TEXT NOT NULL,
                        status TEXT NOT NULL,
                        message TEXT NOT NULL,
                        config_sha256 TEXT NOT NULL,
                        result_json TEXT NOT NULL DEFAULT '',
                        recorded_at TEXT NOT NULL DEFAULT
                            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                        FOREIGN KEY(project_key, pn)
                            REFERENCES test_rows(project_key, pn)
                            ON DELETE CASCADE
                    );

                    CREATE TABLE IF NOT EXISTS test_attempt_cells(
                        attempt_id INTEGER NOT NULL,
                        column_key TEXT NOT NULL,
                        item_id TEXT NOT NULL,
                        display_text TEXT NOT NULL,
                        numeric_value REAL,
                        unit TEXT NOT NULL,
                        status TEXT NOT NULL,
                        message TEXT NOT NULL,
                        PRIMARY KEY(attempt_id, column_key),
                        FOREIGN KEY(attempt_id) REFERENCES test_attempts(attempt_id)
                            ON DELETE CASCADE
                    );

                    CREATE INDEX IF NOT EXISTS idx_attempts_project_pn
                        ON test_attempts(project_key, pn, attempt_id);
                    CREATE INDEX IF NOT EXISTS idx_rows_project_order
                        ON test_rows(project_key, row_order);
                    """
                )
                columns = {row[1] for row in connection.execute("PRAGMA table_info(test_attempts)")}
                if "result_json" not in columns:
                    connection.execute("ALTER TABLE test_attempts ADD COLUMN result_json TEXT NOT NULL DEFAULT ''")
                row_columns = {row[1] for row in connection.execute("PRAGMA table_info(test_rows)")}
                if "table_visible" not in row_columns:
                    connection.execute("ALTER TABLE test_rows ADD COLUMN table_visible INTEGER NOT NULL DEFAULT 1")
                if "table_order" not in row_columns:
                    connection.execute("ALTER TABLE test_rows ADD COLUMN table_order INTEGER NOT NULL DEFAULT 0")
                    connection.execute("UPDATE test_rows SET table_order = row_order")
        except sqlite3.Error as exc:
            raise TestDataPersistenceError(f"无法初始化测试数据数据库: {exc}") from exc

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(str(self.path), timeout=5.0)
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()
