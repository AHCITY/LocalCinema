"""Ubuntu tray integration through installed GTK and Ayatana; no bundled service."""
import os
from pathlib import Path
import socket
import stat
import threading

class SingleInstance:
    def __init__(self,home):
        import fcntl
        self.path=Path(home)/'.server-control.sock'
        self.lock=(Path(home)/'.server-instance.lock').open('a')
        self.ended=threading.Event();self.listener=None;self.thread=None;self.restore=None
        try:
            fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.acquired=True
        except BlockingIOError:
            self.acquired=False
            try:
                with socket.socket(socket.AF_UNIX) as client:
                    client.settimeout(1);client.connect(str(self.path));client.sendall(b'open')
            except OSError:pass
            return
        if self.path.exists():
            info=self.path.lstat()
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid!=os.getuid():
                raise ValueError('The private server control path is unavailable.')
            self.path.unlink()
        self.listener=socket.socket(socket.AF_UNIX)
        self.listener.bind(str(self.path));os.chmod(self.path,0o600)
        self.listener.listen(2);self.listener.settimeout(.5)
        def listen():
            while not self.ended.is_set():
                try:
                    client,_=self.listener.accept()
                    with client:
                        client.settimeout(.5)
                        if client.recv(8)==b'open' and self.restore:self.restore()
                except (OSError,TimeoutError):pass
        self.thread=threading.Thread(target=listen,daemon=True);self.thread.start()
    def close(self):
        self.ended.set()
        if self.thread:self.thread.join(timeout=1)
        if self.listener:self.listener.close();self.path.unlink(missing_ok=True)
        self.lock.close()

class ServerTray:
    def __init__(self,window,manager,instance,open_library):
        from gi.repository import GLib
        self.window,self.manager,self.instance,self.open_library=window,manager,instance,open_library
        self.available=False;self.quitting=False;self.busy=threading.Lock();self.indicator=None;self.timer=None
        self.GLib=GLib;instance.restore=self.show
        window.events.loaded+=lambda:GLib.idle_add(self.install)
    def show(self):
        self.GLib.idle_add(lambda:(self.window.show(),False)[1])
    def install(self):
        if self.available:return False
        import gi
        from gi.repository import Gio,Gtk,GLib
        try:
            bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
            watcher=bus.call_sync('org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus','NameHasOwner',GLib.Variant('(s)',('org.kde.StatusNotifierWatcher',)),GLib.VariantType.new('(b)'),Gio.DBusCallFlags.NONE,1000,None).unpack()[0]
            if not watcher:return False  # Never hide an app without an accessible tray host.
            gi.require_version('AyatanaAppIndicator3','0.1')
            from gi.repository import AyatanaAppIndicator3 as Indicator
            icon=Path(__file__).parent/'assets/icon.png'
            icon=str(icon) if icon.exists() else 'localcinema'
            self.indicator=Indicator.Indicator.new('localcinema-server',icon,Indicator.IndicatorCategory.APPLICATION_STATUS)
            menu=Gtk.Menu()
            for label,callback in [('Open server manager',self.show),('Open library',lambda:threading.Thread(target=self.open_library,daemon=True).start()),('Start server',self.toggle),('Exit LocalCinema',self.exit)]:
                if label=='Exit LocalCinema':menu.append(Gtk.SeparatorMenuItem())
                item=Gtk.MenuItem.new_with_label(label);item.connect('activate',lambda _,call=callback:call());menu.append(item)
                if label=='Start server':self.toggle_item=item
            menu.show_all();self.indicator.set_menu(menu)
            self.indicator.set_status(Indicator.IndicatorStatus.ACTIVE)
            self.available=True;self.timer=GLib.timeout_add_seconds(2,self.update);self.update()
        except (ImportError,ValueError,GLib.Error):
            self.available=False
        return False
    def update(self):
        if self.quitting:return False
        self.toggle_item.set_label('Stop server' if self.manager.running else 'Start server')
        self.toggle_item.set_sensitive(not self.busy.locked())
        self.indicator.set_title('LocalCinema Server — '+('Running' if self.manager.running else 'Stopped'))
        return True
    def toggle(self):
        if not self.busy.acquire(False):return
        def run():
            try:self.manager.stop() if self.manager.running else self.manager.start()
            except (OSError,ValueError) as error:self.manager.error=str(error);self.show()
            finally:self.busy.release();self.GLib.idle_add(lambda:(self.update(),False)[1])
        threading.Thread(target=run,daemon=True).start()
    def closing(self):
        if self.quitting:return True
        if not self.available:return None
        self.window.hide()
        if not self.manager.config.get('trayNoticeShown'):
            try:
                from gi.repository import Gio,GLib
                bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
                bus.call('org.freedesktop.Notifications','/org/freedesktop/Notifications','org.freedesktop.Notifications','Notify',GLib.Variant('(susssasa{sv}i)',('LocalCinema',0,'localcinema','LocalCinema Server','Still running in the background. Manage or exit it from the system tray.',[],{},6000)),None,Gio.DBusCallFlags.NONE,1000,None,None,None)
                from connection import atomic_json
                with self.manager.lock:
                    self.manager.config['trayNoticeShown']=True;atomic_json(self.manager.config_path,self.manager.config)
            except (OSError,GLib.Error):pass
        return False
    def exit(self):
        if self.quitting:return
        self.quitting=True
        def stop():
            self.manager.close()
            import webview
            for window in list(webview.windows):window.destroy()
        threading.Thread(target=stop,daemon=True).start()
    def cleanup(self):
        if self.timer:self.GLib.source_remove(self.timer);self.timer=None
        if self.indicator:
            from gi.repository import AyatanaAppIndicator3 as Indicator
            self.indicator.set_status(Indicator.IndicatorStatus.PASSIVE)
