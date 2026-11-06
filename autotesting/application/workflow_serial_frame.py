"""校验 HEX 帧模板，并为预览和实际发送生成相同的字节。"""

import re
from dataclasses import dataclass

from autotesting.application.workflow_expressions import Expression, UNKNOWN, numeric, require_type
from autotesting.domain.models import ConfigurationError


# 参数为字节宽度、移位使用的多项式、初始值、最终异或值和移位方向。
CRC_PRESETS = {
    "CRC-8/SMBUS": (1, 0x07, 0x00, 0x00, False),
    "CRC-16/MODBUS": (2, 0xA001, 0xFFFF, 0x0000, True),
    "CRC-16/CCITT-FALSE": (2, 0x1021, 0xFFFF, 0x0000, False),
    "CRC-16/XMODEM": (2, 0x1021, 0x0000, 0x0000, False),
    "CRC-32/ISO-HDLC": (4, 0xEDB88320, 0xFFFFFFFF, 0xFFFFFFFF, True),
}
FIELD_TYPES = (("数值", "value"), ("帧长", "length"), ("CRC", "crc"))
BYTE_ORDERS = (("小端", "little"), ("大端", "big"))
FIELD_NAME = re.compile(r"[^\W\d]\w{0,31}")


def template_parts(template):
    """返回固定字节和字段名，保留模板中的顺序。"""
    if not isinstance(template, str) or not template.strip() or len(template) > 4096:
        raise ConfigurationError("HEX 帧模板必须为 1～4096 字符")
    parts = []
    for index, part in enumerate(re.split(r"\{([^{}]*)\}", template)):
        if index % 2:
            name = part.strip()
            if not FIELD_NAME.fullmatch(name):
                raise ConfigurationError(f"字段名无效：{{{part}}}")
            parts.append(name)
        elif part.strip():
            try:
                parts.append(bytes.fromhex(part))
            except ValueError as exc:
                raise ConfigurationError("请用完整 HEX 字节和 {字段名} 编写帧模板") from exc
    return parts


def crc_value(data, algorithm):
    width, polynomial, value, xor_out, reflected = CRC_PRESETS[algorithm]
    shift = width * 8 - 1
    mask = (1 << (shift + 1)) - 1
    for byte in data:
        value ^= byte if reflected else byte << (shift - 7)
        for _ in range(8):
            if reflected:
                value = (value >> 1) ^ (polynomial if value & 1 else 0)
            else:
                value = ((value << 1) & mask) ^ (polynomial if value >> shift else 0)
    return value ^ xor_out


@dataclass(frozen=True)
class FrameField:
    name: str
    offset: int
    width: int
    order: str
    signed: bool = False
    expression: Expression | None = None
    coverage: slice | None = None
    algorithm: str | None = None

    def encode(self, value):
        value = numeric(value)
        if value != int(value):
            raise ConfigurationError(f"字段 {{{self.name}}} 需要整数，请在数值来源中设置换算和取整")
        try:
            return int(value).to_bytes(self.width, self.order, signed=self.signed)
        except OverflowError as exc:
            raise ConfigurationError(f"字段 {{{self.name}}} 的值 {value} 超出编码范围") from exc


@dataclass(frozen=True)
class FramePlan:
    data: bytes
    fields: tuple[FrameField, ...]

    def render(self, variables):
        data = bytearray(self.data)
        details = []
        # 长度和数值先写入，再对完整的覆盖区段计算 CRC。
        for field in sorted(self.fields, key=lambda field: field.algorithm is not None):
            if field.algorithm is not None:
                value = crc_value(data[field.coverage], field.algorithm)
                source = field.algorithm
            elif field.coverage is not None:
                value = field.coverage.stop - field.coverage.start
                source = "帧长"
            else:
                try:
                    value = field.expression.evaluate(variables)
                except ConfigurationError as exc:
                    raise ConfigurationError(f"字段 {{{field.name}}}：{exc}") from exc
                source = str(value)
            encoded = field.encode(value)
            data[field.offset:field.offset + field.width] = encoded
            details.append(f"{{{field.name}}} {source} → {encoded.hex(' ').upper()}")
        return bytes(data), "；".join(details)


def compile_frame(config, symbols):
    if not isinstance(config, dict) or not isinstance(config.get("fields"), dict):
        raise ConfigurationError("请配置 HEX 帧模板及其字段")
    parts = template_parts(config.get("template"))
    definitions = config["fields"]
    names = {part for part in parts if isinstance(part, str)}
    if sum(isinstance(part, str) for part in parts) > 64:
        raise ConfigurationError("HEX 帧模板最多允许 64 个字段位置")
    if names != definitions.keys():
        raise ConfigurationError("字段配置必须与模板中的字段一致")

    data = bytearray()
    pending = []
    for part in parts:
        if isinstance(part, bytes):
            data.extend(part)
            continue
        rule = definitions[part]
        if not isinstance(rule, dict) or rule.get("kind") not in ("value", "length", "crc"):
            raise ConfigurationError(f"字段 {{{part}}} 的类型无效")
        kind = rule["kind"]
        algorithm = rule.get("algorithm") if kind == "crc" else None
        if kind == "crc" and (not isinstance(algorithm, str) or algorithm not in CRC_PRESETS):
            raise ConfigurationError(f"字段 {{{part}}} 的 CRC 型号无效")
        width = CRC_PRESETS[algorithm][0] if algorithm else rule.get("width")
        order = rule.get("byteorder")
        if type(width) is not int or not 1 <= width <= 8 or order not in ("little", "big"):
            raise ConfigurationError(f"字段 {{{part}}} 的字节宽度或字节序无效")
        pending.append((part, len(data), width, order, rule, algorithm))
        data.extend(bytes(width))

    crc_spans = [(offset, offset + width) for _, offset, width, _, _, algorithm in pending if algorithm]
    fields = []
    for name, offset, width, order, rule, algorithm in pending:
        if rule["kind"] == "value":
            signed = rule.get("signed", False)
            if type(signed) is not bool:
                raise ConfigurationError(f"字段 {{{name}}} 的符号设置无效")
            expression = Expression(rule.get("expression"), symbols)
            info = expression.infer(symbols)
            require_type(info, "number")
            field = FrameField(name, offset, width, order, signed, expression)
            if info.constant is not UNKNOWN:
                field.encode(info.constant)
        else:
            start = rule.get("start", 1)
            end = rule.get("end", 0)
            if type(end) is int and end == 0:
                end = offset if algorithm else len(data)
            if type(start) is not int or type(end) is not int or not 1 <= start <= end <= len(data):
                raise ConfigurationError(f"字段 {{{name}}} 的覆盖范围无效，整帧有 {len(data)} 字节")
            coverage = slice(start - 1, end)
            if algorithm and any(left < end and start - 1 < right for left, right in crc_spans):
                raise ConfigurationError(f"字段 {{{name}}} 的 CRC 覆盖范围包含 CRC 字节")
            field = FrameField(name, offset, width, order, coverage=coverage, algorithm=algorithm)
            if not algorithm:
                field.encode(end - start + 1)
        fields.append(field)
    return FramePlan(bytes(data), tuple(fields))
