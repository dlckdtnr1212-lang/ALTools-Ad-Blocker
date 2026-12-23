"""Management-only UI. Opening it never starts monitoring or registers startup."""
import queue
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


class ManagementWindow:
    def __init__(self, root, services=None, session=None):
        import tkinter as tk
        from tkinter import ttk, messagebox
        from app_info import APP_NAME, VERSION, FILE_VERSION, BUILD_STATUS, AUTHOR, BLOG, BLOG_NAME, GITHUB, USER_GUIDE, SAFETY_NOTICE, APP_DESCRIPTION
        self.root, self.services, self.dialog = root, services or ManagementServices(), messagebox
        self.session = session
        self.next_live_check = 0
        self.messages, self.busy, self.records = queue.Queue(), False, {}
        self.scale = max(1.0, float(root.tk.call('tk', 'scaling')) / (96 / 72))
        px = lambda value: round(value * self.scale)
        self.root.title('ALTools 광고 차단기 — 관리 및 차단 기록')
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        self.root.geometry(f'{min(px(970), screen_w-56)}x{min(px(760), screen_h-100)}+20+20')
        self.root.minsize(min(px(660), screen_w-56), min(px(660), screen_h-100))
        self.root.configure(background='#f3f6fb')
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.root.bind('<Unmap>', self.minimized, add='+')
        from system_tray import ICON_PATH
        self.root.iconbitmap(default=str(ICON_PATH))
        self.root.iconbitmap(str(ICON_PATH))  # Apply to this existing window too.
        style = ttk.Style(root)
        # clam is bundled with Tk and supports consistent colors on Windows.
        style.theme_use('clam')
        style.configure('UI.TFrame', background='#f3f6fb')
        style.configure('Card.TFrame', background='white')
        style.configure('Card.TCheckbutton', background='white', foreground='#24344d',
                        font=('Malgun Gothic', 9))
        style.configure('Safety.TFrame', background='#fff2f3')
        style.configure('Safety.TLabel', background='#fff2f3', foreground='#b00020',
                        font=('Malgun Gothic', 9, 'bold'))
        style.configure('UI.TLabel', background='#f3f6fb', foreground='#24344d', font=('Malgun Gothic', 10))
        style.configure('Muted.TLabel', background='#f3f6fb', foreground='#61718a', font=('Malgun Gothic', 9))
        for name, color in (('Running','#157052'),('Stopped','#61718a'),('Unknown','#94620b')):
            style.configure(name+'.TLabel',background='white',foreground=color,font=('Malgun Gothic',10))
        style.configure('CardTitle.TLabel', background='white', foreground='#64748b', font=('Malgun Gothic', 9))
        style.configure('CardValue.TLabel', background='white', foreground='#153a65', font=('Malgun Gothic', 11, 'bold'))
        style.configure('UI.TButton', font=('Malgun Gothic', 9), padding=(px(9), px(4)), background='#e5edf9', foreground='#23456b', borderwidth=0)
        style.map('UI.TButton',background=[('active','#d6e5fa')])
        style.configure('UI.Treeview', font=('Malgun Gothic', 10), rowheight=px(25), background='white', fieldbackground='white', borderwidth=0)
        style.configure('UI.Treeview.Heading', font=('Malgun Gothic', 9, 'bold'), padding=(px(8), px(8)), background='#e9eff8', foreground='#334155', relief='flat')
        style.map('UI.Treeview', background=[('selected', '#dceaff')], foreground=[('selected', '#153a65')])
        style.configure('UI.TNotebook', background='#f3f6fb', borderwidth=0)
        style.configure('UI.TNotebook.Tab', font=('Malgun Gothic', 10), padding=(px(12), px(5)), background='#e9eff8')
        style.map('UI.TNotebook.Tab',background=[('selected','white')],foreground=[('selected','#153a65')])
        panel = ttk.Frame(root, padding=px(12), style='UI.TFrame')
        panel.pack(fill='both', expand=True)
        heading = ttk.Frame(panel, style='UI.TFrame')
        heading.pack(fill='x', pady=(0, px(6)))
        ttk.Label(heading, text=APP_NAME, style='UI.TLabel',
                  font=('Malgun Gothic', 17, 'bold')).pack(side='left')
        ttk.Label(heading, text=f'{VERSION} · {AUTHOR}', style='Muted.TLabel').pack(side='right')

        warning = ttk.Frame(panel, padding=(px(10), px(6)), style='Safety.TFrame')
        warning.pack(fill='x', pady=(0, px(8)))
        self.safety_label = ttk.Label(warning, text=SAFETY_NOTICE, style='Safety.TLabel',
                                      wraplength=px(900), justify='left')
        self.safety_label.pack(fill='x')
        self.safety_label.bind('<Configure>', lambda e: e.widget.configure(wraplength=max(1, e.width - 4)))

        controls = ttk.Frame(panel, padding=(px(10), px(6)), style='Card.TFrame')
        controls.pack(fill='x', pady=(0, px(8)))
        controls.columnconfigure(0, weight=1)
        self.live_status = tk.StringVar(value='백그라운드 상태 확인 중…')
        self.live_label = ttk.Label(controls, textvariable=self.live_status, style='Unknown.TLabel')
        self.live_label.grid(row=0, column=0, sticky='w')
        self.blocking_status = tk.StringVar(value='광고 차단 상태 확인 중…')
        ttk.Label(controls, textvariable=self.blocking_status, style='CardTitle.TLabel').grid(
            row=1, column=0, sticky='w')
        self.blocking_button = ttk.Button(controls, text='광고 차단 상태 확인 중',
                                          command=self.toggle_blocking, style='UI.TButton')
        self.blocking_button.grid(row=0, column=1, rowspan=2, sticky='e')
        self.blocking_desired = None
        ttk.Label(controls, text='전체 차단이 꺼져도 제품별 선택은 유지됩니다.',
                  style='CardTitle.TLabel').grid(row=2, column=0, columnspan=2, sticky='w', pady=(px(4), 0))

        from blocker_state import PRODUCTS
        from blocker_history import PRODUCT_UNIDENTIFIED
        product_row = ttk.Frame(controls, style='Card.TFrame')
        product_row.grid(row=3, column=0, columnspan=2, sticky='ew', pady=(px(2), px(5)))
        self.product_vars = {}
        self.product_buttons = {}
        for index, (product, label) in enumerate(PRODUCTS.items()):
            variable = tk.BooleanVar(root)
            button = ttk.Checkbutton(product_row, text=label, variable=variable, style='Card.TCheckbutton',
                                     command=lambda key=product: self.toggle_product(key))
            button.state(['disabled'])
            product_row.columnconfigure(index, weight=1, uniform='products')
            button.grid(row=0, column=index, sticky='w')
            self.product_vars[product] = variable
            self.product_buttons[product] = button
        self.product_status = tk.StringVar(root)

        update_row = ttk.Frame(controls, style='Card.TFrame')
        update_row.grid(row=4, column=0, columnspan=2, sticky='ew')
        self.update_cancel = threading.Event()
        self.update_auto = tk.BooleanVar(value=self.auto_update_enabled())
        self.update_button = ttk.Button(update_row, text='업데이트 확인',
                                        command=self.check_update, style='UI.TButton')
        self.update_button.pack(side='left')
        self.auto_button = ttk.Checkbutton(update_row, text='관리 화면을 열 때 자동 확인',
                                           variable=self.update_auto, command=self.save_auto_update,
                                           style='Card.TCheckbutton')
        self.auto_button.pack(side='left', padx=px(8))
        self.cancel_button = ttk.Button(update_row, text='다운로드 취소',
                                        command=self.update_cancel.set, state='disabled', style='UI.TButton')
        self.cancel_button.pack(side='left')

        self.status, self.count, self.notice = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.startup_value = tk.StringVar(value='확인 중…')
        self.last_value, self.total_value = tk.StringVar(value='확인 중…'), tk.StringVar(value='확인 중…')
        self.today_value = tk.StringVar(value='확인 중…')
        cards = ttk.Frame(panel, style='UI.TFrame')
        cards.pack(fill='x', pady=(0, px(8)))
        for i, (title, variable) in enumerate((
                ('오늘 제거', self.today_value), ('누적 제거 · 보관 로그', self.total_value),
                ('최근 제거 시각', self.last_value), ('Windows 자동시작', self.startup_value))):
            card = ttk.Frame(cards, padding=(px(8), px(5)), style='Card.TFrame')
            card.grid(row=0, column=i, sticky='nsew', padx=(0 if i == 0 else px(6), 0))
            cards.columnconfigure(i, weight=1, uniform='cards')
            ttk.Label(card, text=title, style='CardTitle.TLabel').pack(anchor='w')
            label = ttk.Label(card, textvariable=variable, style='CardValue.TLabel')
            label.pack(fill='x')
            label.bind('<Configure>', lambda e: e.widget.configure(wraplength=max(1, e.width - 4)))

        self.notice_label = ttk.Label(panel, textvariable=self.notice, style='Muted.TLabel')
        self.notice_label.pack(fill='x', pady=(0, px(4)))
        self.notice_label.bind('<Configure>', lambda e: e.widget.configure(wraplength=max(1, e.width - 4)))
        self.notebook = ttk.Notebook(panel, style='UI.TNotebook')
        self.notebook.pack(fill='both', expand=True)
        self.dashboard = ttk.Frame(self.notebook, padding=px(8), style='UI.TFrame')
        product_page = ttk.Frame(self.notebook, padding=px(8), style='UI.TFrame')
        run_page = ttk.Frame(self.notebook, padding=px(8), style='UI.TFrame')
        self.help_page = ttk.Frame(self.notebook, padding=px(8), style='UI.TFrame')
        self.notebook.add(self.dashboard, text='상태 및 기록')
        self.notebook.add(product_page, text='제품별 차단 · 통계')
        self.notebook.add(run_page, text='실행 정보')
        self.notebook.add(self.help_page, text='사용설명서 · 정보')

        self.product_stats = ttk.Treeview(product_page, columns=('product', 'today', 'total'),
                                           show='headings', style='UI.Treeview', height=7)
        for column, title in (('product', '제품'), ('today', '오늘'), ('total', '누적 · 보관 로그')):
            self.product_stats.heading(column, text=title)
            self.product_stats.column(column, width=px(140), anchor='center')
        for key, name in (*PRODUCTS.items(), (PRODUCT_UNIDENTIFIED, '제품 미확인')):
            self.product_stats.insert('', 'end', iid=key, values=(name, '—', '—'))
        stats_scroll = ttk.Scrollbar(product_page, command=self.product_stats.yview)
        self.product_stats.configure(yscrollcommand=stats_scroll.set)
        stats_hint = ttk.Label(product_page, textvariable=self.count, style='Muted.TLabel')
        stats_hint.pack(side='bottom', fill='x', pady=(px(4), 0))
        ttk.Label(product_page, textvariable=self.product_status, style='Muted.TLabel').pack(side='bottom', fill='x')
        stats_scroll.pack(side='right', fill='y')
        self.product_stats.pack(side='left', fill='both', expand=True)

        self.path_label = ttk.Label(run_page, textvariable=self.status, style='UI.TLabel', justify='left')
        self.path_label.pack(fill='x')
        self.path_label.bind('<Configure>', lambda e: e.widget.configure(wraplength=max(1, e.width - 4)))
        self.buttons = [self.blocking_button, *self.product_buttons.values(), self.update_button, self.auto_button]
        row = ttk.Frame(self.dashboard, style='UI.TFrame')
        row.pack(fill='x', pady=(0, px(4)))
        for i, (title, action) in enumerate((
                ('상태·기록 새로고침', self.refresh), ('자동시작 해제', self.disable),
                ('백그라운드 종료', self.stop), ('프로그램 제거 안내', self.guide))):
            button = ttk.Button(row, text=title, command=action, style='UI.TButton')
            button.grid(row=0, column=i, sticky='ew', padx=(0 if i == 0 else px(5), 0))
            row.columnconfigure(i, weight=1, uniform='actions')
            self.buttons.append(button)

        ttk.Label(self.dashboard, text='최근 제거 기록 · 최대 100건',
                  style='UI.TLabel', font=('Malgun Gothic', 10, 'bold')).pack(anchor='w')
        ttk.Label(self.dashboard, text='읽을 수 있는 보관 로그 3개의 종료 확인 기준',
                  style='Muted.TLabel').pack(anchor='w', pady=(0, px(4)))
        table = ttk.Frame(self.dashboard, style='Card.TFrame')
        detail_frame = ttk.Frame(self.dashboard, style='UI.TFrame')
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
        guide_frame=ttk.Frame(self.help_page,style='UI.TFrame');guide_frame.pack(fill='both',expand=True)
        self.guide_text=tk.Text(guide_frame,wrap='word',font=('Malgun Gothic',10),relief='flat',background='white',foreground='#334155',padx=px(16),pady=px(12))
        help_scroll=ttk.Scrollbar(guide_frame,command=self.guide_text.yview);self.guide_text.configure(yscrollcommand=help_scroll.set)
        self.guide_text.pack(side='left',fill='both',expand=True);help_scroll.pack(side='right',fill='y')
        self.guide_text.tag_configure('safety', foreground='#b00020',
                                      font=('Malgun Gothic', 10, 'bold'))
        self.guide_text.insert('1.0', USER_GUIDE + '\n\n')
        self.guide_text.insert('end', SAFETY_NOTICE, 'safety')
        self.guide_text.configure(state='disabled')
        # Reserve footer height before allocating the scrollable guide so links
        # remain reachable on a smaller screen.
        info=ttk.Frame(self.help_page,style='UI.TFrame');info.pack(side='bottom',before=guide_frame,fill='x',pady=(px(14),0))
        self.about_text=f'{APP_DESCRIPTION.splitlines()[0]}\n{APP_NAME} {VERSION} · 빌드 {".".join(map(str,FILE_VERSION))} · {BUILD_STATUS}\nDeveloped by {AUTHOR}\n제작자: {AUTHOR}'
        about=ttk.Label(info,text=self.about_text,style='UI.TLabel',wraplength=px(900))
        about.pack(anchor='w',fill='x')
        about.bind('<Configure>',lambda e:e.widget.configure(wraplength=max(100,e.width-4)))
        links=ttk.Frame(info,style='UI.TFrame');links.pack(fill='x',pady=(px(7),0))
        import webbrowser
        ttk.Label(links,text='제작자 블로그: ',style='UI.TLabel').pack(side='left')
        self.blog_link=tk.Label(links,text=BLOG_NAME,cursor='hand2',takefocus=True,
            foreground='#2563eb',background='#f3f6fb',font=('Malgun Gothic',10,'underline'))
        self.blog_link.pack(side='left',padx=(0,px(16)))
        self.blog_link.bind('<Button-1>',self.open_blog)
        self.blog_link.bind('<Return>',self.open_blog)
        self.blog_link.bind('<space>',self.open_blog)
        ttk.Button(links,text='GitHub',command=lambda:webbrowser.open(GITHUB),style='UI.TButton').pack(side='left')
        footer=ttk.Label(panel,text='백그라운드 실행 중 X·최소화는 트레이로 숨김 · 완전 종료는 관리 버튼 또는 트레이의 프로그램 종료',style='Muted.TLabel',wraplength=px(900))
        footer.pack(side='bottom',before=self.notebook,fill='x',pady=(px(6),0))
        footer.bind('<Configure>',lambda e:e.widget.configure(wraplength=max(100,e.width-4)))
        self.poll_id=root.after(50,self.poll)
        root.bind('<Destroy>',self.destroyed,add='+')
        self.refresh()
        if self.update_auto.get() and self.session is not None:
            self.root.after(500, lambda: self.check_update(automatic=True))

    def close(self):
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
            text='백그라운드 프로그램의 실행 상태를 확인할 수 없습니다.';style='Unknown'
        elif running:
            text='백그라운드 프로그램 실행 중';style='Running'
        else:
            text='백그라운드 프로그램이 종료되어 있습니다.';style='Stopped'
        self.live_status.set(text);self.live_label.configure(style=style+'.TLabel')

    def set_detail(self, text):
        self.detail.configure(state='normal'); self.detail.delete('1.0','end')
        self.detail.insert('1.0',text); self.detail.configure(state='disabled')

    def set_blocking_state(self, value=None, error=None):
        from blocker_state import PRODUCTS, describe
        self.blocking_desired=value.get('desired') if isinstance(value,dict) else None
        self.blocking_status.set(describe(value) if isinstance(value,dict) else '차단 상태 확인 실패: '+str(error or '미확인'))
        self.blocking_button.configure(text='광고 차단 해제' if self.blocking_desired else '광고 차단 활성화',
            state='normal' if self.blocking_desired is not None and not self.busy else 'disabled')
        products = value.get('products', {}) if isinstance(value, dict) else {}
        for product, button in self.product_buttons.items():
            enabled = products.get(product)
            if type(enabled) is bool and not self.busy:
                self.product_vars[product].set(enabled)
                state = 'ON' if enabled else 'OFF'
                button.configure(text=f'{PRODUCTS[product]} · {state}')
                button.state(['!disabled'])
            else:
                button.state(['disabled'])

    def toggle_product(self, product):
        enabled = self.product_vars[product].get()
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
        if event.widget == self.root and self.poll_id:
            self.root.after_cancel(self.poll_id)
            self.poll_id = None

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
                return '' if automatic else '현재 정식 버전이 최신입니다.'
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

    def render(self, data, message=''):
        startup = data.get('startup', {})
        self.startup_value.set(data.get('startup_error') or startup.get('label', '미확인'))
        self.set_live_state(data.get('running'),data.get('running_error'))
        self.set_blocking_state(data.get('blocking'),data.get('blocking_error'))
        paths = '\n'.join(e['target'] for e in startup.get('entries', []))
        from app_info import application_target
        current = str(application_target())
        info=data.get('monitor_info',{})
        monitor_path=info.get('path') if info.get('status')=='AVAILABLE' and data.get('running') is True else None
        path_notice=startup_path_notice(startup.get('entries',[]),current) if not data.get('startup_error') else ''
        self.status.set('등록된 실제 자동시작 경로: ' + (data.get('startup_error') or paths or '등록된 경로 없음')
                        + '\n현재 관리 프로그램: ' + current
                        + '\n현재 백그라운드 프로그램: ' + (monitor_path or ('실행 중인 백그라운드 프로그램 없음' if data.get('running') is False else '확인 불가'))
                        + ('\n'+path_notice if path_notice else ''))
        history = data['history']
        stats = history if 'by_product' in history else summarize(history['records'])
        self.today_value.set(f"{stats['today']:,}건")
        self.total_value.set(f"{history['total']:,}건")
        self.count.set(f"{history['scope']} · {history['total']:,}건"
                       + (' · 일부 로그 확인 불가' if history['errors'] else ''))
        for product in self.product_stats.get_children():
            self.product_stats.set(product, 'today', f"{stats['today_by_product'].get(product, 0):,}건")
            self.product_stats.set(product, 'total', f"{stats['by_product'].get(product, 0):,}건")
        self.last_value.set(history['records'][0].timestamp if history['records'] else '확인된 기록 없음')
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

    def guide(self):
        self.notebook.select(self.help_page)
        self.root.update_idletasks()
        index = self.guide_text.search('ALTools Ad Blocker 제거 방법', '1.0')
        self.guide_text.yview(index or '1.0')

    def open_blog(self, event=None):
        import webbrowser
        from app_info import BLOG
        try:
            if webbrowser.open(BLOG):return True
        except (webbrowser.Error,OSError):pass
        self.dialog.showerror('블로그 열기 실패','기본 웹브라우저를 열 수 없습니다.\n'+BLOG,parent=self.root)
        return False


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
