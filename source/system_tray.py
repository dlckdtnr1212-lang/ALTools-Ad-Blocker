"""Native Windows notification icon and management actions."""
import ctypes as c
from ctypes import wintypes as w
from collections import deque
import json
import mmap
import os
import struct
import time
from pathlib import Path
import subprocess
import sys
import threading

from app_info import application_command, application_target
from management_session import USER_TAG

ICON_PATH = Path(__file__).with_name('assets') / 'ALTools_Ad_Blocker_v2016.ico'
HIDDEN_NOTICE = 0x8002
TRAY_CLASS_PREFIX = f'ALToolsAdBlocker.New.Tray.{USER_TAG}.'



HISTORY_LIMIT = 128
HISTORY_SECONDS = 60
HISTORY_NAME = rf'Local\ALToolsAdBlocker.New.WindowHistory.v1.{USER_TAG}'
HISTORY_BYTES = 2 * 1024 * 1024
HISTORY_HEADER = struct.Struct('<II')


def recent_window_history():
    from management_session import KERNEL

    k = KERNEL
    k.OpenFileMappingW.argtypes = [w.DWORD, w.BOOL, w.LPCWSTR]
    k.OpenFileMappingW.restype = w.HANDLE
    k.MapViewOfFile.argtypes = [w.HANDLE, w.DWORD, w.DWORD, w.DWORD, c.c_size_t]
    k.MapViewOfFile.restype = c.c_void_p
    k.UnmapViewOfFile.argtypes, k.UnmapViewOfFile.restype = [c.c_void_p], w.BOOL
    handle = k.OpenFileMappingW(4, False, HISTORY_NAME)  # FILE_MAP_READ
    if not handle:
        return None
    try:
        view = k.MapViewOfFile(handle, 4, 0, 0, HISTORY_BYTES)
        if not view:
            return None
        try:
            header = c.string_at(view, HISTORY_HEADER.size)
            generation, size = HISTORY_HEADER.unpack(header)
            if generation % 2 or not 0 < size <= HISTORY_BYTES - HISTORY_HEADER.size:
                return None
            payload = c.string_at(view + HISTORY_HEADER.size, size)
            if c.string_at(view, HISTORY_HEADER.size) != header:
                return None
        finally:
            k.UnmapViewOfFile(view)
    finally:
        k.CloseHandle(handle)
    try:
        rows = json.loads(payload)
        now = time.monotonic()
        if not isinstance(rows, list) or len(rows) > HISTORY_LIMIT:
            return None
        return [row for row in rows if isinstance(row, list) and len(row) == 6
                and all(type(row[i]) is int and row[i] >= 0 for i in (0, 1))
                and (row[3] is None or type(row[3]) is int)
                and (row[2] is None or isinstance(row[2], str))
                and isinstance(row[4], str) and type(row[5]) in (int, float)
                and 0 <= now - row[5] < HISTORY_SECONDS]
    except (ValueError, RecursionError):
        return None


class WindowHistory:
    # Runs on the existing tray message loop, independently of popup closing.
    def __init__(self):
        from alyac_popup import Windows
        from management_session import KERNEL

        self.windows = Windows()
        self.user = self.windows.user
        KERNEL.GetTickCount.argtypes, KERNEL.GetTickCount.restype = [], w.DWORD
        self.get_tick = KERNEL.GetTickCount
        self.rows = deque(maxlen=HISTORY_LIMIT)
        self.visible = {}
        self.mapping = self.hook = None
        self.generation = self.size = 0
        self.dirty = True

    def start(self):
        callback = c.WINFUNCTYPE(None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD)
        self.callback = callback(self.observe)
        self.user.SetWinEventHook.argtypes = [w.DWORD, w.DWORD, w.HMODULE, callback,
                                               w.DWORD, w.DWORD, w.DWORD]
        self.user.SetWinEventHook.restype = w.HANDLE
        self.user.UnhookWinEvent.argtypes, self.user.UnhookWinEvent.restype = [w.HANDLE], w.BOOL
        self.mapping = mmap.mmap(-1, HISTORY_BYTES, tagname=HISTORY_NAME)
        # DESTROY, SHOW, HIDE only, out-of-context, excluding this process.
        self.hook = self.user.SetWinEventHook(0x8001, 0x8003, None, self.callback, 0, 0, 2)
        if not self.hook:
            raise OSError('창 표시 이벤트를 구독할 수 없습니다.')
        self.publish()

    def close(self):
        if self.hook:
            self.user.UnhookWinEvent(self.hook)
            self.hook = None
        if self.mapping is not None:
            self.rows.clear()
            self.visible.clear()
            self.dirty = True
            try:
                self.publish()
            finally:
                self.mapping.close()
                self.mapping = None

    def prune(self, now):
        while self.rows and now - self.rows[0][5] >= HISTORY_SECONDS:
            self.evict()

    def evict(self):
        row = self.rows.popleft()
        if self.visible.get(row[0]) is row:
            del self.visible[row[0]]
        self.dirty = True

    def observe(self, _hook, event, hwnd, obj, child, thread, event_tick):
        if not hwnd or obj != 0 or child != 0:
            return
        if event != 0x8002:
            self.visible.pop(hwnd, None)
            return
        delay = (self.get_tick() - event_tick) & 0xffffffff
        if delay > 250:
            return
        try:
            self.record(hwnd, thread, time.monotonic(), time.time() - delay / 1000)
        except (OSError, ValueError):
            return

    def record(self, hwnd, thread, now, event_wall_time):
        import psutil

        user = self.user
        if user.GetAncestor(hwnd, 2) != hwnd or not user.IsWindowVisible(hwnd):
            return
        pid, owner_thread = self.windows.owner_ids(hwnd)
        window_class = self.windows.window_class(hwnd)
        if not pid or not window_class or owner_thread != thread:
            return
        self.prune(now)
        previous = self.visible.get(hwnd)
        if previous and (previous[1], previous[4]) == (pid, window_class):
            return
        path = parent_pid = None
        try:
            process = psutil.Process(pid)
            if process.create_time() > event_wall_time + .016:
                return
            with process.oneshot():
                executable = process.exe()
                parent = process.ppid()
            if not process.is_running():
                return
            path = executable if os.path.isabs(executable) and len(executable) <= 2048 else None
            parent_pid = parent
        except psutil.AccessDenied:
            pass
        except psutil.NoSuchProcess:
            return
        if (not user.IsWindow(hwnd) or self.windows.owner_ids(hwnd) != (pid, thread)
                or self.windows.window_class(hwnd) != window_class):
            return
        if len(self.rows) >= HISTORY_LIMIT:
            self.evict()
        row = (hwnd, pid, path, parent_pid, window_class, now)
        self.rows.append(row)
        self.visible[hwnd] = row
        self.dirty = True

    def publish(self):
        self.prune(time.monotonic())
        if not self.dirty:
            return
        data = json.dumps(list(self.rows), ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        start = HISTORY_HEADER.size
        # Odd generation marks a payload in progress.
        self.mapping[:start] = HISTORY_HEADER.pack(self.generation | 1, 0)
        self.mapping[start:start + len(data)] = data
        if self.size > len(data):
            self.mapping[start + len(data):start + self.size] = bytes(self.size - len(data))
        self.size = len(data)
        self.generation = (self.generation + 2) & 0xffffffff
        self.mapping[:start] = HISTORY_HEADER.pack(self.generation, self.size)
        self.dirty = False


def management_command():
    return application_command('--manage')


def launch_management():
    from management_session import wake_existing
    if wake_existing():
        return None  # Wake the existing UI directly; do not spawn another EXE.
    environment = os.environ.copy()
    if getattr(sys, 'frozen', False):
        # The UI can outlive its launching duplicate/monitor. Onefile instances
        # must not share a temporary resource directory that either cleans up.
        environment['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    return subprocess.Popen(management_command(), creationflags=subprocess.CREATE_NO_WINDOW,
                            env=environment)


def tray_windows():
    """Identify only our own native tray hosts; hidden windows are included."""
    import psutil
    u = c.WinDLL('user32', use_last_error=True)
    visit_type = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    u.EnumWindows.argtypes=[visit_type,w.LPARAM];u.EnumWindows.restype=w.BOOL
    u.GetClassNameW.argtypes=[w.HWND,w.LPWSTR,c.c_int]
    u.GetWindowThreadProcessId.argtypes=[w.HWND,c.POINTER(w.DWORD)]
    rows=[]
    @visit_type
    def visit(hwnd, unused):
        name=c.create_unicode_buffer(256);u.GetClassNameW(hwnd,name,len(name))
        pid=w.DWORD();u.GetWindowThreadProcessId(hwnd,c.byref(pid))
        if name.value != TRAY_CLASS_PREFIX + str(pid.value):return True
        try:
            p=psutil.Process(pid.value);stamp=p.create_time();exe=p.exe()
            if p.username().casefold()!=psutil.Process().username().casefold():return True
            if Path(exe).name.casefold()=='altools_ad_blocker.exe':path=exe
            else:
                argv=p.cmdline()
                scripts=[arg for arg in argv[1:] if Path(arg).name.casefold()=='altools_ad_blocker.py']
                if len(scripts)!=1:return True
                path=scripts[0]
            if os.path.normcase(os.path.abspath(path)) != os.path.normcase(str(application_target())):
                return True
            again=w.DWORD();u.GetWindowThreadProcessId(hwnd,c.byref(again))
            if again.value==pid.value and p.create_time()==stamp:
                rows.append(dict(hwnd=int(hwnd),pid=p.pid,create_time=stamp,path=path))
        except (psutil.Error,OSError,ValueError):pass
        return True
    if not u.EnumWindows(visit,0):raise c.WinError(c.get_last_error())
    return rows


def monitor_details():
    rows=tray_windows()
    return dict(status='AVAILABLE', **rows[0]) if len(rows)==1 else dict(status='UNAVAILABLE')


def notify_hidden():
    rows=tray_windows()
    if len(rows)!=1:return False
    u=c.WinDLL('user32',use_last_error=True)
    u.PostMessageW.argtypes=[w.HWND,w.UINT,w.WPARAM,w.LPARAM];u.PostMessageW.restype=w.BOOL
    return bool(u.PostMessageW(rows[0]['hwnd'],HIDDEN_NOTICE,0,0))


class SystemTray:
    def __init__(self, request_stop, log, blocking=None):
        self.request_stop, self.log = request_stop, log
        self.ready = threading.Event()
        self.thread = None
        self.hwnd = None
        self.error = None
        self.registered = False
        self.hidden_notice_shown = False
        from blocker_state import Client
        self.blocking = blocking or Client()

    def start(self):
        self.thread = threading.Thread(target=self._run, name='ALToolsTray', daemon=True)
        self.thread.start()
        if not self.ready.wait(5):
            raise RuntimeError('system_tray_start_timeout')
        if self.error:
            raise RuntimeError('system_tray_start_failed') from self.error

    def open_management(self):
        launch_management()

    def menu_action(self, choice):
        if choice == 1:
            self.open_management()
        elif choice == 2 and self.u.MessageBoxW(self.hwnd,
                'ALTools Ad Blocker의 백그라운드 프로그램과 트레이 아이콘을 종료할까요?\n자동시작 설정은 유지됩니다.',
                '프로그램 종료 확인', 0x24) == 6:
            # Existing normal stop event; never terminate a process.
            self.request_stop()
            from management_session import close_existing
            close_existing()
        elif choice == 3:
            from blocker_state import describe
            value=self.blocking.set_enabled(not self.blocking.snapshot()['desired'])
            self.log(describe(value))

    def blocking_menu_label(self):
        value=self.blocking.snapshot()
        return '광고 차단 해제' if value['desired'] else '광고 차단 활성화'

    def _run(self):
        try:
            self._native_loop()
        except Exception as exc:
            self.error = exc
            self.log('시스템 트레이 오류: ' + str(exc))
        finally:
            self.ready.set()

    def _native_loop(self):
        u = self.u = c.WinDLL('user32', use_last_error=True)
        k = c.WinDLL('kernel32', use_last_error=True)
        s = c.WinDLL('shell32', use_last_error=True)
        proc = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
        class WC(c.Structure):
            _fields_ = [('style', w.UINT), ('proc', proc), ('cls_extra', c.c_int),
                ('wnd_extra', c.c_int), ('instance', w.HINSTANCE), ('icon', w.HICON),
                ('cursor', w.HANDLE), ('background', w.HBRUSH),
                ('menu', w.LPCWSTR), ('name', w.LPCWSTR)]
        class NID(c.Structure):
            _fields_ = [('size', w.DWORD), ('hwnd', w.HWND), ('id', w.UINT),
                ('flags', w.UINT), ('message', w.UINT), ('icon', w.HICON),
                ('tip', w.WCHAR * 128), ('state', w.DWORD), ('state_mask', w.DWORD),
                ('info', w.WCHAR * 256), ('version', w.UINT), ('title', w.WCHAR * 64),
                ('info_flags', w.DWORD), ('guid', c.c_byte * 16), ('balloon', w.HICON)]
        bindings = [
            (k, 'GetModuleHandleW', [w.LPCWSTR], w.HMODULE),
            (u, 'RegisterClassW', [c.POINTER(WC)], w.ATOM),
            (u, 'UnregisterClassW', [w.LPCWSTR, w.HINSTANCE], w.BOOL),
            (u, 'CreateWindowExW', [w.DWORD,w.LPCWSTR,w.LPCWSTR,w.DWORD,c.c_int,c.c_int,c.c_int,c.c_int,w.HWND,w.HMENU,w.HINSTANCE,w.LPVOID], w.HWND),
            (u, 'DefWindowProcW', [w.HWND,w.UINT,w.WPARAM,w.LPARAM], c.c_ssize_t),
            (u, 'DestroyWindow', [w.HWND], w.BOOL),
            (u, 'PostMessageW', [w.HWND,w.UINT,w.WPARAM,w.LPARAM], w.BOOL),
            (u, 'PostQuitMessage', [c.c_int], None),
            (u, 'GetMessageW', [c.POINTER(w.MSG),w.HWND,w.UINT,w.UINT], c.c_int),
            (u, 'TranslateMessage', [c.POINTER(w.MSG)], w.BOOL),
            (u, 'DispatchMessageW', [c.POINTER(w.MSG)], c.c_ssize_t),
            (u, 'LoadIconW', [w.HINSTANCE,w.LPCWSTR], w.HICON),
            (u, 'LoadImageW', [w.HINSTANCE,w.LPCWSTR,w.UINT,c.c_int,c.c_int,w.UINT], w.HANDLE),
            (u, 'DestroyIcon', [w.HICON], w.BOOL),
            (u, 'GetSystemMetrics', [c.c_int], c.c_int),
            (u, 'RegisterWindowMessageW', [w.LPCWSTR], w.UINT),
            (u, 'CreatePopupMenu', [], w.HMENU),
            (u, 'AppendMenuW', [w.HMENU,w.UINT,c.c_size_t,w.LPCWSTR], w.BOOL),
            (u, 'TrackPopupMenu', [w.HMENU,w.UINT,c.c_int,c.c_int,c.c_int,w.HWND,w.LPCVOID], w.UINT),
            (u, 'DestroyMenu', [w.HMENU], w.BOOL),
            (u, 'GetCursorPos', [c.POINTER(w.POINT)], w.BOOL),
            (u, 'SetForegroundWindow', [w.HWND], w.BOOL),
            (u, 'MessageBoxW', [w.HWND,w.LPCWSTR,w.LPCWSTR,w.UINT], c.c_int),
            (u, 'SetTimer', [w.HWND,c.c_size_t,w.UINT,w.LPVOID], c.c_size_t),
            (u, 'KillTimer', [w.HWND,c.c_size_t], w.BOOL),
            (s, 'Shell_NotifyIconW', [w.DWORD,c.POINTER(NID)], w.BOOL)]
        for dll, name, args, result in bindings:
            fn=getattr(dll,name);fn.argtypes=args;fn.restype=result
        instance=k.GetModuleHandleW(None)
        name=TRAY_CLASS_PREFIX + str(os.getpid())
        recreated=u.RegisterWindowMessageW('TaskbarCreated')
        if not recreated: raise c.WinError(c.get_last_error())
        nid=NID();nid.size=c.sizeof(NID);nid.id=1;nid.flags=7;nid.message=0x8001
        nid.icon=u.LoadImageW(None,str(ICON_PATH),1,u.GetSystemMetrics(49),u.GetSystemMetrics(50),0x10)
        if not nid.icon: raise c.WinError(c.get_last_error())
        def update_tip():
            from blocker_state import describe
            try:text=describe(self.blocking.snapshot())
            except Exception:text='차단 상태 확인 실패'
            nid.tip=('ALTools Ad Blocker — '+text)[:127]
        update_tip()
        retries=0
        history = None
        def add():
            self.registered=bool(s.Shell_NotifyIconW(0,c.byref(nid))
                                 or s.Shell_NotifyIconW(1,c.byref(nid)))
            if self.registered:
                u.KillTimer(nid.hwnd,1)
                self.log('시스템 트레이 아이콘 등록 완료')
            return self.registered
        def restore():
            nonlocal retries
            retries=0
            if not add():
                # Run entries can precede Explorer. Do not stop monitoring.
                self.log('시스템 트레이: Explorer 준비 대기 (최대 30초 후 TaskbarCreated 대기)')
                if not u.SetTimer(nid.hwnd,1,2000,None):
                    self.log('시스템 트레이 재등록 타이머 실패; TaskbarCreated 대기')
        @proc
        def callback(hwnd,msg,wp,lp):
            nonlocal retries
            try:
                if msg==recreated:
                    restore();return 0
                if msg==0x113 and wp==1:
                    retries+=1
                    if not add() and retries>=15:
                        u.KillTimer(hwnd,1)
                    return 0
                if msg==0x113 and wp==2:
                    if history is not None:
                        try:
                            history.publish()
                        except (OSError, ValueError):
                            self.log('창 타임머신 스냅샷 갱신 실패')
                    update_tip()
                    if self.registered:s.Shell_NotifyIconW(1,c.byref(nid))
                    return 0
                if msg==0x8001:
                    if lp==0x203: self.open_management()
                    elif lp==0x205:
                        menu=u.CreatePopupMenu()
                        if not menu: raise c.WinError(c.get_last_error())
                        try:
                            for label,number in [('관리 화면 열기',1),(self.blocking_menu_label(),3),('프로그램 종료',2)]:
                                if not u.AppendMenuW(menu,0,number,label): raise c.WinError(c.get_last_error())
                            pt=w.POINT()
                            if not u.GetCursorPos(c.byref(pt)): raise c.WinError(c.get_last_error())
                            u.SetForegroundWindow(hwnd)
                            choice=u.TrackPopupMenu(menu,0x100|0x2,pt.x,pt.y,0,hwnd,None)
                            u.PostMessageW(hwnd,0,0,0)
                            self.menu_action(choice)
                        finally: u.DestroyMenu(menu)
                    return 0
                if msg==HIDDEN_NOTICE:
                    if self.registered and not self.hidden_notice_shown:
                        alert=NID.from_buffer_copy(nid)
                        alert.flags=0x10;alert.info_flags=1;alert.title='ALTools Ad Blocker'
                        alert.info='프로그램은 시스템 트레이에서 계속 실행됩니다. 광고 차단 상태는 관리 화면에서 확인하세요.'
                        if s.Shell_NotifyIconW(1,c.byref(alert)):
                            self.hidden_notice_shown=True
                            self.log('트레이 숨김 안내 알림 1회 요청')
                    return 0
                if msg==0x10:
                    u.DestroyWindow(hwnd);return 0
                if msg==2:
                    u.KillTimer(hwnd,1)
                    u.KillTimer(hwnd,2)
                    self.hwnd=None
                    u.PostQuitMessage(0);return 0
            except Exception as exc:
                self.log('트레이 메뉴 처리 오류: '+str(exc))
            return u.DefWindowProcW(hwnd,msg,wp,lp)
        wc=WC();wc.proc=callback;wc.instance=instance;wc.name=name
        if not u.RegisterClassW(c.byref(wc)): raise c.WinError(c.get_last_error())
        try:
            self.hwnd=u.CreateWindowExW(0,name,'ALTools Ad Blocker Tray',0,0,0,0,0,None,None,instance,None)
            if not self.hwnd: raise c.WinError(c.get_last_error())
            nid.hwnd=self.hwnd
            try:
                restore()
                if not u.SetTimer(self.hwnd,2,1000,None):raise c.WinError(c.get_last_error())
                try:
                    history = WindowHistory()
                    history.start()
                except (OSError, ValueError):
                    if history is not None:
                        history.close()
                    history = None
                    self.log('창 타임머신 관측 시작 실패')
                self.ready.set()
                msg=w.MSG()
                while True:
                    result=u.GetMessageW(c.byref(msg),None,0,0)
                    if result==0: break
                    if result==-1: raise c.WinError(c.get_last_error())
                    u.TranslateMessage(c.byref(msg));u.DispatchMessageW(c.byref(msg))
            finally:
                if history is not None:
                    try:
                        history.close()
                    except (OSError, ValueError):
                        self.log('창 타임머신 메모리 정리 실패')
                if self.registered:
                    if s.Shell_NotifyIconW(2,c.byref(nid)):
                        self.registered=False
                        self.log('시스템 트레이 아이콘 해제 완료')
                    else: self.log('시스템 트레이 아이콘 해제 실패')
        finally:
            if self.hwnd: u.DestroyWindow(self.hwnd)
            self.hwnd=None
            u.UnregisterClassW(name,instance)
            u.DestroyIcon(nid.icon)

    def close(self):
        if self.hwnd:
            if not self.u.PostMessageW(self.hwnd,0x10,0,0):
                self.log('시스템 트레이 종료 메시지 실패')
        if self.thread:
            self.thread.join(timeout=5)
            if self.thread.is_alive(): self.log('시스템 트레이 종료 대기 시간 초과')
