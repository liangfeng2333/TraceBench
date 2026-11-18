"""结果表曲线快照和显示用插值、拟合；不修改原始测量值。"""

import math
from dataclasses import dataclass
from functools import lru_cache
from statistics import median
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
    ("savitzky_golay", "Savitzky–Golay"), ("robust_lowess", "Robust LOWESS"),
)

DEGREE_METHODS = {"polynomial", "savitzky_golay"}
# 窗口点数：(最小值、最大值、默认值)，在界面和算法之间共用。
WINDOW_SETTINGS = {"average": (3, 21, 3), "savitzky_golay": (3, 21, 7), "robust_lowess": (5, 101, 11)}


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


def _polynomial_qr(x, degree):
    # 对归一化坐标用两轮正交化 QR，避免正规方程放大误差。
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
    return q, r


def _polynomial(points, degree):
    degree = min(degree, len(points) - 1)
    center = (points[0][0] + points[-1][0]) / 2
    radius = (points[-1][0] - points[0][0]) / 2
    x = [(point[0] - center) / radius for point in points]
    baseline = sum(point[1] for point in points) / len(points)
    y = [point[1] - baseline for point in points]
    q, r = _polynomial_qr(x, degree)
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


@lru_cache(maxsize=128)
def _sg_weights(x, degree):
    # 等间距时，同形窗口可重用求值权重。非均匀坐标仍独立求解。
    while True:
        try:
            q, r = _polynomial_qr(x, degree)
            break
        except ValueError:
            if degree == 0:
                raise
            degree -= 1
    # 在归一化坐标零点求值：R.T * z = [1, 0, ...]，权重为 Q * z。
    z = []
    for i in range(degree + 1):
        z.append(((1 if i == 0 else 0) - sum(r[j][i] * value for j, value in enumerate(z))) / r[i][i])
    return tuple(sum(a * b for a, b in zip(z, column)) for column in zip(*q))


def _savitzky_golay(points, degree, window):
    count = min(window, len(points))
    count -= count % 2 == 0
    if count <= degree + 1:
        # 短窗口的最高可用阶数会恰好经过每个采样点。
        return points
    result = []
    for i, (x, y) in enumerate(points):
        # 首尾使用同一个完整窗口，在当前点求值，不填充或外推。
        left = max(0, min(i - count // 2, len(points) - count))
        neighbors = points[left:left + count]
        radius = max(x - neighbors[0][0], neighbors[-1][0] - x)
        coordinates = tuple((position - x) / radius for position, _ in neighbors)
        weights = _sg_weights(coordinates, degree)
        result.append((x, y + sum(weight * (value - y) for weight, (_, value) in zip(weights, neighbors))))
    return result


def _lowess_fit(x, y, start, end, radius, target, robustness, fallback):
    # 按横坐标距离使用 tricube 权重，再乘以残差权重。
    samples = []
    for j in range(start, end):
        offset = (x[j] - x[target]) / radius
        weight = (1 - abs(offset) ** 3) ** 3 * robustness[j]
        if weight > 0:
            samples.append((offset, y[j], weight))
    total = sum(weight for _, _, weight in samples)
    if total == 0:
        return fallback
    mean_x = sum(offset * weight for offset, _, weight in samples) / total
    mean_y = sum(value * weight for _, value, weight in samples) / total
    variance = sum(weight * (offset - mean_x) ** 2 for offset, _, weight in samples)
    if variance == 0:
        return mean_y
    covariance = sum(weight * (offset - mean_x) * (value - mean_y) for offset, value, weight in samples)
    return mean_y - mean_x * covariance / variance


def _robust_lowess(points, window):
    x, y = zip(*points)
    count = min(window, len(points))
    if count < 3:
        return points
    neighborhoods = []
    start = 0
    for target in x:
        # 横坐标有序时，最近的 count 个点构成一个只向右移动的窗口。
        while start + count < len(x) and x[start + count] - target < target - x[start]:
            start += 1
        end = start + count
        neighborhoods.append((start, end, max(target - x[start], x[end - 1] - target)))

    robustness = [1.0] * len(points)
    fitted = y
    tolerance = 16 * math.ulp(max(map(abs, y)))
    # 初次局部线性拟合后，最多三轮 bisquare 残差重加权。中位数为零时
    # 仍可排除孤立尖点；用浮点容差避免误删直线上的点。
    for iteration in range(4):
        fitted = [_lowess_fit(x, y, start, end, radius, i, robustness, fitted[i])
                  for i, (start, end, radius) in enumerate(neighborhoods)]
        if iteration == 3:
            break
        residuals = [abs(raw - fit) for raw, fit in zip(y, fitted)]
        if max(residuals) <= tolerance:
            break
        cutoff = max(6 * median(residuals), tolerance)
        robustness = [(1 - (residual / cutoff) ** 2) ** 2 if residual < cutoff else 0.0
                      for residual in residuals]
    return list(zip(x, fitted))


def smooth_curve(points, method="raw", degree=2, window=None):
    """对单个连续数据段处理；类别轴位置视作等间隔，不向数据范围外推。"""
    if method not in dict(METHODS):
        raise ValueError("未知曲线处理方式")
    if not 1 <= degree <= 5 or int(degree) != degree:
        raise ValueError("拟合阶数必须为 1～5 的整数")
    minimum, maximum, default = WINDOW_SETTINGS.get(method, WINDOW_SETTINGS["average"])
    window = default if window is None else window
    if not minimum <= window <= maximum or int(window) != window or window % 2 != 1:
        raise ValueError(f"窗口点数必须为 {minimum}～{maximum} 的奇数")
    window = int(window)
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
    elif method == "savitzky_golay":
        result = _savitzky_golay(points, int(degree), window)
    elif method == "robust_lowess":
        result = _robust_lowess(points, window)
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
