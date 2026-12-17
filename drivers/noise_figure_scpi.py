"""噪声系数应用共用的 SCPI 传输与测量同步。"""

import math
import re
from contextlib import contextmanager

from drivers.scpi_instrument import InstrumentDriverError, format_number


class NoiseFigureScpi:
    def _nf_values(self, command, count):
        response = self.query(command)
        try:
            values = tuple(float(field) for field in response.strip().split(","))
        except ValueError as exc:
            raise InstrumentDriverError(f"{self.MODEL} 返回无效数值 [{command}]：{response[:160]}") from exc
        if count is not None and len(values) != count:
            raise InstrumentDriverError(f"{self.MODEL} 数据不完整或无效 [{command}]，预期 {count} 个数值")
        if any(not math.isfinite(value) or abs(value) >= 1e15 for value in values):
            raise InstrumentDriverError(f"{self.MODEL} 数据不完整或无效 [{command}]")
        return values

    def _nf_check_error(self, label):
        error = self.system_error()
        if error.partition(",")[0].strip() not in {"0", "+0"}:
            raise InstrumentDriverError(f"{label}：{error}")

    def _nf_set_number(self, command, value, write):
        if value is not None:
            (current,) = self._nf_values(f"{command}?", 1)
            if not math.isclose(current, value, abs_tol=1e-6):
                write(f"{command} {format_number(value)}")

    @contextmanager
    def _nf_ascii(self):
        previous = self.query("FORM:DATA?").strip().upper().replace(" ", "")
        # Keysight X 系列会将 ASCII 格式回读为 ASC,8。
        if not re.fullmatch(r"(?:ASC(?:II)?(?:,8)?|INT(?:EGER)?,32|REAL(?:,(?:32|64))?)", previous):
            raise InstrumentDriverError(f"无法确认 {self.MODEL} 数据传输格式：{previous}")
        changed = not previous.startswith("ASC")
        if changed:
            self.write("FORM:DATA ASC")
        try:
            yield
        finally:
            if changed:
                self.write(f"FORM:DATA {previous}")

    def _nf_wait(self, command, label, check_cancelled=None):
        try:
            self._wait_for_scpi_operation(command, label, 300, check_cancelled)
        except Exception:
            try:
                self.write("ABOR")
            except InstrumentDriverError:
                pass
            raise
