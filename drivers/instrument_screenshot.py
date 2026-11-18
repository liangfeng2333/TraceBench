"""按截图协议保存仪器端 PNG/GIF，再传回原格式；不使用直接屏幕查询。"""

import logging
import math
import ntpath
import re
import time
from contextlib import ExitStack
from dataclasses import dataclass
from uuid import uuid4

from drivers.scpi_instrument import InstrumentDriverError, require_range
from drivers.instrument_profiles import spectrum_family


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScreenshotImage:
    data: bytes
    extension: str


def screenshot_format(identity, requested="auto"):
    if requested not in {"auto", "png", "gif"}:
        raise InstrumentDriverError("截图格式必须为 auto、png 或 gif")
    if requested != "auto":
        return requested
    family = spectrum_family(identity)
    if family == "x_series":
        return "png"
    if family == "psa_esa":
        return "gif"
    raise InstrumentDriverError(f"无法自动确定 {identity.manufacturer} {identity.model} 的截图协议，请在保存截图步骤中选择 PNG 或 GIF")


def validate_screenshot(data, expected):
    if data.startswith(b"\x89PNG\r\n\x1a\n") and data.endswith(b"\x00\x00\x00\x00IEND\xaeB`\x82"):
        actual = "png"
    elif data.startswith((b"GIF87a", b"GIF89a")) and data.endswith(b";"):
        actual = "gif"
    else:
        raise InstrumentDriverError("仪器未返回完整的 PNG 或 GIF 图片")
    if actual != expected:
        raise InstrumentDriverError(f"仪器实际返回 {actual.upper()}，与选择的 {expected.upper()} 不一致")
    return ScreenshotImage(data, actual)


def capture_screenshot(driver, timeout_seconds=15, image_format="auto"):
    timeout = require_range("截图传输超时(s)", timeout_seconds, 0.001, 3600)
    with driver._io_lock:
        previous = driver.raw_resource.timeout
        deadline = time.monotonic() + timeout
        remote = None
        saved = False

        def remaining():
            seconds = deadline - time.monotonic()
            if seconds <= 0:
                raise InstrumentDriverError("截图传输超时")
            driver.raw_resource.timeout = max(1, math.floor(seconds * 1000))
            return seconds

        try:
            remaining()
            extension = screenshot_format(driver.identity, image_format)
            if extension == "png":
                remaining()
                directory = driver.query("MMEM:CDIR?").strip('"')
                if not ntpath.isabs(directory) or any(char in directory for char in '\r\n"'):
                    raise InstrumentDriverError("仪器返回无效的截图临时目录")
                remote = ntpath.join(directory, f"autotesting_capture_{uuid4().hex}.png")
            else:
                # PSA/ESA 使用内部闪存 C:，文件名遵循旧设备的 DOS 8.3 约束。
                remaining()
                catalog = driver.query('MMEM:CAT? "C:\\"').upper()
                for _ in range(16):
                    filename = f"AT{uuid4().hex[:6].upper()}.GIF"
                    if filename not in catalog:
                        remote = "C:\\" + filename
                        break
                if remote is None:
                    raise InstrumentDriverError("无法分配不重名的仪器端 GIF 临时文件")
            remaining()
            driver.write(f'MMEM:STOR:SCR "{remote}"')
            saved = True
            time.sleep(min(1.0, remaining()))
            remaining()
            data = bytes(driver.raw_resource.query_binary_values(
                f'MMEM:DATA? "{remote}"', datatype="B", container=bytes, expect_termination=False))
            remaining()
            return validate_screenshot(data, extension)
        except InstrumentDriverError:
            raise
        except Exception as exc:
            raise InstrumentDriverError(f"仪器截图文件传输失败: {exc}") from exc
        finally:
            try:
                if saved:
                    driver.raw_resource.timeout = 1000
                    try:
                        driver.write(f'MMEM:DEL "{remote}"')
                    except Exception as exc:
                        logger.warning("删除截图临时文件失败 [%s]: %s", remote, exc)
            finally:
                driver.raw_resource.timeout = previous


def capture_rohde_schwarz_screenshot(driver, timeout_seconds=15, image_format="auto"):
    if image_format not in {"auto", "png"}:
        raise InstrumentDriverError("FSV3030 截图请选择 auto 或 PNG")
    timeout = require_range("截图传输超时(s)", timeout_seconds, 0.001, 3600)
    with driver._io_lock:
        resource = driver.raw_resource
        previous_timeout = resource.timeout
        deadline = time.monotonic() + timeout

        def remaining():
            seconds = deadline - time.monotonic()
            if seconds <= 0:
                raise InstrumentDriverError("截图传输超时")
            resource.timeout = max(1, math.floor(seconds * 1000))
            return seconds

        def cleanup(command):
            resource.timeout = 1000
            try:
                driver.write(command)
            except InstrumentDriverError as exc:
                logger.warning("恢复 R&S 截图状态失败 [%s]: %s", command, exc)

        try:
            with ExitStack() as stack:
                remaining()
                directory = driver.query("MMEM:CDIR?").strip('"')
                if not ntpath.isabs(directory) or any(char in directory for char in '\r\n"'):
                    raise InstrumentDriverError("仪器返回无效的截图临时目录")
                remote = ntpath.join(directory, f"autotesting_capture_{uuid4().hex}.png")
                remaining()
                language = driver.query("HCOP:DEV:LANG?").upper()
                if not re.fullmatch(r"[A-Z][A-Z0-9]*", language):
                    raise InstrumentDriverError(f"无法识别当前截图格式: {language!r}")
                remaining()
                name = driver.query("MMEM:NAME?").strip('"')
                if any(char in name for char in '\r\n"'):
                    raise InstrumentDriverError("仪器返回无效的截图文件名")
                if language != "PNG":
                    stack.callback(cleanup, f"HCOP:DEV:LANG {language}")
                    remaining()
                    driver.write("HCOP:DEV:LANG PNG")
                stack.callback(cleanup, f'MMEM:NAME "{name}"')
                remaining()
                driver.write(f'MMEM:NAME "{remote}"')
                stack.callback(cleanup, f'MMEM:DEL "{remote}"')
                driver._wait_for_scpi_operation("HCOP:IMM", "截图保存", remaining())
                remaining()
                data = bytes(resource.query_binary_values(
                    f'MMEM:DATA? "{remote}"', datatype="B", container=bytes, expect_termination=False))
                remaining()
                return validate_screenshot(data, "png")
        except InstrumentDriverError:
            raise
        except Exception as exc:
            raise InstrumentDriverError(f"仪器截图文件传输失败: {exc}") from exc
        finally:
            resource.timeout = previous_timeout
