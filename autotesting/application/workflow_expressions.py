"""流程使用的有限表达式：不执行 Python 代码，不允许属性访问或任意函数调用。"""

import ast
import keyword
import math
import operator
import re
from dataclasses import dataclass
from statistics import median
from typing import Mapping

from autotesting.domain.models import ConfigurationError


MAX_LIST_LENGTH = 20001
FUNCTIONS = {
    "abs": abs, "round": round, "min": min, "max": max,
    "sum": sum, "len": len,
    "mean": lambda values: sum(values) / len(values),
    "median": median,
    "first": lambda values: values[0], "last": lambda values: values[-1],
    "floor": math.floor, "ceil": math.ceil,
    "unique": lambda values: list(dict.fromkeys(values)),
}
BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
          ast.Div: operator.truediv, ast.Mod: operator.mod}
COMPARE = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
           ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne}

UNKNOWN = object()
TYPE_LABELS = {"number": "数值", "boolean": "布尔值", "list": "数值列表", "unknown": "待确定",
               "text": "文本", "references": "测试项 ID 列表", "data": "结构化参数"}


@dataclass(frozen=True)
class ValueType:
    kind: str
    empty: object = None
    constant: object = UNKNOWN

    def variable(self):
        return ValueType(self.kind, self.empty)


def value_type(value):
    if isinstance(value, str):
        return ValueType("text")
    if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
        return ValueType("references", False)
    if isinstance(value, dict) or isinstance(value, list) and any(isinstance(v, (dict, list, str)) for v in value):
        return ValueType("data")
    checked_value(value)
    return ValueType("boolean" if type(value) is bool else "list" if isinstance(value, list) else "number",
                     len(value) == 0 if isinstance(value, list) else None)


def require_type(info, expected):
    if expected is not None and info.kind not in {expected, "unknown"}:
        raise ConfigurationError(f"需要{TYPE_LABELS[expected]}，实际为{TYPE_LABELS[info.kind]}")


def merge_types(left, right):
    if left.kind != right.kind:
        raise ConfigurationError("同一变量在两个分支中的类型不一致")
    return ValueType(left.kind, left.empty if left.empty == right.empty else None)


def variable_name(value):
    if (not isinstance(value, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", value)
            or keyword.iskeyword(value) or value in FUNCTIONS):
        raise ConfigurationError(f"变量名不合法或为保留名称: {value}")
    return value


def checked_value(value):
    if type(value) is bool:
        return value
    if type(value) in (int, float):
        if abs(value) > 1e15 or not math.isfinite(value):
            raise ConfigurationError("数值必须有限且绝对值不超过 10^15")
        return value
    if isinstance(value, list) and len(value) <= MAX_LIST_LENGTH:
        for member in value:
            if type(member) not in (int, float):
                raise ConfigurationError("列表只能包含数值")
            checked_value(member)
        return value
    raise ConfigurationError(f"变量只能是数值、布尔值或最多 {MAX_LIST_LENGTH} 项的数值列表")


def numeric(value):
    if type(value) not in (int, float):
        raise ConfigurationError("此操作需要数值，不能使用列表或布尔值")
    return checked_value(value)


class Expression:
    def __init__(self, source, known):
        if not isinstance(source, str) or not source.strip() or len(source) > 512:
            raise ConfigurationError("表达式不能为空，且最多 512 个字符")
        try:
            self.node = ast.parse(source, mode="eval").body
        except (SyntaxError, RecursionError) as exc:
            raise ConfigurationError(f"表达式语法错误: {source}") from exc
        nodes = list(ast.walk(self.node))
        if len(nodes) > 100:
            raise ConfigurationError("表达式过于复杂")
        self._validate(self.node, set(known))

    def infer(self, symbols):
        def visit(node):
            if isinstance(node, ast.Constant):
                return ValueType("boolean" if type(node.value) is bool else "number", constant=node.value)
            if isinstance(node, ast.Name):
                return symbols[node.id].variable()
            if isinstance(node, ast.List):
                for member in node.elts:
                    require_type(visit(member), "number")
                info = ValueType("list", not node.elts)
            elif isinstance(node, ast.BinOp):
                require_type(visit(node.left), "number")
                require_type(visit(node.right), "number")
                info = ValueType("number")
            elif isinstance(node, ast.UnaryOp):
                boolean = isinstance(node.op, ast.Not)
                require_type(visit(node.operand), "boolean" if boolean else "number")
                info = ValueType("boolean" if boolean else "number")
            elif isinstance(node, ast.BoolOp):
                for member in node.values:
                    require_type(visit(member), "boolean")
                info = ValueType("boolean")
            elif isinstance(node, ast.Compare):
                operands = [visit(member) for member in [node.left, *node.comparators]]
                for index, op in enumerate(node.ops):
                    left, right = operands[index:index + 2]
                    if isinstance(op, (ast.Eq, ast.NotEq)):
                        if left.kind != right.kind and "unknown" not in {left.kind, right.kind}:
                            raise ConfigurationError("比较两侧的类型不一致")
                    else:
                        require_type(left, "number")
                        require_type(right, "number")
                info = ValueType("boolean")
            else:
                name = node.func.id
                args = [visit(arg) for arg in node.args]
                if name in {"sum", "mean", "median", "len", "first", "last", "unique"} or (name in {"min", "max"} and len(args) == 1):
                    if len(args) != 1:
                        raise ConfigurationError(f"{name} 需要一个数值列表参数")
                    if not (name == "len" and args[0].kind in {"data", "references"}):
                        require_type(args[0], "list")
                    if name in {"mean", "median", "min", "max", "first", "last"} and args[0].empty is True:
                        raise ConfigurationError(f"{name} 不能统计空列表")
                else:
                    if name == "abs" and len(args) != 1 or name == "round" and len(args) not in (1, 2):
                        raise ConfigurationError(f"{name} 的参数数量不正确")
                    for arg in args:
                        require_type(arg, "number")
                    if name == "round" and len(args) == 2 and args[1].constant is not UNKNOWN:
                        if args[1].constant != int(args[1].constant):
                            raise ConfigurationError("round 的小数位数必须是整数")
                info = ValueType("list", args[0].empty) if name == "unique" else ValueType("number")
            if not any(isinstance(part, ast.Name) and part.id not in FUNCTIONS for part in ast.walk(node)):
                try:
                    value = checked_value(self._evaluate(node, {}))
                except (ArithmeticError, TypeError, ValueError) as exc:
                    raise ConfigurationError(f"常量表达式无效: {exc}") from exc
                return ValueType(info.kind, info.empty, value)
            return info

        return visit(self.node)

    def _validate(self, node, known):
        if isinstance(node, ast.Constant):
            checked_value(node.value)
        elif isinstance(node, ast.Name):
            if node.id not in known:
                raise ConfigurationError(f"变量尚未定义: {node.id}")
        elif isinstance(node, ast.List):
            for member in node.elts:
                self._validate(member, known)
        elif isinstance(node, ast.BinOp) and type(node.op) in BINARY:
            self._validate(node.left, known)
            self._validate(node.right, known)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub, ast.Not)):
            self._validate(node.operand, known)
        elif isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
            for member in node.values:
                self._validate(member, known)
        elif isinstance(node, ast.Compare) and all(type(op) in COMPARE for op in node.ops):
            for member in [node.left, *node.comparators]:
                self._validate(member, known)
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
              and node.func.id in FUNCTIONS and not node.keywords):
            if not 1 <= len(node.args) <= 8:
                raise ConfigurationError("函数参数数量必须在 1～8 之间")
            for member in node.args:
                self._validate(member, known)
        else:
            raise ConfigurationError("表达式仅支持算术、比较、逻辑、数值列表和指定统计函数")

    def evaluate(self, variables: Mapping):
        try:
            return checked_value(self._evaluate(self.node, variables))
        except (ArithmeticError, TypeError, ValueError) as exc:
            raise ConfigurationError(f"表达式计算失败: {exc}") from exc

    def _evaluate(self, node, variables):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return variables[node.id]
        if isinstance(node, ast.List):
            return [numeric(self._evaluate(member, variables)) for member in node.elts]
        if isinstance(node, ast.BinOp):
            return checked_value(BINARY[type(node.op)](
                numeric(self._evaluate(node.left, variables)), numeric(self._evaluate(node.right, variables)),
            ))
        if isinstance(node, ast.UnaryOp):
            value = self._evaluate(node.operand, variables)
            if isinstance(node.op, ast.Not):
                return not bool(value)
            return numeric(value) if isinstance(node.op, ast.UAdd) else -numeric(value)
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                return all(bool(self._evaluate(member, variables)) for member in node.values)
            return any(bool(self._evaluate(member, variables)) for member in node.values)
        if isinstance(node, ast.Compare):
            left = self._evaluate(node.left, variables)
            for op, right_node in zip(node.ops, node.comparators):
                right = self._evaluate(right_node, variables)
                if not COMPARE[type(op)](left, right):
                    return False
                left = right
            return True
        return FUNCTIONS[node.func.id](*[self._evaluate(arg, variables) for arg in node.args])


TEMPLATE_VARIABLE = re.compile(r"\{([A-Za-z][A-Za-z0-9_]*)\}")


def validate_template(command, known):
    if not isinstance(command, str) or not command.strip() or len(command) > 4096:
        raise ConfigurationError("SCPI 指令不能为空，且最多 4096 个字符")
    for name in TEMPLATE_VARIABLE.findall(command):
        if name not in known:
            raise ConfigurationError(f"SCPI 指令引用未定义变量: {name}")
    remainder = TEMPLATE_VARIABLE.sub("", command)
    if "{" in remainder or "}" in remainder:
        raise ConfigurationError("SCPI 变量请写为 {变量名}")


def render_template(command, variables):
    return TEMPLATE_VARIABLE.sub(lambda match: format(numeric(variables[match[1]]), ".12g"), command)
