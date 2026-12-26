"""Management-only UI. Opening it never starts monitoring or registers startup."""
import queue
import re
import threading
import time

from blocker_history import history_product, read_history, summarize
import ntpath


def program_name(path):
    if not path or path == '로그에 경로 없음':
        return '프로그램 정보 없음'
    from blocker_state import PRODUCTS
    label = PRODUCTS.get(history_product(path))
    executable = ntpath.basename(path) or '프로그램 정보 없음'
    return f'{label} · {executable}' if label else executable


def startup_path_notice(entries, current):
    norm=lambda path:ntpath.normcase(ntpath.normpath(path))
    if any(row.get('target') and norm(row['target']) != norm(current) for row in entries):
        return '자동시작 등록 경로가 현재 관리 프로그램과 다릅니다. 재로그인 시 등록된 경로의 이전 버전이 실행될 수 있습니다. 등록 정보는 변경하지 않았습니다.'
    return ''


class ManagementServices:
    def __init__(self, backend=None, stop=None, running=None, history=None, monitor_info=None, blocking=None):
        from management_session import request_stop, monitor_running
        from startup_manager import StartupManager, WindowsStartup
        self.startup = StartupManager(backend if backend is not None else WindowsStartup())
        self._stop = stop or request_stop
        self._running = running or monitor_running
        self._history = history or read_history
        from system_tray import monitor_details
        self._monitor_info = monitor_info or (monitor_details if running is None else lambda: {})
        from blocker_state import Client
        self.blocking = blocking or Client(running=self._running)

    def snapshot(self):
        result = {'history': self._history()}
        for name, fn in (('startup', self.startup.status), ('running', self._running),
                         ('monitor_info', self._monitor_info), ('blocking', self.blocking.snapshot)):
            try:
                result[name] = fn()
            except Exception as exc:
                result[name + '_error'] = str(exc)
        return result

    def stop(self):
        return self._stop()

    def disable(self):
        return self.startup.apply(False)

    def set_blocking(self, enabled):
        from blocker_state import describe
        return describe(self.blocking.set_enabled(enabled))

    def set_product(self, product, enabled):
        from blocker_state import PRODUCTS
        self.blocking.set_product(product, enabled)
        state = 'ON' if enabled else 'OFF'
        return f'{PRODUCTS[product]} 차단 설정 {state} 저장'


# Exact protocol names retain their original form. Other names are split into
# components; only generic words are shared, with ambiguous fragments masked.
REPORT_EXECUTABLES = {'aypop.aye': 'AYPop.aye', 'popats.exe': 'popats.exe'}
REPORT_CLASSES = {'#32770': '#32770', 'afxframeorview140su': 'AfxFrameOrView140su',
                  'chrome_widgetwin_1': 'Chrome_WidgetWin_1', 'tktoplevel': 'TkTopLevel'}
REPORT_SOURCES = {'finder': '범인 찾기', 'history': '60초 타임머신'}
REPORT_WORDS = frozenset((
    'ad ads alert app application assistant audio banner browser capture center chat class client cloud console '
    'control custom dashboard demo desktop dialog display document download editor example feed file generic '
    'frame gallery game graphics helper host image launcher main manager media menu messenger mini '
    'monitor music new notice notification office panel pdf photo player popup preview reader '
    'sample screen search service settings shell some sound studio sync test text third party tool tools tray '
    'unknown unlisted unsupported update utility video viewer web widget win window workspace'
).split())
REPORT_TOKENS = re.compile(r'[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|[A-Z]+|\d+')


def report_identifier(value, standard, private_tokens):
    if not isinstance(value, str) or not value.isascii() or len(value) > 128:
        return '제외됨'
    canonical = standard.get(value.lower())
    if canonical:
        return canonical
    if not re.fullmatch(r'[A-Za-z0-9_. -]+', value):
        return '제외됨'
    safe = False

    shareable_words = REPORT_WORDS - private_tokens

    def consists_of_generic_words(token):
        # Recognize lowercase/uppercase compounds without keeping unknown parts.
        if token in private_tokens:
            return False
        reachable = {0}
        for end in range(1, len(token) + 1):
            if any(token[begin:end] in shareable_words for begin in reachable):
                reachable.add(end)
        return len(token) in reachable

    def replace_token(match):
        nonlocal safe
        token = match.group()
        if consists_of_generic_words(token.lower()):
            safe = True
            return token
        return '[가림]'

    result = REPORT_TOKENS.sub(replace_token, value)
    result = re.sub(r'\[가림\](?:[_. -]*\[가림\])+', '[가림]', result)
    return result if safe else '제외됨'


def report_preview(source, path, window_class):
    filename = ntpath.basename(path) if isinstance(path, str) else ''
    stem, extension = ntpath.splitext(filename)
    # Reuse only the selected path. Do not query accounts, the environment,
    # the registry or the file system to expand an identifier.
    private_tokens = set()
    if isinstance(path, str):
        parts = re.split(r'[\\/]+', ntpath.dirname(path))
        for folder, component in zip(parts, parts[1:]):
            if folder.casefold() in ('users', 'documents and settings'):
                private_tokens.update(t.lower() for t in REPORT_TOKENS.findall(component))
    if filename.lower() in REPORT_EXECUTABLES:
        executable = REPORT_EXECUTABLES[filename.lower()]
    elif extension.lower() in ('.exe', '.aye') and stem:
        executable = report_identifier(stem, {}, private_tokens)
        if executable != '제외됨':
            executable += extension.lower()
    else:
        executable = '제외됨'
    safe_class = report_identifier(window_class, REPORT_CLASSES, private_tokens)
    return ('미지원 광고 신고 참고 정보\n'
            f'선택 출처: {REPORT_SOURCES[source]}\n'
            f'실행파일명: {executable}\n'
            f'창 클래스: {safe_class}')


def window_identity_at_pointer(*, include_report=False):
    import ctypes as c
    from ctypes import wintypes as w
    import os

    import psutil
    from alyac_popup import Windows

    windows = Windows()
    user = windows.user
    user.GetCursorPos.argtypes, user.GetCursorPos.restype = [c.POINTER(w.POINT)], w.BOOL
    user.WindowFromPoint.argtypes, user.WindowFromPoint.restype = [w.POINT], w.HWND
    point = w.POINT()
    if not user.GetCursorPos(c.byref(point)):
        raise OSError('포인터 위치를 확인할 수 없습니다.')
    child = user.WindowFromPoint(point)
    hwnd = user.GetAncestor(child, 2) if child else None  # GA_ROOT, without following owners.
    if not hwnd:
        raise OSError('선택한 위치에서 창을 확인할 수 없습니다.')

    def signature(target):
        if not user.IsWindow(target):
            raise OSError('선택한 창이 사라졌습니다.')
        pid, thread = windows.owner_ids(target)
        window_class = windows.window_class(target)
        if not (pid and thread and window_class):
            raise OSError('창의 신원을 확인할 수 없습니다.')
        return pid, thread, window_class

    identity = signature(hwnd)
    pid, _, window_class = identity
    if pid == os.getpid():
        raise OSError('관리 화면 밖의 대상 창을 가리킨 뒤 다시 선택하세요.')

    owner = user.GetWindow(hwnd, 4)  # GW_OWNER, distinct from the selected window's process.
    owner_identity = None
    if owner:
        try:
            owner_identity = signature(owner)
        except OSError:
            pass
    try:
        process = psutil.Process(pid)
        path = process.exe()
        if not path or not ntpath.isabs(path):
            raise OSError('실행파일 경로를 확인할 수 없습니다.')
        if not process.is_running() or signature(hwnd) != identity:
            raise OSError('선택한 창 또는 프로세스가 변경되었습니다.')
    except psutil.AccessDenied:
        raise OSError('실행파일 정보를 읽을 권한이 없습니다.') from None
    except psutil.NoSuchProcess:
        raise OSError('선택한 창의 프로그램이 종료되었습니다.') from None

    relationship = '소유 창 없음'
    if owner or user.GetWindow(hwnd, 4):
        relationship = '소유 관계 미확인'
        if owner_identity and user.GetWindow(hwnd, 4) == owner:
            try:
                if signature(owner) == owner_identity:
                    owner_pid, _, owner_class = owner_identity
                    relationship = f'소유 창 PID {owner_pid} · 클래스 {owner_class}'
            except OSError:
                pass
    if not process.is_running() or signature(hwnd) != identity:
        raise OSError('선택한 창 또는 프로세스가 변경되었습니다.')
    identity_text = (f'프로그램명: {ntpath.basename(path)}\n실행파일: {path}\nPID: {pid}\n'
                     f'창 클래스: {window_class}\n소유 관계: {relationship}')
    if include_report:
        return identity_text, report_preview('finder', path, window_class)
    return identity_text


FINDER_EMPTY = '아직 선택한 창이 없습니다. 확인하려면 선택 시작을 누르세요.'


class ManagementWindow:
    def __init__(self, root, services=None, session=None):
        import tkinter as tk
        from tkinter import ttk, messagebox
        from app_info import APP_NAME, VERSION, FILE_VERSION, BUILD_STATUS, AUTHOR, BLOG_NAME, SAFETY_NOTICE, APP_DESCRIPTION
        self.root, self.services, self.dialog = root, services or ManagementServices(), messagebox
        self.session = session
        self.next_live_check = 0
        self.messages, self.busy, self.records = queue.Queue(), False, {}
        self.scale = max(1.0, float(root.tk.call('tk', 'scaling')) / (96 / 72))
        px = lambda value: round(value * self.scale)
        self.root.title('ALTools 광고 차단기 — 관리 및 차단 기록')
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        self.root.geometry(f'{min(px(1180), screen_w-56)}x{min(px(790), screen_h-100)}+20+20')
        self.root.minsize(min(px(660), screen_w-56), min(px(660), screen_h-100))
        background = '#EDF1FC'
        glass = '#FAFBFF'
        self.root.configure(background=background)
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.root.bind('<Unmap>', self.minimized, add='+')
        from system_tray import ICON_PATH
        self.root.iconbitmap(default=str(ICON_PATH))
        self.root.iconbitmap(str(ICON_PATH))  # Apply to this existing window too.
        style = ttk.Style(root)
        # clam is bundled with Tk and supports consistent colors on Windows.
        style.theme_use('clam')
        style.configure('UI.TFrame', background=background)
        style.configure('Card.TFrame', background=glass)
        style.configure('Card.TCheckbutton', background=glass, foreground='#14213E',
                        font=('Malgun Gothic', 9))
        style.configure('Safety.TFrame', background='#fff2f3')
        style.configure('Safety.TLabel', background='#fff2f3', foreground='#b00020',
                        font=('Malgun Gothic', 9, 'bold'))
        style.configure('UI.TLabel', background=background, foreground='#14213E', font=('Malgun Gothic', 10))
        style.configure('Muted.TLabel', background=background, foreground='#425274', font=('Malgun Gothic', 9))
        for name, color in (('Running','#08634F'),('Stopped','#344869'),('Unknown','#734616')):
            style.configure(name+'.TLabel',background=glass,foreground=color,font=('Malgun Gothic',10))
        style.configure('CardTitle.TLabel', background=glass, foreground='#344869', font=('Malgun Gothic', 9))
        style.configure('CardValue.TLabel', background=glass, foreground='#14213E', font=('Malgun Gothic', 17, 'bold'))
        style.configure('UI.Treeview', font=('Malgun Gothic', 9), rowheight=px(25), background=glass,
                        fieldbackground=glass, foreground='#14213E', borderwidth=0)
        style.configure('UI.Treeview.Heading', font=('Malgun Gothic', 9, 'bold'), padding=(px(5), px(5)),
                        background='#DCE5FA', foreground='#14213E', relief='flat')
        style.map('UI.Treeview', background=[('selected', '#DAD2FA')], foreground=[('selected', '#26136A')])
        style.configure('Pages.TNotebook', background=background, borderwidth=0)
        style.layout('Pages.TNotebook.Tab', [])

        for name, bg, fg, edge, hover in (
            ('UI', '#EAE6FC', '#352271', '#A99ACE', '#DCD3F7'),
            ('Link', '#EAE6FC', '#352271', '#A99ACE', '#DCD3F7'),
            ('Update', '#5542BC', '#FFFFFF', '#432D9D', '#4733AB'),
            ('Nav', '#F5F1FF', '#30225C', '#B8ABD8', '#E6DCFA'),
            ('NavSelected', '#4938B0', '#FFFFFF', '#392789', '#3E2E99'),
            ('Blog', '#D2F1E3', '#075337', '#69A68B', '#B8E8D2'),
            ('GitHub', '#DCEBFF', '#113F80', '#799AD2', '#C9DFFE'),
            ('Exit', '#FBE3EB', '#751D44', '#CA96AA', '#F5CEDD'),
            ('Period', '#F4F0FF', '#352271', '#A99ACE', '#E0D6FA'),
        ):
            suffix = 'TRadiobutton' if name == 'Period' else 'TButton'
            role = f'{name}.{suffix}'
            style.configure(role, background=bg, foreground=fg, bordercolor=edge, lightcolor=edge,
                            darkcolor=edge, borderwidth=1, relief='raised', focusthickness=1,
                            focuscolor=edge, anchor='w' if name.startswith('Nav') else 'center',
                            font=('Malgun Gothic', 9, 'bold'), padding=(px(8), px(4)))
            selected = [('selected', '#5542BC')] if name == 'Period' else []
            style.map(role,
                      background=[('disabled', '#E4E6ED'), *selected, ('pressed', hover), ('active', hover)],
                      foreground=[('disabled', '#565E70')] + ([('selected', '#FFFFFF')] if selected else []),
                      bordercolor=[('disabled', '#BFC4D0')])
        style.layout('Period.TRadiobutton', style.layout('TButton'))
        style.configure('Card.TCheckbutton', background='#EAE6FC', foreground='#352271',
                        padding=(px(4), px(3)))
        style.map('Card.TCheckbutton', background=[('disabled', '#E4E6ED'), ('active', '#DCD3F7')],
                  foreground=[('disabled', '#565E70')])

        shell = ttk.Frame(root, padding=px(8), style='UI.TFrame')
        shell.pack(fill='both', expand=True)
        style.configure('Sidebar.TFrame', background='#DAE3F6')
        style.configure('SidebarMuted.TLabel', background='#DAE3F6', foreground='#344869',
                        font=('Malgun Gothic', 9))
        sidebar = ttk.Frame(shell, padding=px(6), style='Sidebar.TFrame')
        sidebar.pack(side='left', fill='y', padx=(0, px(8)))
        sidebar_footer = ttk.Frame(sidebar, style='Sidebar.TFrame')
        sidebar_footer.pack(side='bottom', fill='x')
        self.blog_icon = self.draw_nav_icon(tk, px, 'external', '#095B48')
        self.button(sidebar_footer, text='  제작자 블로그', image=self.blog_icon, compound='left',
                   command=self.open_blog, style='Blog.TButton').pack(fill='x', pady=(px(7), px(3)))
        ttk.Label(sidebar_footer, text=f'Developed by {AUTHOR}', style='SidebarMuted.TLabel').pack(anchor='center')
        panel = ttk.Frame(shell, style='UI.TFrame')
        panel.pack(side='left', fill='both', expand=True)
        style.configure('Aurora.TFrame', background='#B5E1F8')
        style.configure('AuroraMuted.TLabel', background='#B5E1F8', foreground='#344869',
                        font=('Malgun Gothic', 9))
        heading = ttk.Frame(panel, style='Aurora.TFrame')
        heading.pack(fill='x', pady=(0, px(5)))
        self.draw_shield(heading, px)
        title = ttk.Frame(heading, style='Aurora.TFrame')
        title.pack(side='left', padx=px(8), fill='x', expand=True)
        self.page_heading = tk.StringVar(value='통합 대시보드')
        self.page_description = tk.StringVar()
        ttk.Label(title, text=f'{APP_NAME}  ·  v{VERSION}', style='AuroraMuted.TLabel').pack(anchor='w')
        ttk.Label(title, textvariable=self.page_heading, background='#B5E1F8', foreground='#14213E',
                  font=('Malgun Gothic', 16, 'bold'), width=1).pack(fill='x')
        subtitle = ttk.Label(title, textvariable=self.page_description, style='AuroraMuted.TLabel',
                             width=1, justify='left')
        subtitle.pack(fill='x')
        subtitle.bind('<Configure>', self.wrap_to_width)
        self.top_status = tk.StringVar(value='전체 차단 설정 미확인 · 백그라운드 미확인')
        self.blocking_setting_known = False
        self.monitor_live = None
        ttk.Label(title, textvariable=self.top_status, style='AuroraMuted.TLabel').pack(anchor='w')
        self.switch_images = {on: self.switch_image(tk, px, on) for on in (False, True)}

        warning = ttk.Frame(panel, padding=(px(10), px(6)), style='Safety.TFrame')
        warning.pack(fill='x', pady=(0, px(8)))
        self.safety_label = ttk.Label(warning, text=SAFETY_NOTICE, style='Safety.TLabel',
                                      wraplength=px(900), justify='left')
        self.safety_label.pack(fill='x')
        self.safety_label.bind('<Configure>', lambda e: e.widget.configure(wraplength=max(1, e.width - 4)))

        self.notebook = ttk.Notebook(panel, style='Pages.TNotebook')
        self.dashboard = ttk.Frame(self.notebook, padding=px(5), style='UI.TFrame')
        dashboard_body = self.scroll_page(self.dashboard)
        controls = ttk.Frame(dashboard_body, padding=(px(9), px(5)), style='Card.TFrame')
        self.dashboard_controls = controls
        controls.pack(fill='x', pady=(0, px(5)))
        controls.columnconfigure(0, weight=1)
        self.live_status = tk.StringVar(value='백그라운드 상태 확인 중…')
        self.blocking_status = tk.StringVar(value='광고 차단 상태 확인 중…')
        self.blocking_button = self.button(controls, text='광고 차단 상태 확인 중',
                                          command=self.toggle_blocking, style='Update.TButton')
        self.blocking_button.configure(compound='right')
        self.blocking_button.grid(row=0, column=1, sticky='e')
        ttk.Label(controls, text='제품별 차단 설정', style='CardValue.TLabel').grid(row=0, column=0, sticky='w')
        self.blocking_desired = None
        ttk.Label(controls, text='* 실물 미검증 제품 · 전체 OFF에서도 개별 설정 유지',
                  style='CardTitle.TLabel').grid(row=2, column=0, columnspan=2, sticky='w')

        from blocker_state import PRODUCTS
        from blocker_history import PRODUCT_UNIDENTIFIED
        product_row = ttk.Frame(controls, style='Card.TFrame')
        product_row.grid(row=3, column=0, columnspan=2, sticky='ew', pady=(px(2), px(5)))
        self.product_vars = {}
        self.product_buttons = {}
        for index, (product, label) in enumerate(PRODUCTS.items()):
            variable = tk.BooleanVar(root)
            surface = ('#DEF4E9', '#FFF0D5', '#DFF2FC', '#EBE1F8', '#FBE4EA', '#DFE7FA')[index]
            label_style = f'Product{index}.TLabel'
            switch_style = f'Switch{index}.TButton'
            style.configure(label_style, background=surface, foreground='#14213E',
                            font=('Malgun Gothic', 10, 'bold'))
            style.configure(switch_style, background='#F5F1FF', foreground='#352271',
                            padding=(px(4), px(2)), font=('Malgun Gothic', 9, 'bold'),
                            borderwidth=1, bordercolor='#A99ACE', lightcolor='#A99ACE', darkcolor='#A99ACE')
            style.map(switch_style, background=[('disabled', '#E4E6ED'), ('active', '#DCD3F7')],
                      foreground=[('disabled', '#565E70')])
            card = tk.Frame(product_row, background=surface, highlightthickness=px(2),
                            highlightbackground='#A6B7DA')
            card.grid(row=0, column=index, sticky='nsew', padx=(0 if index == 0 else px(4), 0))
            product_row.columnconfigure(index, weight=1, uniform='products')
            symbol = ('✚', '▣', '▧', '◉', '▤', '♫')[index]
            colors = ('#087b61', '#8f5900', '#007ba1', '#5035aa', '#ac2447', '#1258b4')
            tk.Label(card, text=symbol, bg=surface, fg=colors[index],
                     font=('Segoe UI Symbol', 12, 'bold')).pack()
            product_label = f'{label} *' if product in ('alzip', 'alpdf', 'alsong') else label
            ttk.Label(card, text=product_label, style=label_style).pack()
            button = self.button(card, text='—', compound='left', style=switch_style,
                                command=lambda key=product: self.toggle_product(key), state='disabled')
            button.pack(pady=(0, px(2)))
            self.product_vars[product] = variable
            self.product_buttons[product] = button
        self.product_status = tk.StringVar(root)

        update_row = ttk.Frame(controls, style='Card.TFrame')
        update_row.grid(row=4, column=0, columnspan=2, sticky='ew')
        self.update_cancel = threading.Event()
        self.update_auto = tk.BooleanVar(value=self.auto_update_enabled())
        self.update_button = self.button(update_row, text='업데이트 확인',
                                        command=self.check_update, style='Update.TButton')
        self.update_button.grid(row=0, column=0, sticky='w', padx=(0, px(4)))
        self.auto_button = self.clickable(ttk.Checkbutton(
            update_row, text='관리 화면을 열 때 자동 확인', variable=self.update_auto,
            command=self.save_auto_update, style='Card.TCheckbutton'))
        self.auto_button.grid(row=0, column=1, sticky='w')
        self.cancel_button = self.button(update_row, text='다운로드 취소',
                                         command=self.update_cancel.set, state='disabled', style='Exit.TButton')
        self.cancel_button.grid(row=0, column=2, sticky='w', padx=px(4))
        update_help = self.button(update_row, text='업데이트 사용법', command=lambda: self.open_manual(7),
                                  style='Link.TButton')
        update_notes = self.button(update_row, text='업데이트 내역', command=self.open_release_notes,
                                   style='GitHub.TButton')

        update_links_wide = None

        def place_update_links(width):
            nonlocal update_links_wide
            wide = width >= sum(w.winfo_reqwidth() for w in (
                self.update_button, self.auto_button, self.cancel_button, update_notes, update_help)) + px(28)
            if wide == update_links_wide:
                return
            update_links_wide = wide
            update_notes.grid(row=0 if wide else 1, column=3 if wide else 0,
                              sticky='w', padx=(0, px(4)), pady=(0 if wide else px(4), 0))
            update_help.grid(row=0 if wide else 1, column=4 if wide else 1,
                             sticky='w', pady=(0 if wide else px(4), 0))

        update_row.bind('<Configure>', lambda event: place_update_links(event.width))
        place_update_links(0)

        self.notice = tk.StringVar()
        self.startup_value = tk.StringVar(value='확인 중…')
        self.last_value, self.total_value = tk.StringVar(value='확인 중…'), tk.StringVar(value='확인 중…')
        self.today_value = tk.StringVar(value='확인 중…')
        self.enabled_count = tk.StringVar(value='확인 중…')
        cards = ttk.Frame(dashboard_body, style='UI.TFrame')
        self.summary_cards = cards
        self.summary_cards_bottom_pad = px(8)
        cards.pack(fill='x', pady=(0, self.summary_cards_bottom_pad))
        dashboard_cards = []
        for i, (title, variable) in enumerate((
                ('오늘 제거', self.today_value), ('누적 제거 · 보관 로그', self.total_value),
                ('설정 ON 제품', self.enabled_count), ('최근 제거 시각', self.last_value))):
            edge = ('#69AE95', '#9197DA', '#AD8BD0', '#C796A4')[i]
            rim = tk.Frame(cards, bg='#DCE1F4', padx=px(2), pady=px(2),
                           highlightbackground=edge, highlightthickness=px(1))
            surface = ('#DEF4E9', '#DFE7FA', '#EBE1F8', '#FBE4EA')[i]
            frame_style, title_style, value_style = (
                f'Stat{i}.TFrame', f'StatTitle{i}.TLabel', f'StatValue{i}.TLabel')
            style.configure(frame_style, background=surface)
            style.configure(title_style, background=surface, foreground='#344869',
                            font=('Malgun Gothic', 9))
            style.configure(value_style, background=surface, foreground='#14213E',
                            font=('Malgun Gothic', 11 if i == 3 else 17, 'bold'))
            card = ttk.Frame(rim, padding=(px(8), px(4)), style=frame_style)
            card.pack(fill='both', expand=True)
            accent = tk.Canvas(rim, height=px(3), bg='#EDF1FC', highlightthickness=0)
            accent.pack(fill='x')
            for line, color in enumerate((edge, '#B5C9ED', '#DAE4F7')):
                accent.create_line(0, px(line), px(1800), px(line), fill=color, width=px(1))
            dashboard_cards.append(rim)
            caption = ttk.Label(card, text=title, style=title_style, width=1, justify='left')
            caption.pack(fill='x')
            caption.bind('<Configure>', self.wrap_to_width)
            label = ttk.Label(card, textvariable=variable, style=value_style, width=1)
            label.pack(fill='x')
            label.bind('<Configure>', lambda e: e.widget.configure(wraplength=max(1, e.width - 4)))

        self.responsive_columns(cards, dashboard_cards, wide_at=px(540))

        self.notice_label = ttk.Label(panel, textvariable=self.notice, style='Muted.TLabel',
                                      width=1, justify='left')
        self.notice_label.bind('<Configure>', self.wrap_to_width)
        self.notice.trace_add('write', lambda *_args: self.update_notice())
        self.notebook.pack(fill='both', expand=True)
        records_page = ttk.Frame(self.notebook, padding=px(8), style='UI.TFrame')
        run_page = ttk.Frame(self.notebook, padding=px(8), style='UI.TFrame')
        self.help_page = ttk.Frame(self.notebook, padding=px(8), style='UI.TFrame')
        self.manual_window = self.guide_text = self.manual_select = None
        info_page = ttk.Frame(self.notebook, padding=px(8), style='UI.TFrame')
        self.notebook.add(self.dashboard, text='통합 대시보드')
        self.notebook.add(records_page, text='차단 기록')
        self.finder_page = ttk.Frame(self.notebook, padding=px(8), style='UI.TFrame')
        self.notebook.add(self.finder_page, text='팝업 범인 찾기')
        finder_body = self.scroll_page(self.finder_page)
        self.finder_timer = None
        self.finder_result = tk.StringVar(value=FINDER_EMPTY)
        steps = self.page_card(finder_body, '선택 방법')
        steps_row = ttk.Frame(steps, style='Card.TFrame')
        steps_row.pack(fill='x', pady=(px(4), 0))
        step_cards = []
        for index, (step, instruction) in enumerate((
                ('1  창 선택', '선택 시작을 누릅니다.'),
                ('2  신원 확인', '3초 안에 대상 창을 가리킵니다.'),
                ('3  결과 확인', '소유 프로그램을 확인합니다.'),
                ('4  추가 확인', '타임머신을 보거나 신고를 미리 봅니다.'))):
            step_card = ttk.Frame(steps_row, padding=(px(7), px(5)), style='Stat2.TFrame')
            step_cards.append(step_card)
            ttk.Label(step_card, text=step, style='StatTitle2.TLabel',
                      font=('Malgun Gothic', 9, 'bold')).pack(anchor='w')
            caption = ttk.Label(step_card, text=instruction, width=1, style='StatTitle2.TLabel', justify='left')
            caption.pack(fill='x')
            caption.bind('<Configure>', self.wrap_to_width)

        self.responsive_columns(steps_row, step_cards, wide_at=px(680))

        finder_actions = ttk.Frame(finder_body, style='UI.TFrame')
        finder_actions.pack(fill='x', pady=(0, px(5)))
        self.finder_start = self.button(finder_actions, text='선택 시작', command=self.start_finder,
                                       style='Update.TButton')
        self.finder_start.pack(side='left')
        self.finder_cancel = self.button(finder_actions, text='취소', command=self.cancel_finder,
                                        state='disabled', style='UI.TButton')
        self.finder_cancel.pack(side='left', padx=px(5))
        self.finder_report = None
        self.finder_report_button = self.button(finder_actions, text='신고 미리보기',
                                               command=self.preview_finder_report,
                                               state='disabled', style='UI.TButton')
        self.finder_report_button.pack(side='left')
        self.button(finder_actions, text='사용법', command=lambda: self.open_manual(2),
                   style='Link.TButton').pack(side='right')
        self.button(finder_body, text='60초 타임머신으로 이동',
                   command=lambda: self.navigate(self.history_page), style='Link.TButton').pack(anchor='w')
        finder_result = self.page_card(finder_body, '확인 결과', fill='both', expand=True)
        ttk.Label(finder_result, text='소유 정보는 광고 여부를 판정하지 않습니다.',
                  style='CardTitle.TLabel').pack(side='bottom', anchor='w', pady=(px(4), 0))
        self.finder_result_box = self.result_text(finder_result, self.finder_result, height=5,
                                                   empty=FINDER_EMPTY)
        self.notebook.bind('<<NotebookTabChanged>>', self.finder_page_changed, add='+')
        self.history_page = ttk.Frame(self.notebook, padding=px(8), style='UI.TFrame')
        self.notebook.add(self.history_page, text='60초 타임머신')
        history_body = self.scroll_page(self.history_page)
        self.window_history = []
        self.history_status = tk.StringVar()
        self.history_detail = tk.StringVar()
        self.page_card(history_body, '확인 방법',
                       '1. 최근 목록에서 창을 찾습니다.  2. 행을 선택해 소유 정보를 확인합니다.\n'
                       '3. 미지원 광고라면 신고 미리보기를 엽니다.')
        history_header = ttk.Frame(history_body, style='UI.TFrame')
        history_header.pack(fill='x', pady=(0, px(4)))
        self.button(history_header, text='팝업 범인 찾기로 이동',
                   command=lambda: self.navigate(self.finder_page), style='Link.TButton').pack(side='left')
        self.history_report_button = self.button(history_header, text='신고 미리보기',
                                                command=self.preview_history_report,
                                                state='disabled', style='UI.TButton')
        self.history_report_button.pack(side='left', padx=px(4))
        self.button(history_header, text='사용법', command=lambda: self.open_manual(3),
                   style='Link.TButton').pack(side='right')
        status = ttk.Label(history_body, textvariable=self.history_status,
                           style='Muted.TLabel', justify='left', width=1)
        status.pack(fill='x', pady=(0, px(4)))
        status.bind('<Configure>', self.wrap_to_width)
        history_list = self.page_card(history_body, '최근 관측 창  ·  광고 여부 미판정')
        history_table = ttk.Frame(history_list, style='Card.TFrame')
        history_table.pack(fill='x', pady=(px(3), 0))
        self.history_tree = ttk.Treeview(history_table, columns=('age', 'program', 'pid', 'class'),
                                         show='headings', style='UI.Treeview', height=5, selectmode='browse')
        for col, label, width in (('age', '관측 시각', 86), ('program', '소유 프로그램', 168),
                                  ('pid', 'PID', 62), ('class', '창 클래스', 130)):
            self.history_tree.heading(col, text=label)
            self.history_tree.column(col, width=px(width), minwidth=px(48))
        scrollbar = ttk.Scrollbar(history_table, command=self.history_tree.yview)
        scrollbar.pack(side='right', fill='y')
        self.history_tree.configure(yscrollcommand=scrollbar.set)
        self.history_tree.pack(side='left', fill='both', expand=True)
        self.history_tree.tag_configure('stripe', background='#F0EEFC')
        detail = self.page_card(history_body, '선택한 창의 전체 정보')
        self.history_detail_box = self.result_text(detail, self.history_detail, height=4)
        self.history_tree.bind('<<TreeviewSelect>>', self.show_window_history_detail)
        self.notebook.bind('<<NotebookTabChanged>>', self.window_history_page_changed, add='+')
        self.effect_page = ttk.Frame(self.notebook, padding=px(8), style='UI.TFrame')
        self.notebook.add(self.effect_page, text='차단 효과 리포트')
        effect_body = self.scroll_page(self.effect_page)
        self.effect_snapshot = None
        self.effect_days = tk.IntVar(value=7)
        self.effect_heading = tk.StringVar(value='보관 로그 확인 중…')
        self.effect_coverage = tk.StringVar()
        self.effect_values = {}
        effect_cards = ttk.Frame(effect_body, style='UI.TFrame')
        effect_cards.pack(fill='x', pady=(0, px(5)))
        for index, (period, title) in enumerate((('today', '오늘 제거'), (7, '최근 7일'),
                                                 (30, '최근 30일'), ('total', '보관 누적'))):
            value = self.effect_values[period] = tk.StringVar(value='—')
            card = ttk.Frame(effect_cards, padding=(px(7), px(3)), style=f'Stat{index}.TFrame')
            card.grid(row=0, column=index, sticky='nsew', padx=(px(4) if index else 0, 0))
            effect_cards.columnconfigure(index, weight=1, uniform='effect')
            ttk.Label(card, text=title, style=f'StatTitle{index}.TLabel').pack(anchor='w')
            ttk.Label(card, textvariable=value, style=f'StatValue{index}.TLabel', font=('Malgun Gothic', 17, 'bold')).pack(anchor='w')
        effect_toolbar = ttk.Frame(effect_body, style='UI.TFrame')
        effect_toolbar.pack(fill='x')
        for days in (7, 30):
            self.clickable(ttk.Radiobutton(effect_toolbar, text=f'최근 {days}일', value=days,
                           variable=self.effect_days, command=self.render_effect_report,
                           style='Period.TRadiobutton')).pack(side='left', padx=(0, px(4)))
        effect_refresh = self.button(effect_toolbar, text='새로고침', command=self.refresh, style='UI.TButton')
        effect_refresh.pack(side='right')
        self.button(effect_toolbar, text='사용법', command=lambda: self.open_manual(5),
                   style='Link.TButton').pack(side='right')
        ttk.Label(effect_body, textvariable=self.effect_heading, style='UI.TLabel').pack(anchor='w')
        coverage = ttk.Label(effect_body, textvariable=self.effect_coverage, width=1,
                             style='Muted.TLabel', justify='left')
        coverage.pack(fill='x', pady=(0, px(4)))
        coverage.bind('<Configure>', self.wrap_to_width)
        comparison = ttk.Frame(effect_body, style='UI.TFrame')
        comparison.pack(fill='both', expand=True)
        chart = ttk.Frame(comparison, style='Card.TFrame')
        self.effect_chart_title = tk.StringVar(value='제품별 제거 확인')
        ttk.Label(chart, textvariable=self.effect_chart_title, style='CardTitle.TLabel',
                  padding=(px(6), 0)).pack(anchor='w')
        self.effect_chart = tk.Canvas(chart, width=1, height=px(185), bg=glass, highlightthickness=0)
        self.effect_chart.pack(fill='x')
        self.effect_chart.bind('<Configure>', self.draw_effect_chart)
        effect_table = ttk.Frame(comparison, style='Card.TFrame')
        ttk.Label(effect_table, text='제품별 상세 통계', style='CardTitle.TLabel',
                  padding=(px(6), 0)).pack(anchor='w')
        self.effect_tree = ttk.Treeview(effect_table, columns=('product', 'count', 'today', 'total', 'verification'),
                                       show='headings', style='UI.Treeview', height=7)
        for column, title, width, minimum in (('product', '제품', 95, 75), ('count', '기간 제거', 82, 66),
                                              ('today', '오늘', 66, 48), ('total', '보관 누적', 84, 72),
                                              ('verification', '실물 검증 상태', 160, 136)):
            self.effect_tree.heading(column, text=title)
            self.effect_tree.column(column, width=px(width), minwidth=px(minimum),
                                    anchor='center' if column in ('count', 'today', 'total') else 'w')
        for product, name in (*PRODUCTS.items(), (PRODUCT_UNIDENTIFIED, '제품 미확인')):
            status = 'NO_SAMPLE (무표본)' if product in ('alzip', 'alpdf', 'alsong') else (
                '제품 미확인' if product == PRODUCT_UNIDENTIFIED else '기존 실물 증거 있음')
            self.effect_tree.insert('', 'end', iid=product, values=(name, '—', '—', '—', status))
        self.effect_tree.pack(fill='x')
        for index, row in enumerate(self.effect_tree.get_children()):
            if index % 2:
                self.effect_tree.item(row, tags=('stripe',))
        self.effect_tree.tag_configure('stripe', background='#F0EEFC')
        comparison.columnconfigure(0, weight=1)
        comparison.columnconfigure(1, weight=1)
        comparison.rowconfigure(1, weight=1)

        def arrange_effect(width):
            wide = width >= px(800)
            column = int(wide)
            row = int(not wide)
            if chart.winfo_manager() and int(effect_table.grid_info()['column']) == column:
                return
            chart.grid(row=0, column=0, columnspan=1 if wide else 2, sticky='nsew',
                       padx=(0, px(5) if wide else 0), pady=(0, px(5) if not wide else 0))
            effect_table.grid(row=row, column=column, columnspan=1 if wide else 2, sticky='nsew')
            comparison.columnconfigure(0, minsize=px(290) if wide else 0)
            comparison.rowconfigure(0, weight=column)
            comparison.rowconfigure(1, weight=row)

        comparison.bind('<Configure>', lambda event: arrange_effect(event.width))
        arrange_effect(1)
        self.notebook.add(run_page, text='실행 설정')
        self.notebook.add(self.help_page, text='사용설명서')
        self.notebook.add(info_page, text='프로그램 정보')
        self.nav_buttons = {}
        self.nav_icons = {}
        self.nav_copy = {}
        groups = (
            ('광고 제거', '#254C91', (
                ('dashboard', '통합 대시보드', '제품별 설정과 최근 차단 활동을 한눈에 확인합니다.', self.dashboard),
                ('records', '차단 기록', '보관 로그에 남은 종료 확인 기록을 조회합니다.', records_page),
            )),
            ('광고 원인 찾기', '#633CA3', (
                ('finder', '팝업 범인 찾기', '선택한 창의 소유 프로그램을 확인합니다.', self.finder_page),
                ('timer', '60초 타임머신', '최근 관측된 창을 최대 60초 동안 확인합니다.', self.history_page),
            )),
            ('통계 및 분석', '#16735D', (
                ('report', '차단 효과 리포트', '7일·30일 종료 확인과 보관 누적을 비교합니다.', self.effect_page),
            )),
            ('프로그램 관리', '#394862', (
                ('settings', '실행 설정', '자동시작 경로와 백그라운드 실행을 관리합니다.', run_page),
                ('guide', '사용설명서', '기능별 사용 방법을 오프라인에서 읽습니다.', self.help_page),
                ('info', '프로그램 정보', '버전, 빌드와 제작자 정보를 확인합니다.', info_page),
            )),
        )
        for index, (group, color, entries) in enumerate(groups):
            group_style = f'NavGroup{index}.TLabel'
            style.configure(group_style, background=color, foreground='white',
                            font=('Malgun Gothic', 9, 'bold'), padding=(px(7), px(3)))
            ttk.Label(sidebar, text=group, style=group_style).pack(fill='x', pady=(px(5), px(3)))
            for icon, label, description, page in entries:
                key = str(page)
                normal = self.draw_nav_icon(tk, px, icon, color)
                active = self.draw_nav_icon(tk, px, icon, '#FFFFFF')
                self.nav_icons[key] = (normal, active)
                self.nav_copy[key] = (label, description)
                button = self.button(sidebar, text=f'  {label}', image=normal, compound='left',
                                    command=lambda target=page: self.navigate(target), style='Nav.TButton')
                button.pack(fill='x', pady=(0, px(3)))
                self.nav_buttons[key] = button
        self.notebook.bind('<<NotebookTabChanged>>', self.update_navigation, add='+')
        self.update_navigation()

        quick = self.page_card(dashboard_body, '빠른 작업')
        shortcuts = ttk.Frame(quick, style='Card.TFrame')
        shortcuts.pack(fill='x', pady=(px(4), 0))
        links = [self.button(shortcuts, text=label, command=action, style='Link.TButton')
                 for label, action in (
                     ('범인 찾기', lambda: self.navigate(self.finder_page)),
                     ('타임머신', lambda: self.navigate(self.history_page)),
                     ('광고 신고 안내', self.open_report_guide),
                     ('효과 리포트', lambda: self.navigate(self.effect_page)))]
        self.responsive_columns(shortcuts, links, wide_at=px(520))
        activity = ttk.Frame(dashboard_body, style='Card.TFrame', padding=(px(9), px(5)))
        activity.pack(fill='x')
        activity_header = ttk.Frame(activity, style='Card.TFrame')
        activity_header.pack(fill='x')
        ttk.Label(activity_header, text='최근 차단 활동', style='CardTitle.TLabel',
                  font=('Malgun Gothic', 10, 'bold')).pack(side='left')
        self.button(activity_header, text='전체 기록', command=lambda: self.navigate(records_page),
                    style='Link.TButton').pack(side='right')
        self.recent_activity = tk.StringVar(value='기록 확인 중…')
        label = ttk.Label(activity, textvariable=self.recent_activity, justify='left',
                          width=1, style='CardTitle.TLabel')
        label.pack(fill='x')
        label.bind('<Configure>', self.wrap_to_width)
        self.activity_label = label
        ttk.Label(records_page, textvariable=self.product_status, style='Muted.TLabel').pack(anchor='w')

        run_body = self.scroll_page(run_page)
        run_help = ttk.Frame(run_body, style='UI.TFrame')
        run_help.pack(fill='x')
        self.button(run_help, text='실행 설정 사용법', command=lambda: self.open_manual(6),
                   style='Link.TButton').pack(side='right')
        states = ttk.Frame(run_body, style='UI.TFrame')
        states.pack(fill='x', pady=(0, px(5)))
        self.run_state_labels = []
        for index, (heading, variable) in enumerate((('백그라운드 실행 상태', self.live_status),
                                                      ('Windows 로그인 자동시작', self.startup_value))):
            card = ttk.Frame(states, padding=(px(8), px(5)), style='Card.TFrame')
            card.grid(row=0, column=index, sticky='nsew', padx=(px(5) if index else 0, 0))
            states.columnconfigure(index, weight=1, uniform='run')
            ttk.Label(card, text=heading, style='CardTitle.TLabel').pack(anchor='w')
            label = ttk.Label(card, textvariable=variable, style='CardTitle.TLabel', width=1,
                              font=('Malgun Gothic', 10, 'bold'), justify='left', wraplength=px(160))
            label.pack(fill='x', pady=(px(3), 0))
            label.bind('<Configure>', self.wrap_to_width)
            self.run_state_labels.append(label)
        self.buttons = [self.blocking_button, *self.product_buttons.values(), self.update_button,
                        self.auto_button, effect_refresh]
        actions = self.page_card(run_body, '실행 조작')
        row = ttk.Frame(actions, style='Card.TFrame')
        row.pack(fill='x', pady=(px(3), 0))
        for index, (title, action) in enumerate((
                ('상태·기록 새로고침', self.refresh), ('자동시작 해제', self.disable),
                ('백그라운드 종료', self.stop), ('프로그램 제거 안내', self.guide))):
            button_style = ('Update.TButton', 'Exit.TButton', 'Exit.TButton', 'Link.TButton')[index]
            button = self.button(row, text=title, command=action, style=button_style)
            button.grid(row=index // 2, column=index % 2, sticky='ew', padx=px(2), pady=px(2))
            row.columnconfigure(index % 2, weight=1, uniform='actions')
            self.buttons.append(button)

        paths = self.page_card(run_body, '프로그램 경로')
        self.run_paths = {}
        self.path_labels = {}
        self.path_notice = tk.StringVar()
        for name in ('관리 프로그램', '백그라운드 프로그램', '자동시작 등록 경로'):
            line = ttk.Frame(paths, style='Card.TFrame')
            line.pack(fill='x', pady=(px(2), 0))
            ttk.Label(line, text=name, style='CardTitle.TLabel', width=17).pack(side='left')
            label = ttk.Label(line, text='확인 중…', width=1, style='CardTitle.TLabel')
            label.pack(side='left', fill='x', expand=True)
            label.bind('<Configure>', lambda event, key=name: self.fit_run_path(key, event.width))
            self.path_labels[name] = label
        path_notice = ttk.Label(paths, textvariable=self.path_notice, width=1,
                                style='CardTitle.TLabel', justify='left')
        path_notice.pack(fill='x')
        path_notice.bind('<Configure>', self.wrap_to_width)
        self.button(paths, text='경로 원문 보기', command=self.show_run_paths,
                   style='Link.TButton').pack(anchor='e')

        self.button(records_page, text='기록 새로고침', command=self.refresh, style='UI.TButton').pack(anchor='e')
        self.records_summary = tk.StringVar(value='읽을 수 있는 보관 로그 3개의 종료 확인 기준 (전체 보관 건수 중 최근 최대 100건 표시)')
        ttk.Label(records_page, text='최근 제거 기록 · 최대 100건',
                  style='UI.TLabel', font=('Malgun Gothic', 10, 'bold')).pack(anchor='w')
        ttk.Label(records_page, textvariable=self.records_summary,
                  style='Muted.TLabel').pack(anchor='w', pady=(0, px(4)))
        table = ttk.Frame(records_page, style='Card.TFrame')
        detail_frame = ttk.Frame(records_page, style='UI.TFrame')
        detail_frame.pack(side='bottom', fill='x', pady=(px(4), 0))
        self.detail = tk.Text(detail_frame, height=2, wrap='word', state='disabled', font=('Malgun Gothic', 9),
                              background='#eaf0f8', foreground='#40516b', relief='flat', padx=px(6), pady=px(2))
        detail_scroll = ttk.Scrollbar(detail_frame, command=self.detail.yview)
        self.detail.configure(yscrollcommand=detail_scroll.set)
        self.detail.pack(side='left', fill='both', expand=True)
        detail_scroll.pack(side='right', fill='y')
        self.set_detail('기록을 선택하면 PID · 상세 경로 · 원본 로그를 확인할 수 있습니다.')
        table.pack(fill='both', expand=True)
        self.tree = ttk.Treeview(table, columns=('time', 'program', 'result'), show='headings',
                                 style='UI.Treeview', height=1, selectmode='browse')
        for key, title, width in (('time', '차단 시각', 190), ('program', '대상 프로그램', 290), ('result', '처리 결과', 135)):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=px(width), minwidth=px(92), stretch=True)
        scroll = ttk.Scrollbar(table, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        self.tree.bind('<<TreeviewSelect>>', self.show_detail)
        ttk.Label(self.help_page, text='관리 화면을 사용하면서 별도 창에서 설명서를 읽을 수 있습니다.',
                  style='UI.TLabel').pack(anchor='w')
        self.button(self.help_page, text='독립 사용설명서 열기', command=self.open_manual,
                   style='Update.TButton').pack(anchor='w', pady=px(6))
        self.button(self.help_page, text='미지원 광고 신고 방법', command=self.open_report_guide,
                   style='Link.TButton').pack(anchor='w')
        self.build_information(info_page, ttk, VERSION, AUTHOR, FILE_VERSION, BUILD_STATUS)
        footer=ttk.Label(panel,text='백그라운드 실행 중 X·최소화는 트레이로 숨김 · 완전 종료는 관리 버튼 또는 트레이의 프로그램 종료',style='Muted.TLabel',wraplength=px(900))
        footer.pack(side='bottom',before=self.notebook,fill='x',pady=(px(6),0))
        footer.bind('<Configure>',lambda e:e.widget.configure(wraplength=max(100,e.width-4)))
        self.poll_id=root.after(50,self.poll)
        root.bind('<Destroy>',self.destroyed,add='+')
        self.refresh()
        if self.update_auto.get() and self.session is not None:
            self.root.after(500, lambda: self.check_update(automatic=True))

    @staticmethod
    def clickable(widget):
        def cursor(_event):
            shape = 'hand2' if widget.instate(['!disabled']) else 'arrow'
            if widget.cget('cursor') != shape:
                widget.configure(cursor=shape)

        widget.bind('<Enter>', cursor, add='+')
        widget.bind('<Motion>', cursor, add='+')
        return widget

    def button(self, parent, **options):
        from tkinter import ttk

        return self.clickable(ttk.Button(parent, **options))

    @staticmethod
    def wrap_to_width(event):
        event.widget.configure(wraplength=max(1, event.width - 4))

    def scroll_page(self, tab):
        import tkinter as tk
        from tkinter import ttk

        view = tk.Canvas(tab, width=1, height=1, background='#EDF1FC', highlightthickness=0)
        scroll = ttk.Scrollbar(tab, command=view.yview)
        view.configure(yscrollcommand=scroll.set)
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)
        view.grid(row=0, column=0, sticky='nsew')
        scroll.grid(row=0, column=1, sticky='ns')
        scroll.grid_remove()
        content = ttk.Frame(view, style='UI.TFrame')
        item = view.create_window(0, 0, window=content, anchor='nw')

        def resize(_event):
            view.itemconfigure(item, width=max(1, view.winfo_width()))
            fit = content.winfo_height() <= view.winfo_height()
            view.configure(scrollregion=(0, 0, view.winfo_width(), content.winfo_height()))
            showing = bool(scroll.winfo_manager())
            if fit and showing:
                scroll.grid_remove()
                view.yview_moveto(0)
            elif not fit and not showing:
                scroll.grid()

        def scroll_to_focus(event):
            widget = event.widget
            top = widget.winfo_rooty() - content.winfo_rooty()
            bottom = top + widget.winfo_height()
            height = view.winfo_height()
            if widget.winfo_height() <= height:
                if top < view.canvasy(0):
                    view.yview_moveto(top / content.winfo_height())
                elif bottom > view.canvasy(height):
                    view.yview_moveto((bottom - height) / content.winfo_height())

        def wheel(event):
            direction = -1 if event.delta > 0 else 1
            widget = event.widget
            if isinstance(widget, (tk.Text, ttk.Treeview)):
                first, last = widget.yview()
                if (direction < 0 and first > 0) or (direction > 0 and last < 1):
                    widget.yview_scroll(direction * 3, 'units')
                    return 'break'
            view.yview_scroll(direction, 'units')
            return 'break'

        def bind_controls(parent):
            for child in parent.winfo_children():
                child.bind('<FocusIn>', scroll_to_focus, add='+')
                child.bind('<MouseWheel>', wheel, add='+')
                bind_controls(child)

        content.bind('<Configure>', resize)
        view.bind('<Configure>', resize)
        view.bind('<MouseWheel>', wheel)
        content.bind('<MouseWheel>', wheel)
        tab.after_idle(lambda: bind_controls(content))
        return content

    def responsive_columns(self, parent, widgets, wide_at):
        gap = round(3 * self.scale)
        columns = None

        def arrange(width):
            nonlocal columns
            needed = len(widgets) if width >= wide_at else 2
            if needed == columns:
                return
            columns = needed
            for i, widget in enumerate(widgets):
                widget.grid(row=i//columns, column=i%columns, sticky='nsew',
                            padx=(0, gap), pady=(0, gap))
                parent.columnconfigure(i, weight=1 if i < columns else 0,
                                       uniform='columns' if i < columns else '')

        parent.bind('<Configure>', lambda event: arrange(event.width))
        arrange(1)

    def page_card(self, parent, title, text=None, **layout):
        from tkinter import ttk

        gap = round(5 * self.scale)
        card = ttk.Frame(parent, padding=(gap * 2, gap), style='Card.TFrame')
        card.pack(pady=(0, gap), **({'fill': 'x'} | layout))
        ttk.Label(card, text=title, style='CardTitle.TLabel',
                  font=('Malgun Gothic', 10, 'bold')).pack(anchor='w')
        if text is not None:
            label = ttk.Label(card, text=text, width=1,
                              style='CardTitle.TLabel', justify='left', wraplength=round(320 * self.scale))
            label.pack(fill='x', pady=(gap, 0))
            label.bind('<Configure>', self.wrap_to_width)
        return card

    @staticmethod
    def result_text(parent, variable, height, empty=None):
        import tkinter as tk
        from tkinter import ttk

        body = ttk.Frame(parent, style='Card.TFrame')
        body.pack(fill='both', expand=True, pady=(3, 0))
        text = tk.Text(body, height=height, width=1, wrap='char', relief='flat',
                       background='#EEF1FD', foreground='#14213E', font=('Malgun Gothic', 9), padx=5, pady=3)
        scroll = ttk.Scrollbar(body, command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side='left', fill='both', expand=True)
        def show_scroll(first, last):
            scroll.set(first, last)
            if float(first) == 0 and float(last) == 1:
                scroll.pack_forget()
            elif not scroll.winfo_manager():
                scroll.pack(side='right', fill='y', before=text)

        text.configure(yscrollcommand=show_scroll)
        text.tag_configure('empty', font=('Malgun Gothic', 12, 'bold'), foreground='#412F82', spacing1=5)

        def show(*_args):
            value = variable.get()
            text.configure(state='normal')
            text.replace('1.0', 'end', value)
            if empty is not None and value == empty:
                text.tag_add('empty', '1.0', 'end')
            text.configure(state='disabled')
            text.yview_moveto(0)

        trace = variable.trace_add('write', show)
        text.bind('<Destroy>', lambda _event: variable.trace_remove('write', trace))
        show()
        return text

    def fit_run_path(self, key, width):
        from tkinter import font

        if key not in self.run_paths:
            return
        label = self.path_labels[key]
        text = self.run_paths[key].replace('\n', ' · ')
        measure = font.Font(root=self.root, font=('Malgun Gothic', 9)).measure
        available = max(0, width - 5)
        if measure(text) > available:
            # Preserve the tail (normally the executable filename).
            low, high = 0, len(text)
            while low < high:
                size = (low + high + 1) // 2
                if measure('…' + text[-size:]) <= available:
                    low = size
                else:
                    high = size - 1
            text = '…' + (text[-low:] if low else '')
        label.configure(text=text)

    def show_run_paths(self):
        import tkinter as tk
        from tkinter import ttk

        full = '\n\n'.join(f'{name}\n{value}' for name, value in self.run_paths.items())
        if not full:
            return
        dialog = tk.Toplevel(self.root)
        dialog.title('프로그램 경로 원문')
        dialog.transient(self.root)
        size = lambda units: round(units * self.scale)
        screen_width = self.root.winfo_screenwidth()
        dialog.geometry(f'{min(size(560), screen_width - 56)}x{size(250)}'
                        f'+{self.root.winfo_rootx() + size(22)}+{self.root.winfo_rooty() + size(70)}')
        close = self.button(dialog, text='닫기', command=dialog.destroy, style='Exit.TButton')
        close.pack(side='bottom', anchor='e', padx=size(8), pady=size(6))
        text = tk.Text(dialog, wrap='char', padx=size(8), pady=size(6), font=('Malgun Gothic', 10))
        scroll = ttk.Scrollbar(dialog, command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        text.pack(fill='both', expand=True)
        text.insert('1.0', full)
        text.configure(state='disabled')
        dialog.bind('<Escape>', lambda _event: dialog.destroy())
        text.focus_set()

    @staticmethod
    def draw_nav_icon(tk, px, icon, color):
        # Draw fixed 16-point pictograms into Tk images, independent of fonts.
        paths = {
            'dashboard': (((2,2),(6,2),(6,6),(2,6),(2,2)), ((9,2),(13,2),(13,6),(9,6),(9,2)),
                          ((2,9),(6,9),(6,13),(2,13),(2,9)), ((9,9),(13,9),(13,13),(9,13),(9,9))),
            'records': (((2,6),(2,3),(5,3)), ((2,6),(4,3),(9,2),(13,5),(13,10),(10,13),(5,13),(3,11)),
                        ((8,5),(8,8),(10,10))),
            'finder': (((3,3),(7,2),(10,4),(11,7),(9,10),(5,11),(2,9),(2,5),(3,3)), ((10,10),(14,14))),
            'timer': (((6,1),(10,1)), ((8,1),(8,3)), ((8,3),(12,5),(14,9),(12,13),(8,14),(4,13),(2,9),(4,5),(8,3)),
                      ((8,6),(8,10),(10,10))),
            'report': (((2,13),(2,10)), ((6,13),(6,8)), ((10,13),(10,6)), ((14,13),(14,3)), ((2,7),(6,5),(9,6),(14,2))),
            'settings': (((5,2),(10,2),(11,4),(14,6),(14,10),(11,11),(10,14),(5,14),(4,12),(2,10),(2,6),(4,4),(5,2)),
                         ((6,6),(10,6),(10,10),(6,10),(6,6))),
            'guide': (((2,3),(6,3),(8,5),(10,3),(14,3),(14,12),(10,12),(8,14),(6,12),(2,12),(2,3)), ((8,5),(8,14))),
            'info': (((5,2),(10,2),(13,5),(13,10),(10,13),(5,13),(2,10),(2,5),(5,2)),
                     ((8,7),(8,10)), ((8,5),(8,5))),
            'external': (((7,3),(2,3),(2,13),(12,13),(12,8)), ((9,2),(14,2),(14,7)), ((14,2),(7,9))),
        }
        image = tk.PhotoImage(width=px(17), height=px(16))
        stroke = max(1, px(1))
        for path in paths[icon]:
            for (x0,y0),(x1,y1) in zip(path,path[1:]):
                dx, dy = px(x1)-px(x0), px(y1)-px(y0)
                steps = max(abs(dx),abs(dy),1)
                for step in range(steps+1):
                    x = px(x0) + round(dx * step / steps)
                    y = px(y0) + round(dy * step / steps)
                    image.put(color, to=(x, y, x + stroke, y + stroke))
        return image

    @staticmethod
    def draw_shield(parent, px, mascot=False):
        import tkinter as tk

        width, height = (58, 56) if mascot else (77, 71)
        canvas = tk.Canvas(parent, width=px(width), height=px(height), bg='#B5E1F8',
                           highlightthickness=0, takefocus=False)
        canvas.pack(side='right' if mascot else 'left')
        cx, cy = width / 2, height / 2
        if not mascot:
            for inset, color in ((0, '#1b3974'), (5, '#3264ab'), (12, '#57b9ff')):
                canvas.create_oval(px(inset + 2), px(13 + inset / 2), px(width - inset - 2),
                                   px(height - 6 - inset / 2), outline=color)
        shield = ((0, -29), (29, -19), (26, 7), (17, 20), (0, 30),
                  (-17, 20), (-26, 7), (-29, -19))
        for ratio, fill, outline in ((1.05, '#123c89', '#2779df'), (.94, '#0754bf', '#83eeff'),
                                     (.77, '#092d7e', '#298de5')):
            scale = ratio * (.72 if mascot else 1)
            coords = [px(coord) for x, y in shield for coord in (cx + x * scale, cy + y * scale)]
            canvas.create_polygon(coords, fill=fill, outline=outline, width=px(2))
        if not mascot:
            canvas.create_polygon(px(cx), px(cy - 22), px(cx + 21), px(cy - 14),
                                  px(cx + 17), px(cy + 7), px(cx), px(cy + 22),
                                  fill='#0b409a', outline='#2274cf')
        if mascot:
            for x in (cx - 6, cx + 6):
                canvas.create_oval(px(x - 2), px(cy - 5), px(x + 2), px(cy + 1), fill='#a4f7ff', outline='')
            canvas.create_arc(px(cx - 6), px(cy - 2), px(cx + 6), px(cy + 8),
                              start=195, extent=150, style='arc', outline='#a4f7ff', width=px(2))
        else:
            canvas.create_text(px(cx), px(cy), text='AD', fill='white',
                               font=('Segoe UI', 11, 'bold'))
            canvas.create_oval(px(cx - 15), px(cy - 15), px(cx + 15), px(cy + 15),
                               outline='#ff557b', width=px(3))
            canvas.create_line(px(cx - 11), px(cy + 11), px(cx + 11), px(cy - 11),
                               fill='#ff557b', width=px(3))

    @staticmethod
    def switch_image(tk, px, enabled):
        width, height = px(32), px(16)
        radius = (height - 1) / 2
        light = (36, 147, 251) if enabled else (105, 133, 162)
        dark = (5, 74, 198) if enabled else (55, 73, 102)
        knob = width - 1 - radius if enabled else radius
        image = tk.PhotoImage(width=width, height=height)
        for y in range(height):
            dy = y - radius
            dx = int((radius ** 2 - dy ** 2) ** .5)
            left, right = round(radius) - dx, width - round(radius) + dx
            track = '#%02x%02x%02x' % tuple(round(a + (b - a) * y / (height - 1))
                                            for a, b in zip(light, dark))
            pixels = ['#ffffff' if (x - knob) ** 2 + dy ** 2 <= (radius - px(2)) ** 2
                      else track for x in range(left, right)]
            image.put('{' + ' '.join(pixels) + '}', to=(left, y))
        return image

    def start_finder(self):
        if self.finder_timer is None:
            self.finder_start.state(['disabled'])
            self.finder_cancel.state(['!disabled'])
            self.set_finder_report(None)
            self.finder_countdown(3)

    def finder_countdown(self, seconds):
        if seconds:
            self.finder_result.set(f'{seconds}초 후 포인터 아래 창을 확인합니다.')
            self.finder_timer = self.root.after(1000, self.finder_countdown, seconds - 1)
            return
        try:
            result, preview = window_identity_at_pointer(include_report=True)
            self.finish_finder(result)
            self.set_finder_report(preview)
        except OSError as error:
            self.finish_finder(f'확인 불가: {error}')

    def finish_finder(self, result):
        self.finder_timer = None
        self.finder_result.set(result)
        self.finder_start.state(['!disabled'])
        self.finder_cancel.state(['disabled'])

    def cancel_finder(self):
        if self.finder_timer is not None:
            self.root.after_cancel(self.finder_timer)
            self.finish_finder('선택을 취소했습니다.')

    def finder_page_changed(self, _event):
        if self.notebook.select() != str(self.finder_page):
            self.cancel_finder()
            self.set_finder_report(None)
            self.finder_result.set(FINDER_EMPTY)

    def window_history_page_changed(self, _event=None):
        if self.notebook.select() == str(self.history_page) and self.root.state() != 'withdrawn':
            from system_tray import recent_window_history
            rows = recent_window_history()
            self.history_status.set(
                '백그라운드 창 관측을 확인할 수 없습니다.' if rows is None else
                f'최근 60초 · 최대 128건 · 관측 {len(rows)}건' if rows else
                '최근 60초에 관측된 창이 없습니다. 짧게 표시된 창은 누락될 수 있습니다.')
            self.render_window_history(rows or [])
        else:
            self.render_window_history([])

    def render_window_history(self, rows):
        if self.window_history == rows and self.history_detail.get():
            return
        self.window_history = rows
        selected = self.history_tree.selection()
        self.history_tree.delete(*self.history_tree.get_children())
        wall_offset = time.time() - time.monotonic()
        for index, (hwnd, pid, path, parent, name, observed) in enumerate(reversed(rows)):
            key = f'{hwnd}:{observed}'
            stamp = time.strftime('%H:%M:%S', time.localtime(wall_offset + observed))
            self.history_tree.insert('', 'end', iid=key, values=(
                stamp, ntpath.basename(path) if path else '미확인', pid, name), tags=('stripe',) if index % 2 else ())
        if selected and self.history_tree.exists(selected[0]):
            self.history_tree.selection_set(selected[0])
        self.show_window_history_detail()

    def show_window_history_detail(self, _event=None):
        choice = self.history_tree.selection()
        self.history_detail.set('목록에서 창을 선택하면 상세 정보가 표시됩니다.' if self.window_history else
                                '확인할 창 정보가 없습니다.')
        self.history_report_button.state(['disabled'])
        if not choice:
            return
        for hwnd, pid, path, parent, name, observed in self.window_history:
            if f'{hwnd}:{observed}' == choice[0]:
                self.history_detail.set(f'실행파일: {path or "미확인"}\n'
                                        f'창 클래스: {name or "미확인"}\n'
                                        f'PID: {pid} · 부모 PID: {parent if parent is not None else "미확인"}')
                self.history_report_button.state(['!disabled'])
                return

    def set_finder_report(self, preview):
        self.finder_report = preview
        self.finder_report_button.state(['!disabled'] if preview else ['disabled'])

    def preview_finder_report(self):
        if self.finder_report:
            self.show_report_preview(self.finder_report)

    def preview_history_report(self):
        from system_tray import HISTORY_SECONDS

        choice = self.history_tree.selection()
        if choice:
            for hwnd, _pid, path, _parent, name, observed in self.window_history:
                if choice[0] == f'{hwnd}:{observed}' and 0 <= time.monotonic() - observed < HISTORY_SECONDS:
                    self.show_report_preview(report_preview('history', path, name))
                    return
        self.window_history_page_changed()

    def show_report_preview(self, preview):
        import tkinter as tk
        from tkinter import ttk
        import webbrowser
        from app_info import BLOG
        from ALTools_Ad_Blocker import UPDATE_REPO

        dialog = tk.Toplevel(self.root)
        dialog.title('미지원 광고 신고 미리보기')
        dialog.transient(self.root)
        panel = ttk.Frame(dialog, padding=12, style='UI.TFrame')
        panel.pack(fill='both', expand=True)
        width = round(375 * self.scale)
        ttk.Label(panel, text=preview, justify='left', wraplength=width,
                  style='UI.TLabel').pack(fill='x')
        ttk.Label(panel, text='경로와 식별 가능 정보는 가리거나 제외했습니다. 내용을 확인한 뒤 직접 제출하세요.',
                  wraplength=width, style='Muted.TLabel').pack(fill='x', pady=(8, 5))
        status = tk.StringVar()
        ttk.Label(panel, textvariable=status, wraplength=width,
                  style='UI.TLabel').pack(fill='x', pady=(0, 5))
        actions = ttk.Frame(panel, style='UI.TFrame')
        actions.pack(fill='x')

        def copy_preview():
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(preview)
            except tk.TclError:
                status.set('클립보드에 복사할 수 없습니다.')
                return
            status.set('미리보기 내용을 복사했습니다.')

        self.button(actions, text='확인 후 복사', command=copy_preview, style='Update.TButton').pack(side='left')
        self.button(actions, text='닫기', command=dialog.destroy, style='Exit.TButton').pack(side='right')
        links = ttk.Frame(panel, style='UI.TFrame')
        links.pack(fill='x', pady=(8, 0))
        for label, url in (('제작자 블로그', BLOG),
                           ('공식 GitHub 이슈', f'https://github.com/{UPDATE_REPO}/issues')):
            self.button(links, text=label, command=lambda address=url: webbrowser.open(address),
                       style='GitHub.TButton' if 'GitHub' in label else 'Blog.TButton').pack(side='left', padx=(0, 4))
        dialog.bind('<Escape>', lambda _event: dialog.destroy())
        dialog.wait_visibility()
        dialog.grab_set()
        dialog.focus_set()

    def close(self):
        self.close_manual()
        self.set_finder_report(None)
        self.render_window_history([])
        self.cancel_finder()
        try: running = self.services._running()
        except Exception: running = None
        if running is True and self.session is not None:
            self.root.withdraw()
            try:
                from system_tray import notify_hidden
                notify_hidden()
            except (OSError,RuntimeError):pass
        else:
            # No monitor/tray to return to: close normally rather than strand UI.
            self.root.destroy()

    def minimized(self, event):
        if event.widget == self.root and self.root.state() == 'iconic':
            self.close()  # Immediate event handler, no auto-hide timer.

    def restore(self):
        self.root.deiconify();self.root.lift();self.root.focus_force()
        self.refresh()

    def set_live_state(self, running, error=None):
        if error is not None or type(running) is not bool:
            text='백그라운드 프로그램의 실행 상태를 확인할 수 없습니다.'
        elif running:
            text='백그라운드 프로그램 실행 중'
        else:
            text='백그라운드 프로그램이 종료되어 있습니다.'
        live = running if error is None and type(running) is bool else None
        self.live_status.set(text)
        self.run_state_labels[0].configure(style={True: 'Running.TLabel', False: 'Stopped.TLabel',
                                                  None: 'Unknown.TLabel'}[live])
        if live is not self.monitor_live and getattr(self, 'run_paths', None):
            key = '백그라운드 프로그램'
            self.run_paths[key] = '실행 중인 프로그램 없음' if live is False else '실행 경로 확인 불가'
            self.fit_run_path(key, self.path_labels[key].winfo_width())
        self.monitor_live = live
        self.update_top_status()

    def set_detail(self, text):
        self.detail.configure(state='normal'); self.detail.delete('1.0','end')
        self.detail.insert('1.0',text); self.detail.configure(state='disabled')

    def set_blocking_state(self, value=None, error=None):
        from blocker_state import describe
        self.blocking_desired=value.get('desired') if isinstance(value,dict) else None
        self.blocking_status.set(describe(value) if isinstance(value,dict) else '차단 상태 확인 실패: '+str(error or '미확인'))
        self.blocking_setting_known = isinstance(value, dict) and not value.get('error') and error is None
        self.update_top_status()
        label = {True: '전체 ON', False: '전체 OFF', None: '전체 미확인'}
        self.blocking_button.configure(text=label[self.blocking_desired],
            image=self.switch_images.get(self.blocking_desired, ''),
            state='normal' if self.blocking_desired is not None and not self.busy else 'disabled')
        products = value.get('products', {}) if isinstance(value, dict) else {}
        self.enabled_count.set(f'{sum(enabled is True for enabled in products.values())}종'
                               if all(type(products.get(key)) is bool for key in self.product_buttons) else '미확인')
        for product, button in self.product_buttons.items():
            enabled = products.get(product)
            if type(enabled) is bool and not self.busy:
                self.product_vars[product].set(enabled)
                state = 'ON' if enabled else 'OFF'
                button.configure(text=state, image=self.switch_images[enabled])
                button.state(['!disabled'])
            else:
                button.state(['disabled'])
                if type(enabled) is not bool:
                    button.configure(text='—', image='')

    def toggle_product(self, product):
        enabled = not self.product_vars[product].get()
        self.run(lambda: self.services.set_product(product, enabled))

    def toggle_blocking(self):
        if self.blocking_desired is not None:
            target=not self.blocking_desired
            self.run(lambda:self.services.set_blocking(target))

    def show_detail(self, event=None):
        selected=self.tree.selection()
        record=self.records.get(selected[0]) if selected else None
        if record:
            identity = f'PID {record.pid}'
            if record.hwnd is not None:
                identity += f' · HWND {record.hwnd}'
            self.set_detail(f'{identity} · {record.result_label}\n경로: {record.path}\n원본 로그: {record.source}')

    def destroyed(self, event):
        if event.widget == self.root:
            for timer in (self.poll_id, self.finder_timer):
                if timer is not None:
                    self.root.after_cancel(timer)

    def run(self, action):
        if self.busy:
            return
        self.busy = True
        for button in self.buttons:
            button.configure(state='disabled')
        def work():
            try:
                message = action() if action else ''
                self.messages.put((message, self.services.snapshot(), None))
            except Exception as exc:
                self.messages.put(('', None, str(exc)))
        threading.Thread(target=work, daemon=True).start()

    def auto_update_path(self):
        from app_info import data_directory
        return data_directory() / 'auto-update-check'

    def auto_update_enabled(self):
        try:
            with self.auto_update_path().open('rb') as stream:
                return stream.read(2) == b'1'
        except OSError:
            return False

    def save_auto_update(self):
        import os
        import tempfile
        path = self.auto_update_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                staging = stream.name
                try:
                    stream.write(b'1' if self.update_auto.get() else b'0')
                    stream.close()
                    os.replace(staging, path)
                finally:
                    if os.path.exists(staging):
                        os.unlink(staging)
        except OSError as exc:
            self.update_auto.set(self.auto_update_enabled())
            self.dialog.showerror('업데이트 설정', str(exc), parent=self.root)

    def check_update(self, automatic=False):
        from ALTools_Ad_Blocker import latest_update
        if automatic and self.busy:
            self.root.after(500, lambda: self.check_update(automatic=True))
            return

        def check():
            try:
                release = latest_update()
            except (OSError, ValueError, KeyError, TypeError) as exc:
                if automatic:
                    return f'자동 업데이트 확인 실패: {exc}'
                raise
            if release is None:
                return '' if automatic else '설치 가능한 신규 업데이트가 없습니다.'
            return lambda: self.offer_update(release)

        self.run(check)

    def offer_update(self, release):
        import sys
        from ALTools_Ad_Blocker import prepare_update
        if not getattr(sys, 'frozen', False):
            self.notice.set(f'{release[0]} 업데이트가 있습니다. 설치는 배포 EXE에서 지원합니다.')
            return
        if not self.dialog.askyesno(
            '업데이트 설치', f'{release[0]} 버전을 다운로드하고 설치할까요?\n'
            '검증을 마치면 감시와 관리 화면이 정상 종료되고 새 버전이 시작됩니다.',
            parent=self.root,
        ):
            return
        self.update_cancel.clear()
        self.cancel_button.configure(state='normal')

        def install():
            try:
                return prepare_update(release, self.update_cancel)
            except InterruptedError:
                return '업데이트를 취소했습니다.'

        self.run(install)

    def refresh(self):
        self.run(None)

    def poll(self):
        if self.session is not None and self.session.exit_requested():
            self.root.destroy();return
        if self.session is not None and self.session.show_requested():
            self.restore()
        if time.monotonic() >= self.next_live_check:
            self.next_live_check=time.monotonic()+2
            try: running=self.services._running();error=None
            except Exception as exc:running=None;error=str(exc)
            self.set_live_state(running,error)
            self.window_history_page_changed()
            try:self.set_blocking_state(self.services.blocking.snapshot())
            except Exception as exc:self.set_blocking_state(error=exc)
            if running is False and self.session is not None and self.root.state()=='withdrawn':
                self.root.destroy();return
        try:
            message, data, error = self.messages.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            self.cancel_button.configure(state='disabled')
            for button in self.buttons:
                button.configure(state='normal')
            if error:
                try:
                    self.set_blocking_state(self.services.blocking.snapshot())
                except Exception as exc:
                    self.set_blocking_state(error=exc)
                self.product_status.set('설정 오류: ' + error)
                self.notice.set('처리 실패: ' + error + ' — 상태를 새로고침하여 확인하세요.')
                self.dialog.showerror('처리 실패', error, parent=self.root)
            else:
                self.render(data, '' if callable(message) else message)
                if isinstance(message, str) and '차단 설정' in message:
                    self.product_status.set(message)
                if callable(message):
                    message()
        self.poll_id = self.root.after(100, self.poll)

    def navigate(self, page):
        self.notebook.select(page)
        if page is self.help_page:
            self.open_manual()

    def update_navigation(self, _event=None):
        selected = self.notebook.select()
        for name, button in self.nav_buttons.items():
            active = name == selected
            button.configure(style='NavSelected.TButton' if active else 'Nav.TButton',
                             image=self.nav_icons[name][int(active)])
        if selected in self.nav_copy:
            heading, description = self.nav_copy[selected]
            self.page_heading.set(heading)
            self.page_description.set(description)
            self.root.title(f'ALTools Ad Blocker — {heading}')

    def update_notice(self):
        if self.notice.get():
            if not self.notice_label.winfo_manager():
                self.notice_label.pack(before=self.notebook, fill='x', pady=(0, round(4*self.scale)))
        else:
            self.notice_label.pack_forget()

    def update_top_status(self):
        setting = self.blocking_desired if self.blocking_setting_known else None
        setting_text = {True:'ON', False:'OFF', None:'미확인'}[setting]
        live_text = {True:'실행 중', False:'중지', None:'미확인'}[self.monitor_live]
        self.top_status.set(f'전체 차단 설정 {setting_text} · 백그라운드 {live_text}')

    def draw_effect_chart(self, _event=None):
        from tkinter import font

        chart = self.effect_chart
        chart.delete('all')
        snapshot = self.effect_snapshot
        px = lambda units: round(units * self.scale)
        if snapshot is None:
            chart.create_text(px(9), px(12), text='표시할 기간 집계가 없습니다.',
                              fill='#425274', anchor='w', font=('Malgun Gothic', 9))
            return
        counts = snapshot['counts'][self.effect_days.get()]
        rows = self.effect_tree.get_children()
        largest = max((counts.get(row, 0) for row in rows), default=0) or 1
        text_font = font.Font(root=self.root, font=('Malgun Gothic', 9))
        start = px(88)
        plot_width = max(1, chart.winfo_width() - start - text_font.measure(f'{largest:,}건') - px(16))
        ticks = sorted({0, largest // 2, largest})
        for tick in ticks:
            x = start + round(plot_width * (tick / largest))
            chart.create_line(x, px(5), x, px(160), fill='#CDD5EB')
            chart.create_text(x, px(173), text=f'{tick:,}', fill='#344869', font=('Malgun Gothic', 8))
        chart.create_line(start, px(160), start + plot_width, px(160), fill='#B7C1E0')
        for index, row in enumerate(rows):
            y = px(14 + index * 21)
            count = counts.get(row, 0)
            chart.create_text(px(8), y, anchor='w', text=self.effect_tree.set(row, 'product'),
                              fill='#344869', font=('Malgun Gothic', 9))
            end = start
            if count:
                end += max(1, round(plot_width * (count / largest)))
                chart.create_rectangle(start, y - px(5), end, y + px(5), outline='',
                                       fill=('#436FC6' if index in (0, 2) else '#6555CC'),
                                       tags=('count-bar', row))
            chart.create_text(end + px(5), y, anchor='w', text=f'{count:,}건', fill='#14213E',
                              font=('Malgun Gothic', 9), tags=('count-label', row))

    def render_effect_report(self):
        snapshot = self.effect_snapshot
        if snapshot is None:
            self.effect_heading.set('보관 로그 집계를 확인할 수 없습니다.')
            self.effect_coverage.set('')
            for period in (7, 30):
                self.effect_values[period].set('—')
            self.draw_effect_chart()
            for row in self.effect_tree.get_children():
                self.effect_tree.set(row, 'count', '—')
            return
        days = self.effect_days.get()
        self.effect_chart_title.set(f'제품별 제거 확인 · 최근 {days}일')
        counts = snapshot['counts'][days]
        for period in (7, 30):
            self.effect_values[period].set(f"{sum(snapshot['counts'][period].values()):,}건")
        self.effect_heading.set(f"{snapshot['starts'][days]} ~ {snapshot['day']}  ·  제거 확인 {sum(counts.values()):,}건")
        if snapshot['oldest'] is None:
            covered = '보관 기록 범위: 확인 가능한 시각 기록 없음'
        else:
            covered = (f"보관 기록 범위: {snapshot['oldest'][:16]} ~ "
                       f"{snapshot['newest'][:16]}")
        issues = []
        if snapshot.get('rotating'):
            issues.append('읽는 중 로그가 순환했습니다. 새로고침으로 재확인하세요.')
        if snapshot['unreadable'] or snapshot['damaged']:
            issues.append(f"읽기 실패 {snapshot['unreadable']}개 파일 / 손상 종료 기록 {snapshot['damaged']}건")
        if snapshot['duplicates']:
            issues.append(f"중복 종료 기록 {snapshot['duplicates']}건 제외")
        if snapshot['excluded_tests']:
            issues.append(f"표식 있는 시험 기록 {snapshot['excluded_tests']}건 제외")
        self.effect_coverage.set('\n'.join((
            covered, 'Windows 현지 날짜 기준 · 읽힌 기록만 집계하며 기간 전체의 관측을 보장하지 않습니다.',
            ' · '.join(issues),
        )).rstrip())
        for row in self.effect_tree.get_children():
            self.effect_tree.set(row, 'count', f'{counts.get(row, 0):,}건')
        self.draw_effect_chart()

    def render(self, data, message=''):
        startup = data.get('startup', {})
        self.set_live_state(data.get('running'), data.get('running_error'))
        self.set_blocking_state(data.get('blocking'), data.get('blocking_error'))
        from app_info import application_target

        label = startup.get('label') if 'startup_error' not in data else None
        self.startup_value.set(label or '자동시작 상태 확인 불가')
        self.run_state_labels[1].configure(style={
            '로그인 자동시작 등록됨': 'Running.TLabel',
            '등록 없음': 'Stopped.TLabel',
        }.get(label, 'Unknown.TLabel'))
        entries = startup.get('entries', []) if 'startup_error' not in data else []
        current = str(application_target())
        info = data.get('monitor_info', {})
        monitor_path = info.get('path') if info.get('status') == 'AVAILABLE' and self.monitor_live is True else None
        paths = '\n'.join(entry['target'] for entry in entries)
        self.run_paths = {
            '관리 프로그램': current,
            '백그라운드 프로그램': monitor_path or ('실행 중인 프로그램 없음' if self.monitor_live is False
                                                 else '실행 경로 확인 불가'),
            '자동시작 등록 경로': paths or {
                '등록 없음': '등록된 경로 없음',
                '동명 시작 항목 확인 필요': '동명 항목 · 이 프로그램의 등록 경로 확인 불가',
            }.get(label, '자동시작 등록 경로 확인 불가'),
        }
        self.path_notice.set(startup_path_notice(entries, current))
        for key, widget in self.path_labels.items():
            self.fit_run_path(key, widget.winfo_width())
        history = data['history']
        self.effect_snapshot = history.get('effect')
        self.render_effect_report()
        stats = history if 'by_product' in history else summarize(history['records'])
        self.today_value.set(f"{stats['today']:,}건")
        self.total_value.set(f"{history['total']:,}건")
        self.effect_values['today'].set(self.today_value.get())
        self.effect_values['total'].set(self.total_value.get())
        for product in self.effect_tree.get_children():
            self.effect_tree.set(product, 'today', f"{stats['today_by_product'].get(product, 0):,}건")
            self.effect_tree.set(product, 'total', f"{stats['by_product'].get(product, 0):,}건")
        self.last_value.set(history['records'][0].timestamp[:19].replace(' ', '\n', 1) if history['records'] else '확인된 기록 없음')
        self.recent_activity.set('\n'.join(
            f'{record.timestamp[:16]}  {program_name(record.path)}  ·  {record.result_label}'
            for record in history['records'][:3]) or '확인된 차단 활동이 없습니다.')
        self.records_summary.set(
            f"읽을 수 있는 보관 로그 3개의 종료 확인 기준 · 전체 보관 {history['total']:,}건 중 최근 {len(history['records']):,}건 표시 (최대 100건)")
        self.tree.delete(*self.tree.get_children()); self.records.clear()
        for record in history['records']:
            item=self.tree.insert('', 'end', values=(record.timestamp, program_name(record.path), record.result_label))
            self.records[item]=record
        self.set_detail('기록을 선택하면 PID · 상세 경로 · 원본 로그를 확인할 수 있습니다.')
        detail = '\n'.join(history['errors']) if history['errors'] else (
            '로그 파일이 없습니다. 확인된 성공 기록 0건입니다.' if history['missing'] else '')
        self.notice.set('\n'.join(x for x in (message, data.get('running_error'), detail) if x))

    def stop(self):
        if self.dialog.askyesno('프로그램 종료 확인', '실행 중인 백그라운드 프로그램을 종료할까요?\n자동시작 설정은 유지됩니다.', parent=self.root):
            self.run(self.services.stop)

    def disable(self):
        if self.dialog.askyesno('자동시작 해제 확인', '현재 사용자의 이 프로그램 자동시작을 해제할까요?\n백그라운드 프로그램은 계속 실행되며, 수동 실행해도 자동 재등록하지 않습니다.', parent=self.root):
            self.run(self.services.disable)

    def open_manual(self, topic=None):
        import tkinter as tk
        from tkinter import ttk
        from app_info import SAFETY_NOTICE, VERSION

        if self.manual_window is not None:
            if topic is not None:
                self.manual_select(topic)
            self.manual_window.deiconify()
            self.manual_window.lift()
            return
        topics = (
            ('처음 사용하기', '1. ZIP을 풀고 ALTools_Ad_Blocker.exe를 실행합니다. Python 설치는 필요하지 않습니다.\n'
             '2. 통합 대시보드에서 백그라운드 실행 상태와 전체·6종 제품 설정을 확인합니다.\n'
             '3. 차단 기록에서는 전체 보관 건수 중 최근 최대 100건의 종료 확인 기록을 선택해 PID·경로·원본 로그를 확인합니다.\n'
             '4. 백그라운드 실행 중 창 닫기(X)나 최소화는 프로그램을 끄지 않고 트레이로 숨깁니다. 트레이 아이콘 더블클릭으로 다시 엽니다.\n\n'
             '[기능 구분] 팝업 범인 찾기와 60초 타임머신은 모든 프로그램 창의 소유 정보를 읽는 범용 신원 확인 도구입니다. '
             '자동 닫기는 등록된 알툴즈 대상에만 동작하며, 알약·알씨·알캡처는 실제 종료 증거가 있고 알집·알PDF·알송은 실물 미검증(NO_SAMPLE)입니다. '
             '카카오톡 PC 독립 광고 지원은 실물 미확보로 보류 중입니다.'),
            ('광고 차단 설정', '1. 통합 대시보드에서 전체 차단 스위치와 6종 제품별 스위치를 각각 켜거나 끕니다.\n'
             '2. 전체 OFF는 모든 자동 닫기를 멈추되 기존 6종 개별 설정 값은 그대로 보관합니다. 전체 ON에서는 개별 OFF로 둔 제품만 예외로 건너뜁니다.\n'
             '3. 별표(*)가 붙은 알집·알PDF·알송은 등록 제품이지만 실물 미검증(NO_SAMPLE) 상태입니다. 설정이 ON이어도 실제 팝업 표본이 없으면 자동 제거를 장담할 수 없습니다.\n\n'
             '[광고가 계속 뜰 때 점검 순서] ① 상단에서 백그라운드가 실행 중인지 확인 → ② 전체 차단 및 해당 제품 스위치가 ON인지 확인 → '
             '③ 보호 대상 창(본체·설정·보안 경고)이거나 미지원 프로그램인지 범인 찾기·타임머신으로 확인하세요.'),
            ('팝업 범인 찾기', '1. 팝업 범인 찾기에서 선택 시작을 누릅니다.\n'
             '2. 3초 카운트다운 안에 마우스 포인터를 정체를 알고 싶은 대상 창 위에 올려둡니다. 선택 중 취소를 누르거나 다른 메뉴로 이동하면 취소됩니다.\n'
             '3. 완료 후 프로그램명·실행파일 경로·PID·창 클래스·소유 관계가 표시됩니다.\n\n'
             '[결과 해석과 주의] 이 결과는 어느 프로그램이 띄운 창인지 읽기 전용으로 확인할 뿐, 광고나 악성 여부를 판정하거나 창을 자동으로 닫지 않습니다. '
             '관리 화면 자체를 가리키거나 권한이 제한된 시스템 창은 확인이 거절됩니다. 창이 3초 안에 사라졌다면 60초 타임머신에서 찾으세요.'),
            ('60초 타임머신', '1. 백그라운드가 실행 중인 상태에서 최근 60초 안에 새로 나타난 최상위 창이 목록에 기록됩니다.\n'
             '2. 목록 행을 선택하면 실행파일 전체 경로·창 클래스·PID·부모 PID를 목록 아래에서 확인할 수 있습니다.\n'
             '3. 기록은 메모리에만 최대 60초·최대 128건 유지되며 파일로 자동 저장되지 않습니다.\n\n'
             '[관측 한계와 문제 해결] 백그라운드가 중지된 상태에서는 관측되지 않습니다. 일반 앱 창도 함께 표시되며, 1초 미만으로 즉시 사라진 창이나 접근이 제한된 창은 누락되거나 미확인으로 표시될 수 있습니다. '
             '목록에서 선택한 지 60초가 지난 행은 신고 미리보기 시 만료로 처리되므로 새로 확인한 뒤 선택하세요.'),
            ('미지원 광고 신고', '1. 범인 찾기 결과 또는 60초 타임머신에서 대상을 선택한 뒤 신고 미리보기를 누릅니다.\n'
             '2. 미리보기 창에서 개인정보 가림 결과를 확인합니다. 전체 경로·PID·창 핸들(HWND)은 제외되며 사용자 계정명이나 모호한 식별자는 [가림] 또는 제외됨으로 바뀝니다.\n'
             '3. 확인 후 복사를 눌러 화면에 보이는 문자열만 복사합니다. 복사하지 않고 닫을 수도 있습니다.\n'
             '4. 기술 신고·미지원 광고·오탐 제보는 GitHub Issues에, 사용법·일반 문의는 제작자 블로그에 직접 작성하세요. 앱은 자동으로 제출하지 않습니다.\n\n'
             '작성 예시 (가상 프로그램 및 상황)\n'
             '프로그램 버전: ALTools Ad Blocker 2.0.1.17\n'
             '실행파일명: SamplePlayer.exe / 창 클래스: SamplePlayerWindow\n'
             '상황: 프로그램을 열면 오른쪽 하단에 새 광고 창이 표시됩니다.\n'
             '빈도: 가끔 반복되며 현재 버전에서 남아 있습니다.\n\n'
             '계정명·메일·문서 내용·전체 경로 등은 추가로 붙여넣지 마세요. 신고는 안전한 규칙 검토 참고 자료이며, 신고만으로 자동 차단 규칙이 등록되지 않습니다.'),
            ('차단 효과 리포트', '1. 최근 7일 또는 30일 버튼을 눌러 기간별 제거 현황과 막대 그래프를 비교합니다. Windows 현지 날짜(오늘 포함) 기준입니다.\n'
             '2. 오늘·7일·30일·보관 누적 카드는 모두 로그에 기록된 실제 창 종료 확인 성공 건만 집계합니다(단순 감지·종료 요청·시험 표식·순환 중복은 제외).\n'
             '3. 차단 기록 화면의 목록은 전체 보관 건수(보관 누적) 중 최근 최대 100건만 표시하므로, 총 건수가 100건을 넘으면 두 화면의 표시 건수가 다를 수 있습니다.\n\n'
             '[보관 범위 해석] 화면에 표시되는 보관 기록 범위는 읽을 수 있는 blocker.log(.1·.2 포함)에서 읽힌 첫·마지막 기록 시각이며, 그 기간 전체를 빠짐없이 감시했다는 뜻은 아닙니다.'),
            ('실행 설정', '1. 실행 설정에서 백그라운드 실행 상태(실행 중/중지)와 Windows 로그인 자동시작 등록 상태를 각각 확인합니다.\n'
             '2. 로그인 자동시작을 켜려면 EXE에 --enable-startup 옵션을 붙여 실행하세요. 수동 실행만으로는 자동시작이 바뀌지 않으며, --manage는 관리 화면만 엽니다.\n'
             '3. 긴 경로는 줄여 표시되므로 경로 원문 보기로 전체 경로를 확인하세요.\n\n'
             '[동명 시작 항목 확인 필요] 같은 이름(ALTools_Ad_Blocker_New)의 자동시작 항목이 현재 실행 경로와 다른 위치를 가리키면 기존 항목을 보호하기 위해 등록 상태를 덮어쓰지 않습니다. '
             '경로 원문을 확인한 뒤 필요 시 기존 등록을 정리하고 다시 등록하세요. 백그라운드 종료와 자동시작 해제는 확인 후 진행됩니다.'),
            ('자동 업데이트', '1. 통합 대시보드의 업데이트 확인을 누르거나, 관리 화면을 열 때 자동 확인 옵션을 켜 둘 수 있습니다.\n'
             '2. 자동 확인은 새 버전 유무만 확인하며 설치 승인이 아닙니다. 안내 창에서 사용자가 직접 설치를 승인해야 다운로드가 시작됩니다.\n'
             '3. 공식 GitHub Release의 크기·SHA-256·PE 버전을 검증하며, 다운로드 중 취소 버튼으로 중단할 수 있습니다.\n'
             '4. 설치가 완료되면 기존 파일을 보존한 채 %LOCALAPPDATA%\\ALTools_Ad_Blocker_New\\updates\\ 아래 버전별 폴더에 분리 설치되고, 자동시작 경로도 새 실행 파일로 자동 전환됩니다.\n\n'
             'v2.0.1.15 → v2.0.1.16 실제 공개 자동 업데이트 전환·무결성·설정/기록 보존·Run 경로 전환·중복 방지 검증을 완료했습니다(재부팅 후 기동은 별도 미검증).'),
            ('ALTools Ad Blocker 제거 방법', '1. 실행 설정에서 자동시작 해제를 선택한 뒤 백그라운드 종료를 차례로 실행합니다.\n'
             '2. 관리창을 닫고 작업 관리자에서 본인이 실행한 경로(자동 업데이트를 사용한 경우 %LOCALAPPDATA%\\ALTools_Ad_Blocker_New\\updates\\ 아래 실행 파일 포함)가 종료됐는지 확인합니다.\n'
             '3. 본인의 차단기 전용 폴더만 탐색기에서 직접 삭제합니다. 파일 사용 중 오류가 나면 백그라운드나 관리창이 남아 있는지 먼저 확인하세요. 설정과 기록(%LOCALAPPDATA%\\ALTools_Ad_Blocker_New)은 문의에 필요하면 보관하고, 필요 없으면 함께 정리할 수 있습니다.'),
        )
        manual = tk.Toplevel(self.root)
        self.manual_window = manual
        manual.title('ALTools Ad Blocker — 사용설명서')
        px = lambda n: round(n*self.scale)
        gap = px(12)
        width = max(px(565), min(px(1000), self.root.winfo_width() - gap*2))
        height = max(px(470), min(px(650), self.root.winfo_height() - gap*2))
        manual.geometry(f'{width}x{height}+{self.root.winfo_rootx()+gap}+{self.root.winfo_rooty()+gap}')
        manual.minsize(px(545), px(444))
        manual.protocol('WM_DELETE_WINDOW', self.close_manual)

        def clear_reference(event):
            if event.widget is manual:
                self.manual_window = self.guide_text = self.manual_select = None

        manual.bind('<Destroy>', clear_reference)
        manual.bind('<Escape>', lambda _event: self.close_manual())
        frame = ttk.Frame(manual, style='UI.TFrame', padding=gap)
        frame.pack(fill='both', expand=True)
        banner = ttk.Frame(frame, style='Aurora.TFrame', padding=(px(10), px(6)))
        banner.pack(fill='x', pady=(0, px(6)))
        ttk.Label(banner, text='ALTools Ad Blocker 사용설명서',
                  background='#B5E1F8', foreground='#14213E',
                  font=('Malgun Gothic', 14, 'bold')).pack(side='left')
        ttk.Label(banner, text=f'v{VERSION}', style='AuroraMuted.TLabel').pack(side='right')
        bar = ttk.Frame(frame, style='UI.TFrame')
        bar.pack(side='bottom', fill='x', pady=(px(5), 0))
        before = self.button(bar, text='이전', style='Link.TButton')
        before.pack(side='left')
        after = self.button(bar, text='다음', style='Update.TButton')
        after.pack(side='left', padx=px(5))
        page_number = ttk.Label(bar, style='Muted.TLabel')
        page_number.pack(side='left', padx=px(4))
        self.button(bar, text='닫기', command=self.close_manual, style='Exit.TButton').pack(side='right')
        nav = ttk.Frame(frame, style='Sidebar.TFrame', padding=px(5))
        nav.pack(side='left', fill='y', padx=(0, px(7)))
        ttk.Label(nav, text='목차 · 기능별 사용법', style='SidebarMuted.TLabel',
                  font=('Malgun Gothic', 10, 'bold')).pack(anchor='w', pady=(0, px(3)))
        topic_buttons = []
        for number, (topic_title, _) in enumerate(topics):
            short_title = '제거 방법 및 주의사항' if number == len(topics)-1 else topic_title
            topic_button = self.button(nav, text=f'{number+1}. {short_title}',
                                       command=lambda i=number: select(i), style='Nav.TButton')
            topic_button.pack(fill='x', pady=(0, px(2)))
            topic_buttons.append(topic_button)
        content = ttk.Frame(frame, style='UI.TFrame')
        content.pack(side='left', fill='both', expand=True)
        links = ttk.Frame(content, style='UI.TFrame')
        links.pack(side='bottom', fill='x')
        blog_button = self.button(links, text='제작자 블로그 · 사용법·일반 문의',
                                 command=self.open_blog, style='Blog.TButton')
        blog_button.grid(row=0, column=0, sticky='w', padx=(0, px(4)), pady=(px(4), 0))
        technical = self.button(links, text='GitHub Issues · 기술 신고',
                               command=self.open_issues, style='GitHub.TButton')

        def place_technical(width):
            if technical.winfo_manager():
                wide = width >= blog_button.winfo_reqwidth() + technical.winfo_reqwidth() + px(5)
                technical.grid(row=0 if wide else 1, column=1 if wide else 0,
                               sticky='w', pady=(px(4), 0))

        links.bind('<Configure>', lambda event: place_technical(event.width))
        text = tk.Text(content, wrap='word', bg='#FAFBFF', fg='#14213E', width=1, relief='flat',
                       font=('Malgun Gothic', 10), padx=px(10), pady=px(8))
        self.guide_text = text
        scroll = ttk.Scrollbar(content, command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        text.pack(side='left', fill='both', expand=True)
        text.tag_configure('heading', font=('Malgun Gothic', 14, 'bold'), foreground='#302172',
                           background='#E8E5FA', spacing1=px(5), spacing3=px(6))
        text.tag_configure('step', lmargin1=px(6), lmargin2=px(6), rmargin=px(6),
                           spacing1=px(4), spacing3=px(3), background='#F1EEFD')
        text.tag_configure('callout', font=('Malgun Gothic', 10, 'bold'), foreground='#302172',
                           spacing1=px(4))
        text.tag_configure('safety', foreground='#b00020', background='#fff2f3',
                           font=('Malgun Gothic', 10, 'bold'))

        def select(number):
            title, body = topics[number]
            for i, button in enumerate(topic_buttons):
                button.configure(style='NavSelected.TButton' if i == number else 'Nav.TButton')
            text.configure(state='normal')
            text.delete('1.0','end')
            text.insert('end', f'{number+1}. {title}\n', 'heading')
            for line in body.splitlines():
                tag = 'step' if re.match(r'^[1-9]\. ', line) else (
                    'callout' if line.startswith('작성 예시') else '')
                text.insert('end', line+'\n', tag)
            text.insert('end', '\n')
            text.insert('end', SAFETY_NOTICE, 'safety')
            text.configure(state='disabled')
            text.yview_moveto(0)
            page_number.configure(text=f'{number+1} / {len(topics)}')
            before.configure(state='normal' if number else 'disabled',
                             command=lambda: select(number-1))
            after.configure(state='normal' if number+1 < len(topics) else 'disabled',
                            command=lambda: select(number+1))
            if number == 4:
                technical.grid(row=1, column=0, sticky='w', pady=(px(4), 0))
                place_technical(links.winfo_width())
            else:
                technical.grid_remove()

        self.manual_select = select
        select(0 if topic is None else topic)

    def close_manual(self):
        if self.manual_window is not None:
            self.manual_window.destroy()

    def open_report_guide(self):
        self.open_manual(4)

    def build_information(self, page, ttk, version, author, file_version, build_status):
        px = lambda n: round(n*self.scale)
        content = self.scroll_page(page)
        self.faq_canvas = content.master
        self.about_text = (f'ALTools Ad Blocker {version} · {build_status}  |  제작자 {author}\n'
                           f'빌드 {".".join(map(str,file_version))} · JYrun 무료 배포 라이선스 1.0')
        overview = ttk.Frame(content, style='UI.TFrame')
        overview.pack(fill='x', pady=(0, px(5)))
        for i, (heading, description) in enumerate((
                ('프로그램 정보', self.about_text),
                ('이번 버전 주요 개선', '통합 대시보드 · 팝업 범인 찾기 · 60초 타임머신\n'
                                       '미지원 광고 신고 안내 · 차단 효과 리포트'))):
            card = ttk.Frame(overview, style=f'Stat{1+i}.TFrame', padding=px(8))
            card.grid(row=0, column=i, sticky='nsew', padx=(0, px(5) if i == 0 else 0))
            overview.columnconfigure(i, weight=1, uniform='info')
            ttk.Label(card, text=heading, style=f'StatTitle{1+i}.TLabel',
                      font=('Malgun Gothic', 11, 'bold')).pack(anchor='w')
            label = ttk.Label(card, text=description, width=1, style=f'StatTitle{1+i}.TLabel', justify='left')
            label.pack(fill='x', pady=(px(4), 0))
            label.bind('<Configure>', self.wrap_to_width)

        support = self.page_card(content, '공식 링크 및 지원')
        cards = ttk.Frame(support, style='Card.TFrame')
        cards.pack(fill='x', pady=(px(4), 0))
        for i, (heading, description, links, theme) in enumerate((
                ('제작자 블로그', '사용법 · 일반 문의',
                 (('블로그 방문', self.open_blog, 'Blog.TButton'),), 0),
                ('공식 GitHub', '소스코드 · 배포 · 라이선스',
                 (('공식 저장소', self.open_repository, 'GitHub.TButton'),
                  ('공식 배포 ZIP', self.open_release_notes, 'GitHub.TButton'),
                  ('라이선스 원문', self.open_license, 'GitHub.TButton')), 1),
                ('미지원 광고 신고', '오탐 · 기술 신고',
                 (('신고 방법 보기', self.open_report_guide, 'Link.TButton'),
                  ('공식 GitHub Issues', self.open_issues, 'GitHub.TButton')), 2))):
            card = ttk.Frame(cards, style=f'Stat{theme}.TFrame', padding=px(5))
            card.grid(row=0, column=i, sticky='nsew', padx=(0, px(4) if i < 2 else 0))
            cards.columnconfigure(i, weight=1, uniform='support')
            ttk.Label(card, text=heading, style=f'StatTitle{theme}.TLabel',
                      font=('Malgun Gothic', 9, 'bold')).pack(anchor='w')
            label = ttk.Label(card, text=description, width=1, style=f'StatTitle{theme}.TLabel', justify='left')
            label.pack(fill='x', pady=(0, px(3)))
            label.bind('<Configure>', self.wrap_to_width)
            for title, command, role in links:
                self.button(card, text=title, command=command, style=role).pack(fill='x', pady=(0, px(2)))
        faq_card = self.page_card(content, '자주 묻는 질문 (10개)')
        faq = ttk.Frame(faq_card, style='Card.TFrame')
        faq.pack(fill='x', pady=(px(4), 0))
        items = (
            ('이 프로그램은 무엇인가요?', '알약·알툴즈의 확인된 우측 하단 팝업에 정상 닫기를 요청하는 무료 유틸리티입니다. 범인 찾기·60초 타임머신은 모든 창의 소유 프로그램을 확인하는 범용 읽기 전용 도구입니다.'),
            ('별도 설치가 필요한가요?', '공식 ZIP을 풀고 EXE를 실행하세요. Windows x64용이며 Python 설치는 필요하지 않습니다. 자동 업데이트 시에는 LocalAppData\\ALTools_Ad_Blocker_New\\updates 아래에 분리 설치됩니다.'),
            ('광고가 계속 표시되는 이유는 무엇인가요?', '백그라운드 실행 및 전체·개별 설정을 확인하세요. 확인된 규칙에 맞지 않는 창이나 보호 창(본체·설정·보안 경고), 미지원 프로그램(카카오톡 등)은 자동으로 닫히지 않습니다.'),
            ('알집·알PDF·알송의 실적은 왜 다를 수 있나요?', '알약·알씨·알캡처는 실제 종료 증거가 있고, 알집·알PDF·알송은 등록 제품이지만 실물 미검증(NO_SAMPLE)입니다. 로그 건수와 확인 상태를 구분해 표시합니다.'),
            ('범인 찾기와 타임머신은 언제 쓰나요?', '창이 떠 있으면 범인 찾기(3초 선택), 3초 안에 사라지면 60초 타임머신(백그라운드 실행 시 최근 60초·최대 128건 관측)을 사용하세요. 두 결과는 신원 확인용이며 자동 닫기를 하지 않습니다.'),
            ('차단 기록과 보관 누적 건수가 다른 이유는?', '차단 기록 목록은 최근 최대 100건만 표시하고, 보관 누적과 효과 리포트는 읽을 수 있는 로그 전체의 창 종료 확인 건수를 집계합니다.'),
            ('미지원 광고는 어떻게 신고하나요?', '선택한 창의 신고 미리보기에서 개인정보 가림([가림]/제외됨)을 확인하고 복사한 뒤 GitHub Issues에 직접 제출하세요. 신고만으로 자동 차단되지 않으며, 일반 문의는 블로그를 이용하세요.'),
            ('자동 업데이트와 동명 시작 항목은 어떻게 동작하나요?', '자동 확인은 설치 승인이 아니며 사용자 동의 후 다운로드(취소 가능)·분리 설치·자동시작 경로 전환을 수행합니다. 동명 시작 항목이 다른 경로를 가리키면 기존 항목을 보존합니다.'),
            ('프로그램을 완전히 종료하려면?', '트레이의 프로그램 종료 또는 실행 설정의 백그라운드 종료를 사용하세요. 백그라운드 실행 중 관리창의 X나 최소화는 창을 트레이로 숨깁니다.'),
            ('프로그램을 제거하려면?', '실행 설정에서 자동시작 해제와 백그라운드 종료를 진행한 뒤 관리창도 닫고 작업 관리자에서 종료를 확인한 다음 차단기 폴더만 삭제하세요.'),
        )
        self.faq_answers = []
        self.faq_buttons = []

        def toggle(button, answer, question):
            expanded = bool(answer.winfo_manager())
            if expanded:
                answer.pack_forget()
            else:
                answer.pack(fill='x', padx=px(6), pady=px(4))
            button.configure(text=f'{"▸" if expanded else "▾"}  {question}',
                             style='Nav.TButton' if expanded else 'NavSelected.TButton')

        rows = []
        for question, detail in items:
            row = ttk.Frame(faq, style='Card.TFrame')
            rows.append(row)
            button = self.button(row, text=f'▸  {question}', style='Nav.TButton')
            button.pack(fill='x')
            answer = ttk.Label(row, text=detail, width=1, style='CardTitle.TLabel', justify='left')
            answer.bind('<Configure>', self.wrap_to_width)
            button.configure(command=lambda b=button, a=answer, q=question: toggle(b,a,q))
            self.faq_buttons.append(button)
            self.faq_answers.append(answer)

        def arrange_faq(width):
            columns = 2 if width >= px(900) else 1
            for i, row in enumerate(rows):
                row.grid(row=i%5 if columns == 2 else i, column=i//5 if columns == 2 else 0,
                         sticky='new', padx=(0, px(4)), pady=(0, px(3)))
            faq.columnconfigure(0, weight=1, uniform='faq')
            faq.columnconfigure(1, weight=1 if columns == 2 else 0, uniform='faq' if columns == 2 else '')

        faq.bind('<Configure>', lambda event: arrange_faq(event.width))
        arrange_faq(1)

    def open_official(self, url):
        import webbrowser
        try:
            if webbrowser.open(url):
                return True
        except (webbrowser.Error, OSError):
            pass
        self.dialog.showerror('페이지 열기 실패', '기본 웹브라우저를 열 수 없습니다.\n'+url, parent=self.root)
        return False

    def open_repository(self):
        from ALTools_Ad_Blocker import UPDATE_REPO
        return self.open_official(f'https://github.com/{UPDATE_REPO}')

    def open_release_notes(self):
        from ALTools_Ad_Blocker import UPDATE_REPO
        return self.open_official(f'https://github.com/{UPDATE_REPO}/releases/latest')

    def open_issues(self):
        from ALTools_Ad_Blocker import UPDATE_REPO
        return self.open_official(f'https://github.com/{UPDATE_REPO}/issues')

    def open_license(self):
        from ALTools_Ad_Blocker import UPDATE_REPO
        return self.open_official(f'https://github.com/{UPDATE_REPO}/blob/main/LICENSE')

    def guide(self):
        self.notebook.select(self.help_page)
        self.open_manual(8)

    def open_blog(self, event=None):
        from app_info import BLOG
        return self.open_official(BLOG)


def open_management(parent=None, services=None):
    import tkinter as tk
    previous = None
    session = None
    root = None
    if parent is None:
        from management_session import ManagementSession
        session=ManagementSession()
        try:
            if not session.acquire():return None
        except Exception:
            session.close();raise
        # This UI thread only; never changes the user's Windows DPI settings.
        try:
            import ctypes
            from ctypes import wintypes
            dpi = ctypes.WinDLL('user32').SetThreadDpiAwarenessContext
            dpi.argtypes, dpi.restype = [wintypes.HANDLE], wintypes.HANDLE
            previous = dpi(-4)  # PER_MONITOR_AWARE_V2 where supported
        except (AttributeError, OSError):
            pass
    try:
        root = tk.Toplevel(parent) if parent is not None else tk.Tk()
        window = ManagementWindow(root, services, session)
        if parent is None:
            root.mainloop()
    finally:
        if root is not None and parent is None:
            try:root.destroy()
            except tk.TclError:pass
        if session is not None:session.close()
        if previous:
            dpi(previous)
    return window
