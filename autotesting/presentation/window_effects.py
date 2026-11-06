"""Windows 原生窗口外观；不改变 Qt 控件的数据与交互。"""


def enable_native_rounding(hwnd: int, *, small: bool = False) -> bool:
    """使用 DWM 圆角裁剪整个窗口，包括子控件背后的背景。"""
    import ctypes
    from ctypes import wintypes

    set_attribute = ctypes.WinDLL("dwmapi").DwmSetWindowAttribute
    set_attribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    set_attribute.restype = wintypes.LONG
    preference = ctypes.c_int(3 if small else 2)  # DWMWCP_ROUNDSMALL / DWMWCP_ROUND
    # 旧版 Windows 不支持该属性时，保持其系统窗口外观。
    return set_attribute(hwnd, 33, ctypes.byref(preference), ctypes.sizeof(preference)) >= 0
