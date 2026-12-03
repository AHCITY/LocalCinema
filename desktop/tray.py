"""Windows framework tray and single-instance support; no extra runtime library."""
import hashlib
import threading


def style_menu(menu):
    from System.Drawing import Color, Pen, SolidBrush
    from System.Windows.Forms import Padding, SystemInformation, ToolStripProfessionalRenderer

    menu.ShowImageMargin = False
    menu.ShowCheckMargin = False
    menu.Padding = Padding(5)
    if SystemInformation.HighContrast:
        return

    menu.BackColor = Color.FromArgb(25, 26, 31)
    menu.ForeColor = Color.FromArgb(247, 244, 247)
    border = Color.FromArgb(63, 56, 64)
    selection = Color.FromArgb(91, 27, 45)
    renderer = ToolStripProfessionalRenderer()
    renderer.RoundedEdges = False

    def background(sender, event):
        event.Graphics.Clear(menu.BackColor)

    def outline(sender, event):
        size = event.ToolStrip.ClientSize
        pen = Pen(border)
        try:
            event.Graphics.DrawRectangle(pen, 0, 0, size.Width - 1, size.Height - 1)
        finally:
            pen.Dispose()

    def item_background(sender, event):
        item = event.Item
        brush = SolidBrush(selection if item.Selected and item.Enabled else menu.BackColor)
        try:
            event.Graphics.FillRectangle(brush, 0, 0, item.Width, item.Height)
        finally:
            brush.Dispose()

    def separator(sender, event):
        item = event.Item
        pen = Pen(border)
        try:
            event.Graphics.DrawLine(pen, 6, item.Height // 2, item.Width - 6, item.Height // 2)
        finally:
            pen.Dispose()

    renderer.RenderToolStripBackground += background
    renderer.RenderToolStripBorder += outline
    renderer.RenderMenuItemBackground += item_background
    renderer.RenderSeparator += separator
    menu.Renderer = renderer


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
        from System.Windows.Forms import (
            NotifyIcon, ContextMenuStrip, Padding, ToolStripLabel, ToolStripMenuItem, ToolStripSeparator,
        )
        def setup():
            if self.icon:
                return
            self.icon = NotifyIcon()
            self.icon.Icon = self.window.native.Icon
            menu = ContextMenuStrip()
            style_menu(menu)
            self.status_item = ToolStripLabel('Server stopped')
            self.status_item.Padding = Padding(8, 4, 8, 4)
            menu.Items.Add(self.status_item)
            menu.Items.Add(ToolStripSeparator())
            for label, callback in [
                ('Open server manager', self.show),
                ('Open library', self.open_from_tray),
                ('Start server', self.toggle),
                ('Exit LocalCinema', self.exit),
            ]:
                if label == 'Exit LocalCinema':
                    menu.Items.Add(ToolStripSeparator())
                item = ToolStripMenuItem(label)
                item.Padding = Padding(8, 4, 12, 4)
                item.Click += lambda sender, args, call=callback: call()
                menu.Items.Add(item)
                if label == 'Start server':
                    self.toggle_item = item
                elif label == 'Open library':
                    self.library_item = item
            menu.Opening += lambda sender, args: self.update_menu()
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
            self.ui(self.update_menu)

    def update_menu(self):
        if not self.icon:
            return
        running = self.manager.running
        stop_file = self.manager.stop_file
        ready = running and stop_file is not None and stop_file.with_suffix('.ready').is_file()
        status = 'Running' if ready else 'Starting' if running else 'Stopped'
        self.icon.Text = 'LocalCinema Server — ' + status
        self.status_item.Text = 'Server ' + status.lower()
        self.toggle_item.Text = 'Stop server' if running else 'Start server'
        self.toggle_item.Enabled = not self.busy.locked()
        self.library_item.Enabled = ready

    def open_from_tray(self):
        threading.Thread(target=self.open_library, daemon=True).start()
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
            menu = self.icon.ContextMenuStrip
            self.icon.Visible = False
            self.icon.Dispose()
            self.icon = None
            menu.Dispose()
