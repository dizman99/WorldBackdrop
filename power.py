"""Power and session state helpers: idle time, screensaver, battery, session lock."""
import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
user32.OpenInputDesktop.restype = wintypes.HANDLE
user32.SwitchDesktop.argtypes = [wintypes.HANDLE]
user32.SwitchDesktop.restype = wintypes.BOOL
user32.CloseDesktop.argtypes = [wintypes.HANDLE]

DESKTOP_SWITCHDESKTOP = 0x0100
SPI_GETSCREENSAVERRUNNING = 0x0072


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

kernel32.GetTickCount.restype = wintypes.DWORD


def idle_seconds():
    try:
        li = LASTINPUTINFO()
        li.cbSize = ctypes.sizeof(li)
        if not user32.GetLastInputInfo(ctypes.byref(li)):
            return 0.0
        return ((kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return 0.0


def screensaver_timeout_s():
    """0 if the screensaver is disabled, otherwise its timeout in seconds."""
    try:
        active = wintypes.BOOL()
        t = wintypes.UINT()
        user32.SystemParametersInfoW(0x0010, 0, ctypes.byref(active), 0)  # GETSCREENSAVEACTIVE
        user32.SystemParametersInfoW(0x000E, 0, ctypes.byref(t), 0)       # GETSCREENSAVETIMEOUT
        return int(t.value) if active.value else 0
    except Exception:
        return 0


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [("ACLineStatus", wintypes.BYTE), ("BatteryFlag", wintypes.BYTE),
                ("BatteryLifePercent", wintypes.BYTE), ("SystemStatusFlag", wintypes.BYTE),
                ("BatteryLifeTime", wintypes.DWORD), ("BatteryFullLifeTime", wintypes.DWORD)]


def on_battery():
    try:
        st = SYSTEM_POWER_STATUS()
        if not kernel32.GetSystemPowerStatus(ctypes.byref(st)):
            return False
        return st.ACLineStatus == 0      # 1 = mains, 128 = no battery, 255 = unknown
    except Exception:
        return False


def screensaver_running():
    try:
        b = wintypes.BOOL()
        ok = user32.SystemParametersInfoW(SPI_GETSCREENSAVERRUNNING, 0, ctypes.byref(b), 0)
        return bool(ok and b.value)
    except Exception:
        return False


def session_locked():
    """Heuristic: while the session is locked, the input desktop is not reachable."""
    try:
        h = user32.OpenInputDesktop(0, False, DESKTOP_SWITCHDESKTOP)
        if not h:
            return True
        ok = user32.SwitchDesktop(h)
        user32.CloseDesktop(h)
        return not ok
    except Exception:
        return False
