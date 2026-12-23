"""Windows synchronization for the background app and its management window."""
import ctypes
from ctypes import wintypes
import getpass
import hashlib
import os
import time

USER_TAG = hashlib.sha256(getpass.getuser().casefold().encode()).hexdigest()[:20]
MUTEX_NAME = 'Local\\ALToolsAdBlocker.New.Mutex.' + USER_TAG
STOP_NAME = 'Local\\ALToolsAdBlocker.New.Stop.' + USER_TAG

if os.name == 'nt':
    KERNEL = ctypes.WinDLL('kernel32', use_last_error=True)
    # Explicit types are required for 64-bit handles.
    for name, args, result in (
        ('CreateMutexW', [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE),
        ('CreateEventW', [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE),
        ('OpenEventW', [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE),
        ('SetEvent', [wintypes.HANDLE], wintypes.BOOL),
        ('ResetEvent', [wintypes.HANDLE], wintypes.BOOL),
        ('WaitForSingleObject', [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
        ('CloseHandle', [wintypes.HANDLE], wintypes.BOOL),
    ):
        function = getattr(KERNEL, name)
        function.argtypes = args
        function.restype = result


def check_windows(result):
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


class Instance:
    def __init__(self):
        self.mutex = None
        self.event = None

    def acquire(self):
        self.mutex = check_windows(KERNEL.CreateMutexW(None, False, MUTEX_NAME))
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            self.close()
            return False
        try:
            self.event = check_windows(KERNEL.CreateEventW(None, True, False, STOP_NAME))
            check_windows(KERNEL.ResetEvent(self.event))
        except Exception:
            self.close()
            raise
        return True

    def stopped(self, milliseconds=0):
        result = KERNEL.WaitForSingleObject(self.event, milliseconds)
        if result == 0xFFFFFFFF:
            raise ctypes.WinError(ctypes.get_last_error())
        return result == 0

    def close(self):
        for handle in (self.event, self.mutex):
            if handle:
                KERNEL.CloseHandle(handle)
        self.event = self.mutex = None


def request_stop():
    handle = KERNEL.OpenEventW(0x0002, False, STOP_NAME)  # EVENT_MODIFY_STATE
    if not handle:
        if ctypes.get_last_error() == 2:
            return '현재 실행 중인 백그라운드 프로그램이 없습니다.'
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        check_windows(KERNEL.SetEvent(handle))
    finally:
        KERNEL.CloseHandle(handle)
    return '정상 종료를 요청했습니다. 잠시 후 백그라운드 프로그램이 종료됩니다.'


def monitor_running():
    """Read the named monitor event without signaling or resetting it."""
    handle = KERNEL.OpenEventW(0x100000, False, STOP_NAME)  # SYNCHRONIZE only
    if not handle:
        if ctypes.get_last_error() == 2:
            return False
        raise ctypes.WinError(ctypes.get_last_error())
    KERNEL.CloseHandle(handle)
    return True


def _signal(action):
    name=MUTEX_NAME.replace('.Mutex.', '.Management.')+'.'+action
    event=KERNEL.OpenEventW(0x0002,False,name)
    if not event:
        if ctypes.get_last_error()==2:return False
        raise ctypes.WinError(ctypes.get_last_error())
    try:check_windows(KERNEL.SetEvent(event));return True
    finally:KERNEL.CloseHandle(event)


def wake_existing():
    return _signal('Show')


def close_existing():
    return _signal('Quit')


class ManagementSession:
    def __init__(self):
        self.mutex = self.event = None
        self.quit_event = None
        self.name = MUTEX_NAME.replace('.Mutex.', '.Management.')

    def acquire(self):
        k = KERNEL
        self.mutex = check_windows(k.CreateMutexW(None, False, self.name))
        exists = ctypes.get_last_error() == 183
        if exists:
            k.CloseHandle(self.mutex);self.mutex = None
            deadline = time.monotonic() + 2
            while True:
                event = k.OpenEventW(0x0002, False, self.name + '.Show')
                if event:
                    try:check_windows(k.SetEvent(event))
                    finally:k.CloseHandle(event)
                    return False
                if time.monotonic() >= deadline:
                    raise RuntimeError('management_window_wake_unavailable')
                time.sleep(.05)  # Only the window-creation race, never a watcher.
        try:
            self.event = check_windows(k.CreateEventW(None, False, False, self.name + '.Show'))
            self.quit_event = check_windows(k.CreateEventW(None, False, False, self.name + '.Quit'))
        except Exception:
            self.close();raise
        return True

    def show_requested(self):
        result = KERNEL.WaitForSingleObject(self.event, 0)
        if result == 0xffffffff:raise ctypes.WinError(ctypes.get_last_error())
        return result == 0

    def exit_requested(self):
        result=KERNEL.WaitForSingleObject(self.quit_event,0)
        if result==0xffffffff:raise ctypes.WinError(ctypes.get_last_error())
        return result==0

    def close(self):
        for handle in (self.quit_event, self.event, self.mutex):
            if handle:KERNEL.CloseHandle(handle)
        self.event = self.mutex = None
        self.quit_event = None
