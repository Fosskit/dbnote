from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys

if sys.platform == "win32":
    # Use private WinDLL instances so argtypes/restype never collide with pywebview's ctypes.windll.user32.
    user32 = ctypes.WinDLL("user32")
    dwmapi = ctypes.WinDLL("dwmapi")

    GWLP_WNDPROC = -4
    WM_NCCALCSIZE = 0x0083
    WM_NCHITTEST = 0x0084
    WM_NCLBUTTONDOWN = 0x00A1
    WM_SETICON = 0x0080

    ICON_SMALL = 0
    ICON_BIG = 1
    IMAGE_ICON = 1
    LR_LOADFROMFILE = 0x0010
    LR_DEFAULTSIZE = 0x0040

    HTCLIENT = 1
    HTCAPTION = 2
    HTLEFT = 10
    HTRIGHT = 11
    HTTOP = 12
    HTTOPLEFT = 13
    HTTOPRIGHT = 14
    HTBOTTOM = 15
    HTBOTTOMLEFT = 16
    HTBOTTOMRIGHT = 17

    SWP_FRAMECHANGED = 0x0020
    SWP_NOMOVE = 0x0002
    SWP_NOSIZE = 0x0001
    SWP_NOZORDER = 0x0004

    SM_CXFRAME = 32
    SM_CYFRAME = 33
    SM_CXPADDEDBORDER = 92

    WNDPROC = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t,
        wintypes.HWND,
        ctypes.c_uint,
        wintypes.WPARAM,
        wintypes.LPARAM,
    )

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    class MARGINS(ctypes.Structure):
        _fields_ = [
            ("cxLeftWidth", ctypes.c_int),
            ("cxRightWidth", ctypes.c_int),
            ("cyTopHeight", ctypes.c_int),
            ("cyBottomHeight", ctypes.c_int),
        ]

    class NCCALCSIZE_PARAMS(ctypes.Structure):
        _fields_ = [
            ("rgrc", wintypes.RECT * 3),
            ("lppos", ctypes.c_void_p),
        ]

    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.CallWindowProcW.restype = ctypes.c_ssize_t
    user32.CallWindowProcW.argtypes = [
        ctypes.c_ssize_t,
        wintypes.HWND,
        ctypes.c_uint,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    user32.ReleaseCapture.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.SendMessageW.argtypes = [wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE,
        wintypes.LPCWSTR,
        ctypes.c_uint,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    user32.LoadImageW.restype = wintypes.HANDLE

    _KEEPALIVE: list[object] = []


def _resolve_hwnd(window: object) -> int:
    hwnd = 0
    native = getattr(window, "native", None)
    handle = getattr(native, "Handle", None)
    if handle is not None:
        try:
            hwnd = int(handle.ToInt64())
        except Exception:
            hwnd = 0
    if not hwnd:
        title = getattr(window, "title", "")
        hwnd = int(user32.FindWindowW(None, str(title)))
    return hwnd


def set_app_user_model_id(app_id: str = "Fosskit.DBNote") -> None:
    if sys.platform != "win32":
        return
    try:
        shell32 = ctypes.WinDLL("shell32")
        shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def set_window_icon(window: object, ico_path: object) -> None:
    """Sets the Win32 taskbar and Alt+Tab icon for a PyWebView window."""
    if sys.platform != "win32" or not ico_path:
        return
    path_str = str(ico_path)
    hwnd = _resolve_hwnd(window)
    if not hwnd:
        return

    def _apply() -> None:
        h_small = user32.LoadImageW(None, path_str, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        h_big = user32.LoadImageW(None, path_str, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if h_small:
            _KEEPALIVE.append(h_small)
            user32.SendMessageW(wintypes.HWND(hwnd), WM_SETICON, ICON_SMALL, h_small)
        if h_big:
            _KEEPALIVE.append(h_big)
            user32.SendMessageW(wintypes.HWND(hwnd), WM_SETICON, ICON_BIG, h_big)
        native = getattr(window, "native", None)
        if native is not None:
            try:
                from System.Drawing import Icon as WinFormsIcon

                icon_obj = WinFormsIcon(path_str)
                _KEEPALIVE.append(icon_obj)
                native.Icon = icon_obj
            except Exception:
                pass

    native = getattr(window, "native", None)
    if native is not None and getattr(native, "InvokeRequired", False):
        from System import Action

        native.BeginInvoke(Action(_apply))
    else:
        _apply()


def start_native_drag(window: object) -> None:
    """Hands mouse drag to Windows DWM (HTCAPTION) on the UI thread so native Aero Snap works."""
    if sys.platform != "win32":
        return
    hwnd = _resolve_hwnd(window)
    if not hwnd:
        return

    def _do_drag() -> None:
        pt = POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        lparam = ((pt.y & 0xFFFF) << 16) | (pt.x & 0xFFFF)
        user32.ReleaseCapture()
        user32.SendMessageW(wintypes.HWND(hwnd), WM_NCLBUTTONDOWN, HTCAPTION, lparam)

    native = getattr(window, "native", None)
    if native is not None and getattr(native, "InvokeRequired", False):
        from System import Action

        native.BeginInvoke(Action(_do_drag))
    else:
        _do_drag()


def apply_borderless_aero_snap(window: object, titlebar_height: int = 36, controls_width: int = 136) -> None:
    """Removes the native Windows titlebar while preserving Aero Snap and edge resizing."""
    if sys.platform != "win32":
        return

    hwnd = _resolve_hwnd(window)
    if not hwnd:
        return

    # Extend 1px frame into client area for Windows 10/11 shadow & rounded corners.
    margins = MARGINS(0, 0, 1, 0)
    dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(margins))

    old_wndproc = ctypes.c_ssize_t(0)

    def wndproc(h_wnd: int, msg: int, w_param: int, l_param: int) -> int:
        if msg == WM_NCCALCSIZE and w_param == 1:
            if user32.IsZoomed(wintypes.HWND(h_wnd)):
                params = ctypes.cast(l_param, ctypes.POINTER(NCCALCSIZE_PARAMS)).contents
                pad = user32.GetSystemMetrics(SM_CXPADDEDBORDER)
                fx = user32.GetSystemMetrics(SM_CXFRAME) + pad
                fy = user32.GetSystemMetrics(SM_CYFRAME) + pad
                params.rgrc[0].left += fx
                params.rgrc[0].top += fy
                params.rgrc[0].right -= fx
                params.rgrc[0].bottom -= fy
            return 0

        if msg == WM_NCHITTEST:
            x = ctypes.c_short(l_param & 0xFFFF).value
            y = ctypes.c_short((l_param >> 16) & 0xFFFF).value
            rect = wintypes.RECT()
            user32.GetWindowRect(wintypes.HWND(h_wnd), ctypes.byref(rect))
            border = 6
            zoomed = bool(user32.IsZoomed(wintypes.HWND(h_wnd)))

            if not zoomed:
                on_left = x < rect.left + border
                on_right = x >= rect.right - border
                on_top = y < rect.top + border
                on_bottom = y >= rect.bottom - border
                if on_top and on_left:
                    return HTTOPLEFT
                if on_top and on_right:
                    return HTTOPRIGHT
                if on_bottom and on_left:
                    return HTBOTTOMLEFT
                if on_bottom and on_right:
                    return HTBOTTOMRIGHT
                if on_left:
                    return HTLEFT
                if on_right:
                    return HTRIGHT
                if on_top:
                    return HTTOP
                if on_bottom:
                    return HTBOTTOM

            if y < rect.top + titlebar_height and x < rect.right - controls_width:
                return HTCAPTION
            return HTCLIENT

        return int(user32.CallWindowProcW(old_wndproc.value, h_wnd, msg, w_param, l_param))

    cb = WNDPROC(wndproc)
    _KEEPALIVE.append(cb)
    prev = user32.SetWindowLongPtrW(
        wintypes.HWND(hwnd),
        GWLP_WNDPROC,
        ctypes.cast(cb, ctypes.c_void_p).value or 0,
    )
    old_wndproc.value = prev
    user32.SetWindowPos(
        wintypes.HWND(hwnd),
        None,
        0,
        0,
        0,
        0,
        SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER,
    )
