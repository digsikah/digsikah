"""Real clicks, one after another, on the Away switch of the three menus."""
import ctypes, os, sys, traceback
from ctypes import wintypes as w, byref


def main():
    sys.path.insert(0, os.getcwd())
    variant = sys.argv[1]; sys.argv = ["digsikah"] + sys.argv[2:]
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, Gtk
    from pynicotine.gtkgui import mainwindow
    u = ctypes.WinDLL("user32")
    log = lambda *a: print("CLICK", variant, *a, flush=True)
    original = mainwindow.MainWindow.__init__

    def init(self, *a, **k):
        original(self, *a, **k)
        gen = steps(self)

        def go():
            try:
                GLib.timeout_add(next(gen), go)
            except StopIteration:
                os._exit(0)
            except Exception:
                log(traceback.format_exc()); os._exit(1)
            return False
        GLib.timeout_add(4000, go)
    mainwindow.MainWindow.__init__ = init

    if variant == "poll":
        from pynicotine.gtkgui.sdchrome import SouldiggerChrome as Chrome

        def check(window, popover):
            if window.is_active() or not popover.get_visible():
                return False
            u.GetForegroundWindow.restype = w.HWND
            fg = u.GetForegroundWindow()
            if fg == popover.get_surface().get_handle():
                GLib.timeout_add(200, check, window, popover)
            else:
                log("closing, foreground", fg)
                popover.popdown()
            return False
        Chrome._close_unless_clicked_win32 = staticmethod(check)

    def steps(win):
        from pynicotine.core import core
        from pynicotine.events import events
        from pynicotine.slskmessages import UserStatus
        app, ch = win.application, win.sd_chrome
        core.users.login_status = UserStatus.ONLINE; core.users.login_username = "traytest"
        win.update_user_status(); ch.update_me_button()
        why = []
        popdown = Gtk.Popover.popdown
        win.widget.connect("notify::is-active", lambda x, *_: why.append("window active %s" % x.is_active()))
        win.user_status_button.connect("notify::visible", lambda x, *_: why.append("status button visible %s" % x.get_visible()))
        yield 1000
        for name in ("bar", "avatar"):
            for gap in (50, 120, 250, 450):
                core.users.set_away_mode(False); yield 200
                if name == "bar":
                    r = w.RECT(); h = win.widget.get_surface().get_handle(); u.SetForegroundWindow(h); yield 200
                    ch.show_status_menu(win.user_status_button); pop, item = ch.status_popover, ch.status_away_item
                elif name == "avatar":
                    ch.me_button.popup(); pop, item = ch.me_button.get_popover(), ch.me_away_item
                else:
                    app.show_tray_menu((500, 500)); pop, item = app.sd_tray_menu.window, app.sd_tray_menu.away_item
                if name != "tray" and not hasattr(pop, "x_seen"):
                    pop.x_seen = pop.connect("closed", lambda *_a: why.append("CLOSED " + " | ".join(
                        "%s:%s" % (os.path.basename(f.filename), f.lineno) for f in traceback.extract_stack()[-6:-1])))
                yield 800
                r = w.RECT(); u.GetWindowRect(w.HWND(pop.get_surface().get_handle()), byref(r))
                b = item.compute_bounds(pop)[1]; tx, ty = pop.get_surface_transform()
                cx, cy = int(r.left + tx + b.get_x() + b.get_width() - 30), int(r.top + ty + b.get_y() + b.get_height() / 2)
                u.SetCursorPos(cx, cy); yield 400
                why.clear(); seen = ""
                for n in range(12):
                    u.mouse_event(2, 0, 0, 0, 0); yield 20
                    u.mouse_event(4, 0, 0, 0, 0); yield gap
                    seen += ("A" if core.users.login_status == UserStatus.AWAY else "o") if pop.get_visible() else "X"
                yield 300
                log(name, gap, seen, "open", pop.get_visible(), why[:5])
                if name != "tray" and gap == 450:
                    import subprocess
                    why.clear(); note = subprocess.Popen(["notepad.exe"]); yield 2500
                    log(name, "after opening another program: open", pop.get_visible(), why[:4])
                    note.kill(); yield 800
                elif name != "tray" and gap == 250:
                    u.keybd_event(0x1B, 0, 0, 0); u.keybd_event(0x1B, 0, 2, 0); yield 600
                    log(name, "after Esc: open", pop.get_visible())
                elif name != "tray" and gap == 120:
                    rr = w.RECT(); u.GetWindowRect(w.HWND(win.widget.get_surface().get_handle()), byref(rr))
                    u.SetCursorPos((rr.left + rr.right) // 2, (rr.top + rr.bottom) // 2); yield 200
                    u.mouse_event(2, 0, 0, 0, 0); yield 20; u.mouse_event(4, 0, 0, 0, 0); yield 600
                    log(name, "after a click outside: open", pop.get_visible())
                pop.set_visible(False) if name == "tray" else popdown(pop); yield 500

    from pynicotine import run
    run()


if __name__ == "__main__":
    main()
