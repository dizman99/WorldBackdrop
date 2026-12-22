"""Start with Windows: manages one entry in the per-user Run registry key.

The entry can be switched off in Windows (Task Manager / Settings > Startup apps) too;
that state is stored under StartupApproved and is respected here.
"""
import os
import sys
import winreg

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
VALUE_NAME = "WorldBackdrop"
ENABLED_BLOB = bytes([2, 0, 0, 0]) + bytes(8)       # same value Task Manager writes for "enabled"
HKCU = winreg.HKEY_CURRENT_USER


def command():
    """Command line that starts the app: the EXE when frozen, else pythonw + app.py."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")     # no console window at logon
    if os.path.exists(pyw):
        exe = pyw
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
    return f'"{exe}" "{script}"'


def _run_value():
    try:
        with winreg.OpenKey(HKCU, RUN_KEY) as k:
            return winreg.QueryValueEx(k, VALUE_NAME)[0]
    except OSError:
        return None


def is_enabled():
    if _run_value() is None:
        return False
    try:
        with winreg.OpenKey(HKCU, APPROVED_KEY) as k:
            data = winreg.QueryValueEx(k, VALUE_NAME)[0]
            if data and data[0] not in (2, 6):          # disabled via Task Manager / Settings
                return False
    except OSError:
        pass                                           # no entry = enabled
    return True


def set_enabled(flag):
    if flag:
        with winreg.CreateKey(HKCU, RUN_KEY) as k:
            winreg.SetValueEx(k, VALUE_NAME, 0, winreg.REG_SZ, command())
        try:
            with winreg.OpenKey(HKCU, APPROVED_KEY, 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, VALUE_NAME, 0, winreg.REG_BINARY, ENABLED_BLOB)
        except OSError:
            pass
    else:
        for key in (RUN_KEY, APPROVED_KEY):
            try:
                with winreg.OpenKey(HKCU, key, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, VALUE_NAME)
            except OSError:
                pass


def refresh():
    """Keep an existing entry pointing at the current location (moved folder, new EXE)."""
    cur = _run_value()
    if cur is not None and cur != command():
        with winreg.CreateKey(HKCU, RUN_KEY) as k:
            winreg.SetValueEx(k, VALUE_NAME, 0, winreg.REG_SZ, command())
