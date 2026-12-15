"""Zero-dependency Windows GDI screen capture and global hotkey watcher."""

import ctypes
from ctypes import wintypes
from typing import Tuple

import numpy as np

# Virtual screen metrics
_SM_XVIRTUALSCREEN = 76
_SM_YVIRTUALSCREEN = 77
_SM_CXVIRTUALSCREEN = 78
_SM_CYVIRTUALSCREEN = 79

_SRCCOPY = 0x00CC0020
_CAPTUREBLT = 0x40000000

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

_user32.GetSystemMetrics.argtypes = [ctypes.c_int]
_user32.GetSystemMetrics.restype = ctypes.c_int
_user32.GetDC.argtypes = [wintypes.HWND]
_user32.GetDC.restype = wintypes.HDC
_user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
_user32.ReleaseDC.restype = ctypes.c_int
_user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
_user32.GetAsyncKeyState.restype = ctypes.c_short

_gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
_gdi32.CreateCompatibleDC.restype = wintypes.HDC
_gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
_gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
_gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
_gdi32.SelectObject.restype = wintypes.HGDIOBJ
_gdi32.BitBlt.argtypes = [
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.DWORD,
]
_gdi32.BitBlt.restype = wintypes.BOOL
_gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
_gdi32.DeleteObject.restype = wintypes.BOOL
_gdi32.DeleteDC.argtypes = [wintypes.HDC]
_gdi32.DeleteDC.restype = wintypes.BOOL
_gdi32.GetDIBits.argtypes = [
    wintypes.HDC,
    wintypes.HBITMAP,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.UINT,
]
_gdi32.GetDIBits.restype = ctypes.c_int


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


def get_virtual_screen_bounds() -> Tuple[int, int, int, int]:
    """Return (left, top, width, height) covering all connected monitors."""
    vx = _user32.GetSystemMetrics(_SM_XVIRTUALSCREEN)
    vy = _user32.GetSystemMetrics(_SM_YVIRTUALSCREEN)
    vw = _user32.GetSystemMetrics(_SM_CXVIRTUALSCREEN)
    vh = _user32.GetSystemMetrics(_SM_CYVIRTUALSCREEN)
    return vx, vy, vw, vh


def capture_region(x: int, y: int, width: int, height: int) -> np.ndarray:
    """Capture screen rectangle (x, y, width, height) as RGB uint8 numpy array (H, W, 3)."""
    w = max(1, int(width))
    h = max(1, int(height))

    hdc_src = _user32.GetDC(None)
    if not hdc_src:
        raise RuntimeError("無法取得螢幕裝置內容 (GetDC failed)。")

    hdc_mem = None
    hbmp = None
    old_obj = None
    try:
        hdc_mem = _gdi32.CreateCompatibleDC(hdc_src)
        hbmp = _gdi32.CreateCompatibleBitmap(hdc_src, w, h)
        old_obj = _gdi32.SelectObject(hdc_mem, hbmp)

        ok = _gdi32.BitBlt(
            hdc_mem, 0, 0, w, h, hdc_src, int(x), int(y), _SRCCOPY | _CAPTUREBLT
        )
        if not ok:
            err = ctypes.get_last_error()
            raise RuntimeError(f"螢幕擷取失敗 (BitBlt error={err})。")

        bmi = _BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = -h  # Top-down DIB
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        buf = np.empty((h, w, 4), dtype=np.uint8)
        lines = _gdi32.GetDIBits(
            hdc_mem,
            hbmp,
            0,
            h,
            ctypes.c_void_p(buf.ctypes.data),
            ctypes.byref(bmi),
            0,
        )
        if lines <= 0:
            raise RuntimeError("無法讀取擷取影像位元資料 (GetDIBits failed)。")

        # BGRA -> RGB
        return buf[:, :, 2::-1].copy()
    finally:
        if hdc_mem and old_obj:
            _gdi32.SelectObject(hdc_mem, old_obj)
        if hbmp:
            _gdi32.DeleteObject(hbmp)
        if hdc_mem:
            _gdi32.DeleteDC(hdc_mem)
        _user32.ReleaseDC(None, hdc_src)


def capture_full_virtual_screen() -> Tuple[np.ndarray, Tuple[int, int, int, int]]:
    """Capture the entire virtual desktop and return (rgb_array, (vx, vy, vw, vh))."""
    vx, vy, vw, vh = get_virtual_screen_bounds()
    img = capture_region(vx, vy, vw, vh)
    return img, (vx, vy, vw, vh)


VK_CODES = {
    "F8": 0x77,
    "F9": 0x78,
    "F10": 0x79,
    "F11": 0x7A,
    "F12": 0x7B,
}


class HotKeyWatcher:
    """Lightweight global key-press edge detector via GetAsyncKeyState."""

    def __init__(self, key_name: str = "F9"):
        self.key_name = key_name
        self._vk = VK_CODES.get(key_name, 0x78)
        self._was_down = False

    def set_key(self, key_name: str) -> None:
        self.key_name = key_name
        self._vk = VK_CODES.get(key_name, 0x78)
        self._was_down = False

    def poll_pressed(self) -> bool:
        """Return True once on the rising edge when the hotkey is pressed."""
        state = _user32.GetAsyncKeyState(self._vk)
        is_down = bool(state & 0x8000)
        triggered = is_down and not self._was_down
        self._was_down = is_down
        return triggered
