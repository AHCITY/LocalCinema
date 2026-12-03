"""Pinned pywebview 6.2 host integration for HTML fullscreen, without a JS privilege bridge."""
import os


def attach_fullscreen(window):
    def loaded():
        if getattr(window, '_lc_fullscreen_attached', False):
            return
        if os.name == 'nt':
            from System import Action
            from System.Drawing import Color
            from System.Windows.Forms import MenuStrip
            form = window.native
            def install():
                for control in form.Controls:
                    if isinstance(control, MenuStrip):
                        control.BackColor = Color.FromArgb(24, 25, 29)
                        control.ForeColor = Color.FromArgb(245, 245, 247)
                        for item in control.Items:
                            item.ForeColor = control.ForeColor
                            item.DropDown.BackColor = control.BackColor
                            item.DropDown.ForeColor = control.ForeColor
                core = form.browser.webview.CoreWebView2
                entered = [False]
                previous = [False]
                def changed(sender, args):
                    active = bool(sender.ContainsFullScreenElement)
                    if active and not entered[0]:
                        previous[0] = form.is_fullscreen
                        entered[0] = True
                        if not form.is_fullscreen:
                            form.toggle_fullscreen()
                    elif not active and entered[0]:
                        entered[0] = False
                        if form.is_fullscreen != previous[0]:
                            form.toggle_fullscreen()
                    for control in form.Controls:
                        if isinstance(control, MenuStrip):
                            control.Visible = not active
                core.ContainsFullScreenElementChanged += changed
                window._lc_fullscreen_handler = changed
            form.Invoke(Action(install))
        else:
            from gi.repository import GLib
            from webview.platforms.gtk import BrowserView
            def install():
                view = BrowserView.instances[window.uid]
                def enter(*args):
                    view.window.fullscreen()
                    return True
                def leave(*args):
                    view.window.unfullscreen()
                    return True
                view.webview.connect('enter-fullscreen', enter)
                view.webview.connect('leave-fullscreen', leave)
                view.webview.get_settings().set_property('enable-fullscreen', True)
                return False
            GLib.idle_add(install)
        window._lc_fullscreen_attached = True
    window.events.loaded += loaded
