"""结果表曲线快照和显示用插值、拟合；不修改原始测量值。"""

import math
from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class CurveValue:
    value: float
    unit: str = ""


@dataclass(frozen=True)
class PNCurve:
    pn: str
    values: Tuple[Optional[CurveValue], ...]


@dataclass(frozen=True)
class ResultCurves:
    labels: Tuple[str, ...]
    curves: Tuple[PNCurve, ...]
    skipped: int = 0


METHODS = (
    ("raw", "原始折线"), ("linear", "线性插值"), ("pchip", "保形三次插值"),
    ("spline", "自然三次样条"), ("polynomial", "多项式拟合"), ("average", "移动平均"),
)


def curve_segments(values, unit):
    """缺测、未选中或不同单位的位置断开，避免连接成虚假的连续曲线。"""
    segments, current = [], []
    for index, value in enumerate(values):
        if value is not None and value.unit == unit:
            current.append((float(index), value.value))
        elif current:
            segments.append(current)
            current = []
    if current:
        segments.append(current)
    return segments


def _grid(points):
    samples = max(1, min(20, 4000 // (len(points) - 1)))
    for i, ((left, _), (right, _)) in enumerate(zip(points, points[1:])):
        for j in range(samples):
            t = j / samples
            yield i, t, left + t * (right - left)
    yield len(points) - 2, 1.0, points[-1][0]


def _pchip_slopes(x, y):
    h = [b - a for a, b in zip(x, x[1:])]
    delta = [(b - a) / step for a, b, step in zip(y, y[1:], h)]
    if len(x) == 2:
        return [delta[0], delta[0]]
    slopes = [0.0] * len(x)
    for i in range(1, len(x) - 1):
        if delta[i - 1] * delta[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            slopes[i] = (w1 + w2) / (w1 / delta[i - 1] + w2 / delta[i])

    def endpoint(h0, h1, d0, d1):
        value = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
        if value * d0 <= 0:
            return 0.0
        if d0 * d1 <= 0 and abs(value) > 3 * abs(d0):
            return 3 * d0
        return value

    slopes[0] = endpoint(h[0], h[1], delta[0], delta[1])
    slopes[-1] = endpoint(h[-1], h[-2], delta[-1], delta[-2])
    return slopes


def _spline_second_derivatives(x, y):
    n = len(x)
    second, upper, rhs = [0.0] * n, [0.0] * n, [0.0] * n
    for i in range(1, n - 1):
        left, right = x[i] - x[i - 1], x[i + 1] - x[i]
        diagonal = 2 * (left + right) - left * upper[i - 1]
        upper[i] = right / diagonal
        rhs[i] = (6 * ((y[i + 1] - y[i]) / right - (y[i] - y[i - 1]) / left)
                  - left * rhs[i - 1]) / diagonal
    for i in range(n - 2, 0, -1):
        second[i] = rhs[i] - upper[i] * second[i + 1]
    return second


def _polynomial(points, degree):
    # 横坐标归一化后，用两轮正交化 QR 求最小二乘，避免正规方程放大误差。
    degree = min(degree, len(points) - 1)
    center = (points[0][0] + points[-1][0]) / 2
    radius = (points[-1][0] - points[0][0]) / 2
    x = [(point[0] - center) / radius for point in points]
    baseline = sum(point[1] for point in points) / len(points)
    y = [point[1] - baseline for point in points]
    q, r = [], [[0.0] * (degree + 1) for _ in range(degree + 1)]
    for column in range(degree + 1):
        vector = [value ** column for value in x]
        for _ in range(2):
            for i, basis in enumerate(q):
                projection = sum(a * b for a, b in zip(vector, basis))
                r[i][column] += projection
                vector = [a - projection * b for a, b in zip(vector, basis)]
        norm = math.sqrt(sum(value * value for value in vector))
        if norm < 1e-12:
            raise ValueError("数据不足以进行该阶多项式拟合，请降低阶数")
        r[column][column] = norm
        q.append([value / norm for value in vector])
    coefficients = [sum(a * b for a, b in zip(basis, y)) for basis in q]
    for i in range(degree, -1, -1):
        coefficients[i] = (coefficients[i] - sum(r[i][j] * coefficients[j]
                                               for j in range(i + 1, degree + 1))) / r[i][i]
    result = []
    for _, _, position in _grid(points):
        value, normalized = 0.0, (position - center) / radius
        for coefficient in reversed(coefficients):
            value = value * normalized + coefficient
        result.append((position, value + baseline))
    return result


def smooth_curve(points, method="raw", degree=2, window=3):
    """对单个连续数据段处理；类别轴位置视作等间隔，不向数据范围外推。"""
    if method not in dict(METHODS):
        raise ValueError("未知曲线处理方式")
    if not 1 <= degree <= 5 or int(degree) != degree:
        raise ValueError("拟合阶数必须为 1～5 的整数")
    if not 3 <= window <= 21 or int(window) != window or window % 2 != 1:
        raise ValueError("移动平均窗口必须为 3～21 的奇数")
    points = list(points)
    if any(not math.isfinite(x) or not math.isfinite(y) for x, y in points):
        raise ValueError("曲线包含非有限数值")
    if any(b[0] <= a[0] for a, b in zip(points, points[1:])):
        raise ValueError("曲线横坐标必须严格递增")
    if len(points) < 2 or method == "raw":
        return points
    if method == "average":
        radius = window // 2
        return [(x, sum(y for _, y in points[max(0, i - radius):i + radius + 1])
                 / len(points[max(0, i - radius):i + radius + 1])) for i, (x, _) in enumerate(points)]
    if method == "polynomial":
        result = _polynomial(points, int(degree))
    else:
        x, y = [p[0] for p in points], [p[1] for p in points]
        slopes = _pchip_slopes(x, y) if method == "pchip" else None
        second = _spline_second_derivatives(x, y) if method == "spline" else None
        result = []
        for i, t, position in _grid(points):
            h, u = x[i + 1] - x[i], 1 - t
            if method == "pchip":
                value = ((2 * t ** 3 - 3 * t ** 2 + 1) * y[i]
                         + (t ** 3 - 2 * t ** 2 + t) * h * slopes[i]
                         + (-2 * t ** 3 + 3 * t ** 2) * y[i + 1]
                         + (t ** 3 - t ** 2) * h * slopes[i + 1])
            elif method == "spline":
                value = (u * y[i] + t * y[i + 1]
                         + ((u ** 3 - u) * second[i] + (t ** 3 - t) * second[i + 1]) * h * h / 6)
            else:
                value = u * y[i] + t * y[i + 1]
            result.append((position, value))
    if any(not math.isfinite(value) for _, value in result):
        raise ValueError("曲线处理产生无效数值，请降低拟合阶数或选择其他方式")
    return result
