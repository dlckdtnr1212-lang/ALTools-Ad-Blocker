"""Explicit startup management scoped to the independent NEW-01 Run value."""
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path
import subprocess
import sys
import winreg

from app_info import application_command, application_target
from management_session import KERNEL, USER_TAG, check_windows

RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
APPROVED_KEY = r'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run'
RUN_VALUE = 'ALTools_Ad_Blocker_New'
RUN_VIEW = winreg.KEY_WOW64_64KEY


class StartupManager:
    def __init__(self, backend):
        self.backend = backend

    def status(self):
        backend = self.backend
        with backend.lock():
            current = backend.current()
            if current is None:
                return dict(label='등록 없음', entries=[])
            if current != backend.expected():
                return dict(label='동명 시작 항목 확인 필요', entries=[])
            label = ('Windows에서 사용 안 함 또는 상태 확인 필요' if backend.disabled()
                     else '로그인 자동시작 등록됨')
            return dict(label=label, entries=[dict(target=str(application_target()))])

    def apply(self, enable=True):
        backend = self.backend
        with backend.lock():
            current = backend.current()
            expected = backend.expected()
            if current is not None and current != expected:
                raise OSError('동명 시작 항목이 있습니다. 기존 등록을 보존합니다.')
            if enable:
                if backend.disabled():
                    raise OSError('Windows 시작프로그램에서 이 항목을 사용으로 변경하세요.')
                if current is None:
                    backend.write_run(expected)
                if backend.current() != expected:
                    raise OSError('자동시작 등록 확인에 실패했습니다.')
                return f'자동시작 등록 확인 · {application_target()}'
            if current is not None:
                backend.remove_run(current)
            if backend.current() is not None:
                raise OSError('자동시작 해제 확인에 실패했습니다.')
            return '자동시작 해제 확인 · 백그라운드 실행 상태 유지'


class WindowsStartup:
    @contextmanager
    def lock(self):
        KERNEL.ReleaseMutex.argtypes = [wintypes.HANDLE]
        KERNEL.ReleaseMutex.restype = wintypes.BOOL
        handle = check_windows(KERNEL.CreateMutexW(
            None, False, 'Local\\ALToolsAdBlocker.New.Startup.' + USER_TAG))
        acquired = False
        try:
            acquired = KERNEL.WaitForSingleObject(handle, 10000) in (0, 0x80)
            if not acquired:
                raise OSError('자동시작 설정 잠금 시간 초과')
            yield
        finally:
            if acquired:
                KERNEL.ReleaseMutex(handle)
            KERNEL.CloseHandle(handle)

    def read(self, root, path, name):
        try:
            with winreg.OpenKey(root, path, 0, winreg.KEY_READ | RUN_VIEW) as key:
                return winreg.QueryValueEx(key, name)
        except FileNotFoundError:
            return None

    def current(self):
        return self.read(winreg.HKEY_CURRENT_USER, RUN_KEY, RUN_VALUE)

    def expected(self):
        command = application_command('--autostart')
        if not getattr(sys, 'frozen', False):
            windowless = Path(command[0]).with_name('pythonw.exe')
            if windowless.is_file():
                command[0] = str(windowless)
        return subprocess.list2cmdline(command), winreg.REG_SZ

    def disabled(self):
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            approval = self.read(root, APPROVED_KEY, RUN_VALUE)
            if approval is not None:
                data = approval[0]
                if not isinstance(data, bytes) or len(data) < 12:
                    return True
                if int.from_bytes(data[:4], 'little') not in (2, 6):
                    return True
        return False

    def write_run(self, entry):
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                                winreg.KEY_READ | winreg.KEY_WRITE | RUN_VIEW) as key:
            try:
                current = winreg.QueryValueEx(key, RUN_VALUE)
            except FileNotFoundError:
                current = None
            if current is not None and current != entry:
                raise OSError('자동시작 등록 항목이 변경되었습니다.')
            command, kind = entry
            winreg.SetValueEx(key, RUN_VALUE, 0, kind, command)

    def remove_run(self, expected):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_READ | winreg.KEY_WRITE | RUN_VIEW) as key:
            if winreg.QueryValueEx(key, RUN_VALUE) != expected:
                raise OSError('자동시작 등록 항목이 변경되었습니다.')
            winreg.DeleteValue(key, RUN_VALUE)
