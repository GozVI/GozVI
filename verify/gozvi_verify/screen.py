# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors

"""Windows window discovery, PNG capture and global key state (ctypes + Pillow).

The window is found by process image name and/or title, never by coordinates,
so it survives resolution and display changes.  Two capture paths are tried:
PrintWindow on the window handle (works when the game is occluded) and a
desktop blit of the window rectangle (works when PrintWindow returns black).
Every capture records which path produced it and whether the frame came out
one flat colour, which is how a black fullscreen capture is caught and named
instead of silently shipped as evidence.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import time
from dataclasses import dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
try:
    dwmapi = ctypes.WinDLL("dwmapi")
except OSError:  # pragma: no cover - always present on Win10+
    dwmapi = None

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
DWMWA_EXTENDED_FRAME_BOUNDS = 9
PW_RENDERFULLCONTENT = 2

VK = {
    **{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
    **{str(d): ord(str(d)) for d in range(10)},
    " ": 0x20,
    "ENTER": 0x0D,
    "TAB": 0x09,
    "ESC": 0x1B,
    "SHIFT": 0x10,
    "CTRL": 0x11,
    "ALT": 0x12,
    **{f"F{n}": 0x6F + n for n in range(1, 25)},
}


def enable_dpi_awareness() -> None:
    """Capture in physical pixels whatever the display scaling is."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        try:
            user32.SetProcessDPIAware()
        except OSError:
            pass


enable_dpi_awareness()


@dataclass(frozen=True)
class Window:
    hwnd: int
    pid: int
    exe: str
    title: str
    rect: tuple[int, int, int, int]

    @property
    def width(self) -> int:
        return self.rect[2] - self.rect[0]

    @property
    def height(self) -> int:
        return self.rect[3] - self.rect[1]

    @property
    def area(self) -> int:
        return max(0, self.width) * max(0, self.height)

    def as_dict(self) -> dict:
        return {
            "hwnd": self.hwnd,
            "pid": self.pid,
            "exe": self.exe,
            "title": self.title,
            "rect": list(self.rect),
            "size": [self.width, self.height],
        }


def _process_exe(pid: int) -> str:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(4096)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


def _process_alive(pid: int) -> bool:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    kernel32.CloseHandle(handle)
    return True


def _window_rect(hwnd: int) -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    if dwmapi is not None:
        try:
            bounds = wintypes.RECT()
            if dwmapi.DwmGetWindowAttribute(
                hwnd,
                DWMWA_EXTENDED_FRAME_BOUNDS,
                ctypes.byref(bounds),
                ctypes.sizeof(bounds),
            ) == 0:
                rect = bounds
        except OSError:
            pass
    if not (rect.right or rect.bottom):
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return (rect.left, rect.top, rect.right, rect.bottom)


def _window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


_ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def visible_windows() -> list[Window]:
    """Every visible top-level window that has a title, with its process image."""
    found: list[Window] = []

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        title = _window_title(hwnd)
        if not title:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = _process_exe(pid.value)
        found.append(Window(hwnd, pid.value, exe, title, _window_rect(hwnd)))
        return True

    user32.EnumWindows(_ENUM_PROC(callback), 0)
    return found


def find_window(
    exe: str | None = None,
    title: str | None = None,
    pids: set[int] | None = None,
    min_area: int = 0,
) -> Window | None:
    """The largest visible window matching the process image and/or title.

    ``pids`` narrows to the runner's own process tree when we know it; the exe
    check then catches the title's process, which the runner spawns.
    """
    want_exe = os.path.basename(exe).lower() if exe else None
    want_title = title.lower() if title else None
    best: Window | None = None
    for window in visible_windows():
        if want_exe and os.path.basename(window.exe).lower() != want_exe:
            continue
        if want_title and want_title not in window.title.lower():
            continue
        if min_area and window.area < min_area:
            continue
        if window.width < 320 or window.height < 200:
            continue
        if best is None or window.area > best.area:
            best = window
    return best


def _flat_stats(image) -> dict:
    """How close a frame is to one flat colour (a black/orphaned capture)."""
    small = image.convert("RGB").resize((64, 36))
    raw = small.tobytes()
    if not raw:
        return {"flat": True, "dominant_share": 1.0, "mean_luma": 0.0}
    counts: dict[bytes, int] = {}
    total_luma = 0.0
    pixels = 0
    for at in range(0, len(raw) - 2, 3):
        triple = raw[at : at + 3]
        counts[triple] = counts.get(triple, 0) + 1
        total_luma += 0.2126 * triple[0] + 0.7152 * triple[1] + 0.0722 * triple[2]
        pixels += 1
    dominant = max(counts.values()) / pixels
    mean_luma = total_luma / pixels
    return {
        "flat": dominant > 0.95 and mean_luma < 12.0,
        # A window that has not painted yet comes out one or two colours with a
        # normal luma, which the black-frame test does not catch. It is not a
        # rendered frame either, so it is named instead of shipped as evidence.
        "blank": len(counts) <= 2,
        "colours": len(counts),
        "dominant_share": round(dominant, 3),
        "mean_luma": round(mean_luma, 1),
    }


def capture(window: Window, path, note: str | None = None) -> dict:
    """Grab the window's pixels to a PNG; report how and whether it looks real."""
    from PIL import ImageGrab  # imported lazily so 'parse'/'doctor' work without Pillow

    path = str(path)
    attempts: list[dict] = []
    image = None
    method = None

    try:
        image = ImageGrab.grab(window=window.hwnd)
        stats = _flat_stats(image)
        attempts.append({"method": "printwindow", **stats})
        if not stats["flat"]:
            method = "printwindow"
        else:
            image = None
    except Exception as exc:  # noqa: BLE001 - any backend failure falls through
        attempts.append({"method": "printwindow", "error": f"{type(exc).__name__}: {exc}"})

    if image is None:
        try:
            image = ImageGrab.grab(bbox=window.rect, all_screens=True)
            stats = _flat_stats(image)
            attempts.append({"method": "desktop-blt", **stats})
            method = "desktop-blt"
        except Exception as exc:  # noqa: BLE001
            attempts.append({"method": "desktop-blt", "error": f"{type(exc).__name__}: {exc}"})
            image = None

    if image is None:
        return {"path": path, "ok": False, "method": None, "attempts": attempts, "note": note}

    image.save(path, "PNG")
    stats = _flat_stats(image)
    return {
        "path": path,
        "ok": True,
        "method": method,
        "attempts": attempts,
        "size": list(image.size),
        "flat": stats["flat"],
        "blank": stats["blank"],
        "colours": stats["colours"],
        "dominant_share": stats["dominant_share"],
        "mean_luma": stats["mean_luma"],
        "window": window.as_dict(),
        "note": note,
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }


def display_mode() -> dict | None:
    """The desktop's current mode: what the title presents into, without a new dependency."""
    gdi32 = ctypes.WinDLL("gdi32")
    hdc = user32.GetDC(0)
    if not hdc:
        return None
    try:
        width = gdi32.GetDeviceCaps(hdc, 8)       # HORZRES
        height = gdi32.GetDeviceCaps(hdc, 10)     # VERTRES
        refresh = gdi32.GetDeviceCaps(hdc, 116)   # VREFRESH
    except OSError:
        return None
    finally:
        user32.ReleaseDC(0, hdc)
    return {"width": width, "height": height, "refresh_hz": refresh or None}


# -- keys --------------------------------------------------------------
def key_down(name: str) -> bool:
    code = VK.get(name.upper(), None)
    if code is None:
        raise ValueError(f"unknown key {name!r}; use a letter, digit, F1..F24, SPACE, ENTER")
    return bool(user32.GetAsyncKeyState(code) & 0x8000)


def wait_press(name: str, timeout: float, stop=None) -> bool:
    """Wait for a fresh press (key released first), polling every 40 ms."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if stop is not None and stop.is_set():
            return False
        if not key_down(name):
            break
        time.sleep(0.04)
    while time.monotonic() < deadline:
        if stop is not None and stop.is_set():
            return False
        if key_down(name):
            return True
        time.sleep(0.04)
    return False
