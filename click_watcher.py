"""Click detection on the Windows desktop (wallpaper area) and monitor helpers."""
import ctypes
import threading
from ctypes import wintypes
from typing import Callable, Union

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

HWND = wintypes.HWND
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = HWND
user32.GetParent.argtypes = [HWND]
user32.GetParent.restype = HWND
user32.GetClassNameW.argtypes = [HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = wintypes.SHORT
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.ScreenToClient.argtypes = [HWND, ctypes.POINTER(wintypes.POINT)]
user32.ScreenToClient.restype = wintypes.BOOL
user32.SendMessageW.argtypes = [HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = wintypes.LPARAM
user32.GetWindowThreadProcessId.argtypes = [HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.VirtualAllocEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t,
                                    wintypes.DWORD, wintypes.DWORD]
kernel32.VirtualAllocEx.restype = ctypes.c_void_p
kernel32.VirtualFreeEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t,
                                   wintypes.DWORD]
kernel32.VirtualFreeEx.restype = wintypes.BOOL
kernel32.WriteProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                        ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
kernel32.WriteProcessMemory.restype = wintypes.BOOL
kernel32.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                       ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
kernel32.ReadProcessMemory.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL

MonEnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HDC,
                                 ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                                       MonEnumProc, wintypes.LPARAM]
user32.EnumDisplayMonitors.restype = wintypes.BOOL

SHELL_HOSTS = ("Progman", "WorkerW")
LVM_HITTEST = 0x1012
VK_LBUTTON, VK_RBUTTON = 0x01, 0x02
SM_SWAPBUTTON = 23


class LVHITTESTINFO(ctypes.Structure):
    _fields_ = [("pt", wintypes.POINT), ("flags", wintypes.UINT),
                ("iItem", ctypes.c_int), ("iSubItem", ctypes.c_int),
                ("iGroup", ctypes.c_int)]


def class_name(hwnd):
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def monitor_rects():
    out = []

    def cb(_h, _dc, r, _lp):
        rc = r.contents
        out.append((rc.left, rc.top, rc.right, rc.bottom))
        return True
    user32.EnumDisplayMonitors(None, None, MonEnumProc(cb), 0)
    return out


def desktop_target(hwnd):
    """Returns (is_desktop, listview_hwnd or None)."""
    if not hwnd:
        return False, None
    cls = class_name(hwnd)
    if cls in SHELL_HOSTS or cls == "SHELLDLL_DefView":
        return True, None
    if cls == "SysListView32":
        parent = user32.GetParent(hwnd)
        pcls = class_name(parent)
        if pcls == "SHELLDLL_DefView" and class_name(user32.GetParent(parent)) in SHELL_HOSTS:
            return True, hwnd
        if pcls in SHELL_HOSTS:
            # shell replacements (e.g. WinRust) hang the list view directly below their own Progman
            return True, hwnd
    return False, None

def icon_at(listview, x, y):
    """True if a desktop icon is located at screen position (x, y)."""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(listview, ctypes.byref(pid))
    proc = kernel32.OpenProcess(0x0008 | 0x0010 | 0x0020, False, pid.value)
    if not proc:
        return False
    mem = None
    try:
        pt = wintypes.POINT(x, y)
        user32.ScreenToClient(listview, ctypes.byref(pt))
        info = LVHITTESTINFO(pt=pt, iItem=-2)
        size = ctypes.sizeof(info)
        mem = kernel32.VirtualAllocEx(proc, None, size, 0x3000, 0x04)
        if not mem:
            return False
        n = ctypes.c_size_t()
        kernel32.WriteProcessMemory(proc, mem, ctypes.byref(info), size, ctypes.byref(n))
        user32.SendMessageW(listview, LVM_HITTEST, 0, mem)
        kernel32.ReadProcessMemory(proc, mem, ctypes.byref(info), size, ctypes.byref(n))
        return info.iItem >= 0
    except Exception:
        return False
    finally:
        if mem:
            kernel32.VirtualFreeEx(proc, mem, 0, 0x8000)
        kernel32.CloseHandle(proc)


def cursor_pos():
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt


class ClickWatcher:
    """resolve(x, y) -> id or None (screen coordinates); on_hit(id) is called on a hit."""

    def __init__(self, resolve, on_hit, poll_ms=30,
                 check_icons: Union[bool, Callable[[], bool]] = True):
        self.resolve = resolve
        self.on_hit = on_hit
        self.poll = poll_ms / 1000.0
        self.check_icons = check_icons
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, name="clickwatcher", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        vk = VK_RBUTTON if user32.GetSystemMetrics(SM_SWAPBUTTON) else VK_LBUTTON
        was = False
        while not self._stop.is_set():
            down = bool(user32.GetAsyncKeyState(vk) & 0x8000)
            if down and not was:
                try:
                    self._click()
                except Exception as e:
                    print(f"[click] error: {e!r}")
            was = down
            self._stop.wait(self.poll)

    def _click(self):
        pt = cursor_pos()
        item = self.resolve(pt.x, pt.y)
        if item is None:
            return
        ok, lv = desktop_target(user32.WindowFromPoint(pt))
        if not ok:
            return
        chk = self.check_icons() if callable(self.check_icons) else self.check_icons
        if chk and lv and icon_at(lv, pt.x, pt.y):
            return
        self.on_hit(item)


if __name__ == "__main__":
    import time
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    print("Monitors (left, top, right, bottom):", monitor_rects())
    print("Move the mouse; Ctrl+C quits.")
    last = None
    while True:
        pt = cursor_pos()
        hwnd = user32.WindowFromPoint(pt)
        ok, lv = desktop_target(hwnd)
        icon = icon_at(lv, pt.x, pt.y) if lv else None
        state = (class_name(hwnd), ok, icon)
        if state != last:
            print(f"({pt.x},{pt.y})  class={state[0]!r}  desktop={ok}  icon={icon}")
            last = state
        time.sleep(0.2)
