"""Independent NEW-02 popup detection and verified close handling."""
import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass
import os
from pathlib import Path
import time

import psutil


@dataclass(frozen=True)
class PopupProfile:
    """An observed popup host and its permitted window action."""
    exe: Path
    window_class: str = '#32770'
    close: bool = False
    owned_by_class: str = ''


# AYPop and ALTools popats hosts share #32770 for bottom-right popups.
# Protected windows are filtered out in can_close() by top-level and child text.
POPUP_PROFILES = (
    PopupProfile(Path(r'D:\ALYac\AYPop.aye'), close=True),
    PopupProfile(Path(r'C:\Program Files (x86)\ESTsoft\ALYac\AYPop.aye'), close=True),
    PopupProfile(Path(r'C:\Program Files\ESTsoft\ALYac\AYPop.aye'), close=True),
    # The common ALTools banner in ALCapture is owned by a hidden helper frame.
    PopupProfile(Path(r'C:\Program Files (x86)\ESTsoft\ALCapture\popats.exe'),
                 close=True, owned_by_class='AfxFrameOrView140su'),
    *(PopupProfile(Path(r'C:\Program Files (x86)\ESTsoft') / product / 'popats.exe',
                  close=True, owned_by_class='AfxFrameOrView140su') for product in ('ALZip', 'ALSee', 'ALSong')),
    PopupProfile(Path(r'C:\Program Files\ESTsoft\ALPDF\popats.exe'), close=True, owned_by_class='AfxFrameOrView140su'),
)

# Assign the existing exact host paths to settings without changing their profiles.
PRODUCT_BY_PATH = {os.path.normcase(profile.exe): profile.exe.parent.name.casefold()
                   for profile in POPUP_PROFILES}


PROTECTED_TITLE_TERMS = (
    '악성코드', '악성 코드', '바이러스 탐지', '위협 탐지', '검역', '실시간 보호',
    '설정', 'malware', 'threat detected', 'quarantine', 'real-time protection', 'settings',
    '바이러스', '랜섬웨어', '위협', '치료', '격리', '정밀검사', '빠른검사', '예약검사',
    '업데이트', '엔진', '실시간 감시', '자가보호', '자가 보호', '방화벽', '취약점',
    'virus', 'ransomware', 'update',
)


def protected_title(title):
    text = title.casefold()
    return any(term in text for term in PROTECTED_TITLE_TERMS)


@dataclass(frozen=True)
class Candidate:
    hwnd: int
    pid: int
    thread: int
    created: float
    exe: str
    window_class: str
    close: bool
    title: str = ''
    owned_by_class: str = ''

    @property
    def identity(self):
        return self.hwnd, self.pid, self.thread, self.created, self.exe, self.window_class


class PopupEngine:
    def __init__(self, read_settings, log, *, windows=None,
                 profiles=POPUP_PROFILES, clock=time.monotonic):
        self.read_settings = read_settings
        self.log = log
        self.profiles = profiles
        self.windows = windows if windows is not None else Windows()
        self.clock = clock
        self.attempted = {}
        self.observed = set()
        self.scan_failed = False

    @staticmethod
    def enabled(settings):
        return settings['enabled'] is True and not settings['error']

    def tick(self):
        for identity, (candidate, deadline) in tuple(self.attempted.items()):
            current = self.windows.identity_state(candidate)
            if deadline is not None:
                if current == 'absent':
                    self.log.info('광고 팝업 창 지연 소멸 확인: HWND %s', candidate.hwnd)
                    self.log.info('광고 팝업 창 종료 확인: PID %s, HWND %s, 경로 %s',
                                  candidate.pid, candidate.hwnd, candidate.exe)
                elif current != 'same' or self.clock() >= deadline:
                    self.log.warning('광고 팝업 창 종료 미확인 (%s): HWND %s', current, candidate.hwnd)
                else:
                    continue
            if current in ('absent', 'changed'):
                del self.attempted[identity]
            else:
                self.attempted[identity] = candidate, None

        settings = self.read_settings()
        if not self.enabled(settings):
            self.observed.clear()
            return
        try:
            candidates = tuple(self.windows.candidates(self.profiles))
        except OSError as exc:
            if not self.scan_failed:
                self.log.warning('광고 팝업 창 조회 실패: %s', exc)
            self.scan_failed = True
            return
        self.scan_failed = False
        observed = set()
        for candidate in candidates:
            product = PRODUCT_BY_PATH.get(os.path.normcase(candidate.exe))
            product_enabled = settings.get('products', {}).get(product, True)
            action = ('감지만 수행' if not candidate.close else
                      '정상 닫기 대상' if product_enabled else '제품별 설정으로 제외')
            observation = candidate.identity, action
            observed.add(observation)
            if observation not in self.observed:
                self.log.info('팝업 후보 감지 (%s): PID %s, HWND %s, 클래스 %s, 제목 %r, 경로 %s',
                              action, candidate.pid, candidate.hwnd, candidate.window_class,
                              candidate.title, candidate.exe)
            if not candidate.close or not product_enabled:
                continue
            if candidate.identity in self.attempted:
                continue
            if not self.windows.recheck(candidate):
                if self.windows.identity_state(candidate) == 'absent':
                    self.log.info('닫기 요청 전 광고 팝업 창 소멸: HWND %s', candidate.hwnd)
                continue
            latest = self.read_settings()
            if not self.enabled(latest) or not latest.get('products', {}).get(product, True):
                continue
            self.attempted[candidate.identity] = candidate, None
            delivered = self.windows.click_close(candidate)
            current = self.windows.identity_state(candidate)
            if not delivered:
                self.log.warning('광고 팝업 닫기 전달 실패: HWND %s', candidate.hwnd)
            elif current == 'absent':
                self.log.info('광고 팝업 창 종료 확인: PID %s, HWND %s, 경로 %s',
                              candidate.pid, candidate.hwnd, candidate.exe)
            elif current == 'same':
                self.log.info('광고 팝업 창 닫기 요청: PID %s, HWND %s',
                              candidate.pid, candidate.hwnd)
                self.attempted[candidate.identity] = candidate, self.clock() + 1.0
            else:
                self.log.warning('광고 팝업 창 신원 재확인 실패 (%s): HWND %s',
                                 current, candidate.hwnd)
        self.observed = observed


class MonitorInfo(c.Structure):
    _fields_ = [('size', w.DWORD), ('monitor', w.RECT), ('work', w.RECT), ('flags', w.DWORD)]


class Windows:
    def __init__(self):
        self.user = c.WinDLL('user32', use_last_error=True)
        self.visit = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        for name, args, result in (
            ('EnumWindows', [self.visit, w.LPARAM], w.BOOL),
            ('EnumChildWindows', [w.HWND, self.visit, w.LPARAM], w.BOOL),
            ('GetWindowThreadProcessId', [w.HWND, c.POINTER(w.DWORD)], w.DWORD),
            ('GetClassNameW', [w.HWND, w.LPWSTR, c.c_int], c.c_int),
            ('GetWindow', [w.HWND, w.UINT], w.HWND),
            ('GetAncestor', [w.HWND, w.UINT], w.HWND),
            ('GetWindowLongW', [w.HWND, c.c_int], w.LONG),
            ('GetWindowTextW', [w.HWND, w.LPWSTR, c.c_int], c.c_int),
            ('IsWindow', [w.HWND], w.BOOL),
            ('IsWindowVisible', [w.HWND], w.BOOL),
            ('IsWindowEnabled', [w.HWND], w.BOOL),
            ('IsIconic', [w.HWND], w.BOOL),
            ('GetWindowRect', [w.HWND, c.POINTER(w.RECT)], w.BOOL),
            ('MonitorFromWindow', [w.HWND, w.DWORD], w.HMONITOR),
            ('GetMonitorInfoW', [w.HMONITOR, c.POINTER(MonitorInfo)], w.BOOL),
            ('SendMessageTimeoutW', [w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT,
                                     w.UINT, c.POINTER(c.c_size_t)], w.LPARAM),
        ):
            function = getattr(self.user, name)
            function.argtypes, function.restype = args, result

    def windows(self):
        handles = []

        @self.visit
        def visit(hwnd, _):
            handles.append(hwnd)
            return True

        if not self.user.EnumWindows(visit, 0):
            raise c.WinError(c.get_last_error())
        return handles

    def window_class(self, hwnd):
        value = c.create_unicode_buffer(256)
        return value.value if self.user.GetClassNameW(hwnd, value, len(value)) else ''

    def owner_ids(self, hwnd):
        pid = w.DWORD()
        thread = self.user.GetWindowThreadProcessId(hwnd, c.byref(pid))
        return pid.value, thread

    def bottom_right(self, hwnd):
        mon = self.user.MonitorFromWindow(hwnd, 0)  # MONITOR_DEFAULTTONULL
        info = MonitorInfo(size=c.sizeof(MonitorInfo))
        rect = w.RECT()
        if not mon or not self.user.GetMonitorInfoW(mon, c.byref(info)):
            return False
        if not self.user.GetWindowRect(hwnd, c.byref(rect)):
            return False
        work = info.work
        return (0 < rect.right - rect.left <= (work.right - work.left) / 2
                and 0 < rect.bottom - rect.top <= (work.bottom - work.top) * .6
                and rect.left >= work.left - 8 and rect.top >= work.top - 8
                and -8 <= work.right - rect.right <= 64
                and -8 <= work.bottom - rect.bottom <= 64)

    def is_popup(self, hwnd):
        user = self.user
        style = user.GetWindowLongW(hwnd, -16)
        return (bool(style & 0x80000000) and not style & 0x40000000
                and user.GetAncestor(hwnd, 2) == hwnd
                and user.IsWindowVisible(hwnd) and not user.IsIconic(hwnd)
                and self.bottom_right(hwnd))

    def matches_popup_owner(self, hwnd, pid, owned_by_class):
        owner = self.user.GetWindow(hwnd, 4)  # GW_OWNER
        if not owner:
            return not owned_by_class
        return (bool(owned_by_class) and self.owner_ids(owner)[0] == pid
                and not self.user.IsWindowVisible(owner)
                and self.window_class(owner) == owned_by_class)

    def window_title(self, hwnd):
        title = c.create_unicode_buffer(512)
        c.set_last_error(0)
        length = self.user.GetWindowTextW(hwnd, title, len(title))
        if length >= len(title) - 1 or (not length and c.get_last_error()):
            return ''
        return title.value

    def can_close(self, hwnd, *, require_banner=False):
        title = c.create_unicode_buffer(512)
        c.set_last_error(0)
        length = self.user.GetWindowTextW(hwnd, title, len(title))
        if length >= len(title) - 1 or (not length and c.get_last_error()):
            return False
        if not self.user.IsWindowEnabled(hwnd) or protected_title(title.value):
            return False
        found_protected = False
        found_banner = False
        child_title = c.create_unicode_buffer(512)

        @self.visit
        def visit_child(child_hwnd, _):
            nonlocal found_protected, found_banner
            c.set_last_error(0)
            child_len = self.user.GetWindowTextW(child_hwnd, child_title, len(child_title))
            if child_len > 0 and protected_title(child_title.value):
                found_protected = True
                return False
            if require_banner and self.window_class(child_hwnd) == 'alad2_web_banner1':
                found_banner = bool(found_banner or self.user.IsWindowVisible(child_hwnd))
            return True

        self.user.EnumChildWindows(hwnd, visit_child, 0)
        return not found_protected and (not require_banner or found_banner)

    def candidates(self, profiles):
        by_signature = {(p.window_class, os.path.normcase(p.exe)): p for p in profiles}
        classes = {p.window_class for p in profiles}
        for hwnd in self.windows():
            if not self.user.IsWindowVisible(hwnd):
                continue
            window_class = self.window_class(hwnd)
            if window_class not in classes or not self.is_popup(hwnd):
                continue
            pid, thread = self.owner_ids(hwnd)
            if not pid or not thread or pid == os.getpid():
                continue
            try:
                process = psutil.Process(pid)
                exe = process.exe()
                profile = by_signature.get((window_class, os.path.normcase(exe)))
                if profile is None:
                    continue
                created = process.create_time()
            except (psutil.Error, OSError):
                continue
            owned_by_class = profile.owned_by_class if self.user.GetWindow(hwnd, 4) else ''
            if not self.matches_popup_owner(hwnd, pid, owned_by_class):
                continue
            yield Candidate(hwnd, pid, thread, created, exe, window_class,
                            bool(profile.close and self.can_close(hwnd, require_banner=bool(owned_by_class))),
                            self.window_title(hwnd), owned_by_class)

    def identity_state(self, candidate):
        hwnd = candidate.hwnd
        if not self.user.IsWindow(hwnd):
            return 'absent'
        pid, thread = self.owner_ids(hwnd)
        window_class = self.window_class(hwnd)
        if not pid or not thread or not window_class:
            return 'unknown'
        if (pid, thread, window_class) != (candidate.pid, candidate.thread, candidate.window_class):
            return 'changed'
        try:
            process = psutil.Process(pid)
            if process.create_time() == candidate.created and process.exe() == candidate.exe:
                return 'same'
            return 'changed'
        except (psutil.Error, OSError):
            return 'unknown'

    def recheck(self, candidate):
        return (candidate.close and self.identity_state(candidate) == 'same'
                and self.is_popup(candidate.hwnd)
                and self.matches_popup_owner(candidate.hwnd, candidate.pid, candidate.owned_by_class)
                and self.can_close(candidate.hwnd, require_banner=bool(candidate.owned_by_class)))

    def click_close(self, candidate):
        if not self.recheck(candidate):
            return False
        result = c.c_size_t()
        # Standard close messages go to the identified top-level window only,
        # never the process. SMTO_BLOCK | SMTO_ABORTIFHUNG.
        if Path(candidate.exe).name.casefold() == 'aypop.aye':
            sequence = ((0x0111, 1003), (0x0112, 0xF060), (0x0111, 2))
        else:
            sequence = ((0x0010, 0),)
        delivered = False
        for msg, wparam in sequence:
            if not self.recheck(candidate):
                break
            sent = bool(self.user.SendMessageTimeoutW(
                candidate.hwnd, msg, wparam, 0, 0x0003, 300, c.byref(result)))
            delivered = delivered or sent
            if self.identity_state(candidate) != 'same':
                break
        return delivered
