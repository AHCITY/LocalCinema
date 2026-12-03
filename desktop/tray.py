"""Windows framework tray and single-instance support; no extra runtime library."""
import hashlib
import threading


class SingleInstance:
    def __init__(self, home):
        import clr
        from System.Threading import Mutex, EventWaitHandle, EventResetMode, AbandonedMutexException
        name = 'Local\\LocalCinema.Server.' + hashlib.sha256(str(home.resolve()).casefold().encode()).hexdigest()[:20]
        self.mutex = Mutex(False, name)
        self.wake = EventWaitHandle(False, EventResetMode.AutoReset, name + '.Wake')
        try:
            self.acquired = self.mutex.WaitOne(0)
        except AbandonedMutexException:
            self.acquired = True
        if not self.acquired:
            self.wake.Set()
    def close(self):
        if self.acquired:
            self.mutex.ReleaseMutex()
        self.wake.Dispose()
        self.mutex.Dispose()


class ServerTray:
    def __init__(self, window, manager, instance, open_library):
        self.window, self.manager, self.instance = window, manager, instance
        self.open_library = open_library
        self.icon = None
        self.quitting = False
        self.busy = threading.Lock()
        self.ended = threading.Event()
        window.events.loaded += self.install
    def ui(self, function):
        from System import Action
        form = self.window.native
        if form and not form.IsDisposed:
            form.BeginInvoke(Action(function))
    def show(self):
        def restore():
            from System.Windows.Forms import FormWindowState
            form = self.window.native
            form.Show()
            if form.WindowState == FormWindowState.Minimized:
                form.WindowState = FormWindowState.Normal
            form.Activate()
        self.ui(restore)
    def install(self):
        if self.icon:
            return
        from System import Action
        from System.Drawing import Color, Icon
        from System.Windows.Forms import NotifyIcon, ContextMenuStrip, ToolStripMenuItem
        def setup():
            if self.icon:
                return
            self.icon = NotifyIcon()
            self.icon.Icon = self.window.native.Icon
            menu = ContextMenuStrip()
            menu.BackColor = Color.FromArgb(28,29,34)
            menu.ForeColor = Color.White
            for label, callback in [('Open Server', self.show), ('Open Library', lambda: threading.Thread(target=self.open_library,daemon=True).start()), ('Start server', self.toggle), ('Exit', self.exit)]:
                item = ToolStripMenuItem(label)
                item.Click += lambda sender, args, call=callback: call()
                menu.Items.Add(item)
                if label == 'Start server':
                    self.toggle_item = item
            self.icon.ContextMenuStrip = menu
            self.icon.DoubleClick += lambda sender,args: self.show()
            self.icon.Visible = True
            # Dispose on the native UI thread before the WinForms loop exits.
            self.window.native.FormClosed += lambda sender,args: self.cleanup()
            self.update()
        self.window.native.Invoke(Action(setup))
        def wake():
            while not self.ended.is_set():
                try:
                    if self.instance.wake.WaitOne(1000):
                        self.show()
                except Exception:
                    break  # The named event was disposed during shutdown.
                self.update()
        self.wake_thread = threading.Thread(target=wake, daemon=True)
        self.wake_thread.start()
    def update(self):
        if self.icon:
            def state():
                if not self.icon:
                    return
                self.icon.Text = 'LocalCinema Server — ' + ('Running' if self.manager.running else 'Stopped')
                self.toggle_item.Text = 'Stop server' if self.manager.running else 'Start server'
                self.toggle_item.Enabled = not self.busy.locked()
            self.ui(state)
    def toggle(self):
        if not self.busy.acquire(False):
            return
        def run():
            try:
                self.manager.stop() if self.manager.running else self.manager.start()
            except (OSError, ValueError) as error:
                self.manager.error = str(error)
                self.show()
            finally:
                self.busy.release()
                self.update()
        threading.Thread(target=run, daemon=True).start()
    def closing(self):
        import ctypes
        if self.quitting or ctypes.windll.user32.GetSystemMetrics(0x2000):
            return True
        if not self.icon:
            return True
        def hide():
            self.window.native.Hide()
            if not self.manager.config.get('trayNoticeShown'):
                self.icon.BalloonTipTitle = 'LocalCinema Server'
                self.icon.BalloonTipText = 'Still running in the background. Manage or exit LocalCinema Server from the system tray.'
                self.icon.ShowBalloonTip(5000)
                with self.manager.lock:
                    self.manager.config['trayNoticeShown'] = True
                    from connection import atomic_json
                    try:
                        atomic_json(self.manager.config_path, self.manager.config)
                    except OSError:
                        pass
        self.ui(hide)
        return False
    def exit(self):
        if self.quitting:
            return
        self.quitting = True
        def stop():
            self.manager.close()
            import webview
            for owned_window in list(webview.windows):
                owned_window.destroy()
        threading.Thread(target=stop, daemon=True).start()
    def cleanup(self):
        self.ended.set()
        self.instance.wake.Set()
        worker = getattr(self, 'wake_thread', None)
        if worker and worker is not threading.current_thread():
            worker.join(timeout=2)
        if self.icon:
            self.icon.Visible = False
            self.icon.Dispose()
            self.icon = None
