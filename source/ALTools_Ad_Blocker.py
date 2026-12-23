"""Entry point for the independent Windows management and tray application."""
import argparse
import ctypes
from ctypes import wintypes
import logging
from logging.handlers import RotatingFileHandler
import os
import sys

from app_info import APP_NAME
from blocker_history import log_path
from management_session import Instance, request_stop

LOGGER = logging.getLogger('ALTools_Ad_Blocker_New')


def configure_logging():
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=256 * 1024, backupCount=2,
                                  encoding='utf-8', delay=True)
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    LOGGER.addHandler(handler)
    LOGGER.setLevel(logging.INFO)
    return handler


def notify(message, quiet=False, error=False):
    if quiet:
        return
    if getattr(sys, 'frozen', False):
        user = ctypes.WinDLL('user32', use_last_error=True)
        user.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR,
                                     wintypes.LPCWSTR, wintypes.UINT]
        user.MessageBoxW.restype = ctypes.c_int
        user.MessageBoxW(None, message, APP_NAME, 0x10 if error else 0x40)
    else:
        print(message, file=sys.stderr if error else sys.stdout)



UPDATE_EXE = 'ALTools_Ad_Blocker.exe'
UPDATE_REPO = 'dlckdtnr1212-lang/ALTools-Ad-Blocker'
UPDATE_TIMEOUT = 15
MAX_UPDATE_BYTES = 128 * 1024 * 1024


def update_version(tag):
    import re
    if not isinstance(tag, str) or not re.fullmatch(r'v(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){3}', tag):
        raise ValueError('지원하지 않는 업데이트 버전입니다.')
    parts = tuple(map(int, tag[1:].split('.')))
    if max(parts) > 65535:
        raise ValueError('Windows 버전 범위를 벗어났습니다.')
    return parts


def update_response(url, *, asset=False):
    from urllib.parse import urlsplit
    from urllib.request import HTTPRedirectHandler, Request, build_opener

    def validate(address, redirect=False):
        parsed = urlsplit(address)
        host = parsed.hostname
        allowed = {'github.com'} if asset else {'api.github.com'}
        if asset and redirect:
            allowed |= {'release-assets.githubusercontent.com', 'objects.githubusercontent.com'}
        if (parsed.scheme != 'https' or host not in allowed or parsed.port not in (None, 443)
                or parsed.username is not None or parsed.password is not None
                or (host == 'github.com' and address != url)):
            raise ValueError('공식 GitHub 주소를 벗어났습니다.')

    class OfficialRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            validate(newurl, redirect=True)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    validate(url)
    return build_opener(OfficialRedirect()).open(
        Request(url, headers={'User-Agent': 'ALTools-Ad-Blocker', 'Accept': 'application/vnd.github+json'}),
        timeout=10)


def latest_update():
    import json
    import re
    from app_info import VERSION
    with update_response(f'https://api.github.com/repos/{UPDATE_REPO}/releases/latest') as response:
        data = response.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise ValueError('릴리스 응답이 너무 큽니다.')
    release = json.loads(data)
    if release.get('draft') is not False or release.get('prerelease') is not False:
        raise ValueError('정식 릴리스가 아닙니다.')
    tag = release['tag_name']
    if update_version(tag) <= update_version('v' + VERSION):
        return None
    name = f'ALTools_Ad_Blocker_{tag}.zip'
    url = f'https://github.com/{UPDATE_REPO}/releases/download/{tag}/{name}'
    assets = release['assets']
    matches = [asset for asset in assets if asset.get('name') == name]
    if len(matches) != 1 or matches[0].get('browser_download_url') != url:
        raise ValueError('공식 업데이트 ZIP을 확인할 수 없습니다.')
    asset = matches[0]
    size, digest = asset.get('size'), asset.get('digest')
    if type(size) is not int or not 0 < size <= MAX_UPDATE_BYTES:
        raise ValueError('업데이트 ZIP 크기가 허용 범위를 벗어났습니다.')
    if digest is None:
        checksum_names = {name + '.sha256', 'SHA256_CHECKSUMS.txt'}
        listed = [item for item in assets if item.get('name') in checksum_names]
        if len(listed) != 1:
            raise ValueError('공식 SHA-256 값을 확인할 수 없습니다.')
        checksum_url = f'https://github.com/{UPDATE_REPO}/releases/download/{tag}/{listed[0]["name"]}'
        if listed[0].get('browser_download_url') != checksum_url:
            raise ValueError('공식 체크섬 주소가 일치하지 않습니다.')
        with update_response(checksum_url, asset=True) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError('공식 체크섬 파일이 너무 큽니다.')
        lines = re.findall(r'^([0-9a-fA-F]{64})[ \t]+\*?' + re.escape(name) + r'\r?$',
                           raw.decode('utf-8', errors='strict'), re.MULTILINE)
        if len(lines) != 1:
            raise ValueError('ZIP에 대응하는 SHA-256 값이 하나여야 합니다.')
        digest = 'sha256:' + lines[0].lower()
    if not isinstance(digest, str) or not re.fullmatch(r'sha256:[0-9a-f]{64}', digest):
        raise ValueError('공식 SHA-256 값이 유효하지 않습니다.')
    return tag, url, size, digest[7:]


def update_root():
    from app_info import data_directory
    root = data_directory() / 'updates'
    if root.resolve() != root.absolute():
        raise OSError('업데이트 저장 경로에 링크를 사용할 수 없습니다.')
    return root


def product_version(executable):
    from win32api import GetFileVersionInfo, HIWORD, LOWORD
    fixed = GetFileVersionInfo(str(executable), '\\')
    translations = GetFileVersionInfo(str(executable), r'\VarFileInfo\Translation')
    if not any(
        GetFileVersionInfo(str(executable), fr'\StringFileInfo\{language:04x}{page:04x}\ProductName') == APP_NAME
        and GetFileVersionInfo(str(executable), fr'\StringFileInfo\{language:04x}{page:04x}\OriginalFilename') == UPDATE_EXE
        for language, page in translations
    ):
        raise ValueError('실행 파일의 제품 정보가 일치하지 않습니다.')
    ms, ls = fixed['FileVersionMS'], fixed['FileVersionLS']
    return HIWORD(ms), LOWORD(ms), HIWORD(ls), LOWORD(ls)


def unpack_update(archive, staging, tag, cancelled):
    import re
    import shutil
    import stat
    from pathlib import PurePosixPath
    from zipfile import ZipFile

    with ZipFile(archive) as packages:
        members = packages.infolist()
        seen = set()
        total = 0
        if not 1 <= len(members) <= 128:
            raise ValueError('ZIP 항목 수가 허용 범위를 벗어났습니다.')
        for member in members:
            name = member.orig_filename
            parts = PurePosixPath(name).parts
            allowed = (len(parts) == 1 and name in {
                UPDATE_EXE, 'README.md', 'USER_GUIDE_KO.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md',
            }) or (len(parts) == 2 and parts[0] == 'licenses'
                   and bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*\.(?:txt|rst)', parts[1]))
                   and not re.fullmatch(r'(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])', parts[1].split('.')[0]))
            total += member.file_size
            file_kind = stat.S_IFMT(member.external_attr >> 16)
            if (not allowed or name != '/'.join(parts) or name.casefold() in seen
                    or file_kind not in (0, stat.S_IFREG) or member.flag_bits & 1
                    or total > MAX_UPDATE_BYTES):
                raise ValueError('허용되지 않은 ZIP 구성입니다.')
            seen.add(name.casefold())
        if not {UPDATE_EXE.casefold(), 'license', 'third_party_notices.md'} <= seen:
            raise ValueError('실행 파일 또는 필수 고지 문서가 없습니다.')
        for member in members:
            if cancelled.is_set():
                raise InterruptedError('업데이트를 취소했습니다.')
            target = staging / member.filename
            target.parent.mkdir(exist_ok=True)
            with packages.open(member) as source, target.open('xb') as output:
                shutil.copyfileobj(source, output, length=256 * 1024)
    if product_version(staging / UPDATE_EXE) != update_version(tag):
        raise ValueError('ZIP과 실행 파일 버전이 일치하지 않습니다.')


def spawn_update(executable, *arguments):
    import subprocess
    return subprocess.Popen([str(executable), *map(str, arguments)], cwd=executable.parent,
                            env={**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'},
                            creationflags=subprocess.CREATE_NO_WINDOW)


def prepare_update(release, cancelled):
    import hashlib
    import json
    import shutil
    import tempfile
    import time
    from pathlib import Path
    from app_info import application_target
    from system_tray import monitor_details

    if not getattr(sys, 'frozen', False):
        raise OSError('설치는 Windows 배포 실행 파일에서만 지원합니다.')
    tag, url, expected_size, expected_hash = release
    root = update_root()
    root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='stage-', dir=root))
    handoff = False
    try:
        archive = work / 'download.zip'
        staged = work / 'package'
        staged.mkdir()
        digest = hashlib.sha256()
        count = 0
        deadline = time.monotonic() + 120
        with update_response(url, asset=True) as response, archive.open('xb') as output:
            while chunk := response.read(256 * 1024):
                if cancelled.is_set():
                    raise InterruptedError('업데이트를 취소했습니다.')
                count += len(chunk)
                if count > expected_size or time.monotonic() >= deadline:
                    raise ValueError('다운로드 한도를 초과했습니다.')
                digest.update(chunk)
                output.write(chunk)
        if count != expected_size or digest.hexdigest() != expected_hash:
            raise ValueError('다운로드 SHA-256 또는 크기가 일치하지 않습니다.')
        unpack_update(archive, staged, tag, cancelled)
        if cancelled.is_set():
            raise InterruptedError('업데이트를 취소했습니다.')
        version_root = root / tag
        version_root.mkdir(exist_ok=True)
        if version_root.resolve() != version_root:
            raise OSError('버전 폴더에 링크를 사용할 수 없습니다.')
        target = Path(tempfile.mkdtemp(prefix='install-', dir=version_root)) / 'package'
        staged.rename(target)
        monitor = monitor_details()
        if monitor.get('status') != 'AVAILABLE':
            raise OSError('현재 감시 실행본을 확인할 수 없습니다. 트레이에서 관리 화면을 열어 다시 시도하세요.')
        plan = json.dumps({'old': str(application_target()), 'parent': os.getpid(),
                           'monitor': monitor['pid'], 'started': monitor['create_time'], 'tag': tag},
                          ensure_ascii=False).encode('utf-8')
        plan_path = work / 'plan.json'
        plan_path.write_bytes(plan)
        if cancelled.is_set():
            raise InterruptedError('업데이트를 취소했습니다.')
        spawn_update(target / UPDATE_EXE, '--finish-update', plan_path, hashlib.sha256(plan).hexdigest())
        handoff = True
        return '검증 완료. 업데이트 전환을 시작합니다.'
    finally:
        if not handoff:
            shutil.rmtree(work)


def open_update_plan(path, digest):
    import hashlib
    import json
    from pathlib import Path
    from app_info import application_target, VERSION

    plan_path = Path(path)
    work = plan_path.parent
    root = update_root()
    if (plan_path.name != 'plan.json' or not work.name.startswith('stage-')
            or work.parent != root or plan_path.resolve() != plan_path):
        raise ValueError('잘못된 업데이트 작업 경로입니다.')
    with plan_path.open('rb') as stream:
        raw = stream.read(8193)
    if len(raw) > 8192 or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError('업데이트 전환 정보가 변경되었습니다.')
    plan = json.loads(raw)
    target = application_target()
    install = target.parent.parent
    if (plan['tag'] != 'v' + VERSION or target.name != UPDATE_EXE or target.parent.name != 'package'
            or not install.name.startswith('install-') or install.parent != root / plan['tag']):
        raise ValueError('전환 대상 실행 파일이 일치하지 않습니다.')
    old = Path(plan['old'])
    if (old.name.casefold() != UPDATE_EXE.casefold() or old.resolve() != old
            or product_version(old) >= update_version(plan['tag'])):
        raise ValueError('기존 실행 파일을 확인할 수 없습니다.')
    return work, old, plan


def switch_startup(backend, previous, wanted):
    import winreg
    from startup_manager import RUN_KEY, RUN_VALUE, RUN_VIEW
    if previous is None:
        if backend.current() is not None:
            raise OSError('자동시작 등록이 변경되었습니다.')
        return
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                        winreg.KEY_READ | winreg.KEY_SET_VALUE | RUN_VIEW) as key:
        if winreg.QueryValueEx(key, RUN_VALUE) != previous:
            raise OSError('자동시작 등록이 변경되었습니다.')
        try:
            winreg.SetValueEx(key, RUN_VALUE, 0, wanted[1], wanted[0])
            if winreg.QueryValueEx(key, RUN_VALUE) != wanted:
                raise OSError('자동시작 전환 확인에 실패했습니다.')
        except OSError:
            if winreg.QueryValueEx(key, RUN_VALUE) == wanted:
                winreg.SetValueEx(key, RUN_VALUE, 0, previous[1], previous[0])
                if winreg.QueryValueEx(key, RUN_VALUE) != previous:
                    raise OSError('자동시작 원복을 확인할 수 없습니다.')
            raise


def wait_for_update(path, child):
    import time
    deadline = time.monotonic() + UPDATE_TIMEOUT
    while time.monotonic() < deadline:
        if child.poll() is not None:
            break
        if path.is_file():
            return
        time.sleep(.05)
    raise OSError('새 버전 준비 시간 초과 또는 실행 실패')


def finish_update(path, digest):
    import subprocess
    import psutil
    import winreg
    from app_info import application_target
    from management_session import KERNEL, MUTEX_NAME, close_existing, monitor_running
    from startup_manager import WindowsStartup

    work, old, plan = open_update_plan(path, digest)
    current = application_target()
    owner = psutil.Process().username().casefold()
    previous_command = subprocess.list2cmdline([str(old), '--autostart']), winreg.REG_SZ
    wanted = subprocess.list2cmdline([str(current), '--autostart']), winreg.REG_SZ

    def same_install(process):
        try:
            return (os.path.normcase(process.exe()) == os.path.normcase(str(old))
                    and process.username().casefold() == owner)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return False

    def mutex_exists(name):
        handle = KERNEL.OpenMutexW(0x100000, False, name)
        if handle:
            KERNEL.CloseHandle(handle)
            return True
        if ctypes.get_last_error() != 2:
            raise ctypes.WinError(ctypes.get_last_error())
        return False

    KERNEL.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    KERNEL.OpenMutexW.restype = wintypes.HANDLE
    backend = WindowsStartup()
    child = None
    stop_requested = False
    committed = False
    previous = None
    switched = False
    with backend.lock():
        try:
            previous = backend.current()
            if previous not in (None, previous_command):
                raise OSError('다른 자동시작 경로를 보존합니다.')
            parent = psutil.Process(plan['parent'])
            monitor = psutil.Process(plan['monitor'])
            if (not same_install(parent) or '--manage' not in parent.cmdline() or not same_install(monitor)
                    or monitor.create_time() != plan['started'] or not monitor_running()):
                raise OSError('종료할 실행본의 신원이 일치하지 않습니다.')
            old_processes = [process for process in psutil.process_iter() if same_install(process)]
            if not close_existing():
                raise OSError('관리 화면 종료를 요청할 수 없습니다.')
            request_stop()
            stop_requested = True
            _, alive = psutil.wait_procs(old_processes, timeout=UPDATE_TIMEOUT)
            if (alive or any(same_install(process) for process in psutil.process_iter())
                    or mutex_exists(MUTEX_NAME) or mutex_exists(MUTEX_NAME.replace('.Mutex.', '.Management.'))):
                raise OSError('기존 감시·관리 화면 또는 onefile 프로세스가 종료되지 않았습니다.')
            child = spawn_update(current, '--after-update', path, digest)
            wait_for_update(work / 'ready', child)
            switch_startup(backend, previous, wanted)
            switched = previous is not None
            (work / 'commit').touch(exist_ok=False)
            committed = True
        except Exception:
            if switched and backend.current() == wanted:
                switch_startup(backend, wanted, previous)
            raise
        finally:
            if not committed:
                try:
                    if child is not None:
                        (work / 'abort').touch(exist_ok=True)
                        child.wait(timeout=UPDATE_TIMEOUT + 5)
                finally:
                    if stop_requested and not monitor_running():
                        spawn_update(old, '--autostart')



def main(argv=None):
    parser = argparse.ArgumentParser(description=APP_NAME)
    commands = parser.add_mutually_exclusive_group()
    commands.add_argument('--manage', action='store_true', help='관리 화면만 열기')
    commands.add_argument('--autostart', action='store_true', help='트레이로 시작')
    commands.add_argument('--stop', action='store_true', help='백그라운드 정상 종료 요청')
    commands.add_argument('--enable-startup', action='store_true', help='로그인 자동시작 등록')
    commands.add_argument('--disable-startup', action='store_true', help='로그인 자동시작 해제')
    commands.add_argument('--startup-status', action='store_true', help='로그인 자동시작 조회')
    commands.add_argument('--finish-update', nargs=2, help=argparse.SUPPRESS)
    commands.add_argument('--after-update', nargs=2, help=argparse.SUPPRESS)
    parser.add_argument('--no-auto-startup', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--quiet', action='store_true', help='명령 결과 표시 생략')
    args = parser.parse_args(argv)
    if os.name != 'nt':
        notify('Windows 전용 프로그램입니다.', args.quiet, error=True)
        return 1

    if args.finish_update:
        try:
            finish_update(*args.finish_update)
            return 0
        except Exception as exc:
            notify(f'업데이트 전환 실패: {exc}', args.quiet, error=True)
            return 1

    instance = Instance()
    handler = tray = None
    try:
        if args.manage:
            from blocker_management import open_management
            open_management()
            return 0
        if args.stop:
            notify(request_stop(), args.quiet)
            return 0
        if args.startup_status or args.enable_startup or args.disable_startup:
            from startup_manager import StartupManager, WindowsStartup
            startup = StartupManager(WindowsStartup())
            if args.startup_status:
                status = startup.status()
                message = '\n'.join([status['label'], *(e['target'] for e in status['entries'])])
            else:
                message = startup.apply(args.enable_startup)
            notify(message, args.quiet)
            return 0

        from system_tray import SystemTray, launch_management
        if not instance.acquire():
            if not (args.autostart or args.after_update):
                launch_management()
            return 0
        work = open_update_plan(*args.after_update)[0] if args.after_update else None
        if work is None:
            handler = configure_logging()
        from alyac_popup import PopupEngine, POPUP_PROFILES
        from blocker_state import StateStore
        engine = PopupEngine(StateStore().read, LOGGER)
        tray = SystemTray(request_stop, LOGGER.info)
        tray.start()
        if work is not None:
            import time
            if not tray.registered:
                raise OSError('새 버전 트레이 등록을 확인할 수 없습니다.')
            (work / 'ready').touch(exist_ok=False)
            deadline = time.monotonic() + UPDATE_TIMEOUT + 5
            while not (work / 'commit').is_file():
                if ((work / 'abort').is_file() or time.monotonic() >= deadline
                        or instance.stopped(50)):
                    return 1
            handler = configure_logging()
        LOGGER.info('백그라운드 시작: PID %s · 팝업 식별 프로필 %s개',
                    os.getpid(), len(POPUP_PROFILES))
        if not (args.autostart or args.after_update):
            tray.open_management()
        while not instance.stopped(250):
            engine.tick()
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        if handler is not None:
            LOGGER.exception('프로그램 오류')
        notify(f'오류: {exc}', args.quiet, error=True)
        return 1
    finally:
        try:
            if tray is not None:
                tray.close()
                LOGGER.info('백그라운드 종료: PID %s', os.getpid())
        finally:
            instance.close()
            if handler is not None:
                LOGGER.removeHandler(handler)
                handler.close()


if __name__ == '__main__':
    raise SystemExit(main())
