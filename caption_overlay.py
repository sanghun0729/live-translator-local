"""Borderless Windows captions with an editable frame and click-through playback."""
import ctypes
from ctypes import wintypes
import tkinter as tk

from appearance import FONT, MINT, NIGHT

# Same color key and extended styles as Squad Translator's windows/overlay.py.
from caption_style import KEY, read_style, render
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x20
WS_EX_TOOLWINDOW = 0x80
WS_EX_NOACTIVATE = 0x08000000
USER = ctypes.windll.user32
USER.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
USER.GetAncestor.restype = wintypes.HWND
USER.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
USER.SetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.LONG)
USER.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, wintypes.UINT)


class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


USER.MonitorFromRect.argtypes = (ctypes.POINTER(wintypes.RECT), wintypes.DWORD)
USER.MonitorFromRect.restype = wintypes.HANDLE
USER.GetMonitorInfoW.argtypes = (wintypes.HANDLE, ctypes.POINTER(MonitorInfo))


def fit_to_monitor(rect):
    x, y, w, h = rect
    probe = wintypes.RECT(x, y, x + w, y + h)
    monitor = USER.MonitorFromRect(ctypes.byref(probe), 2)  # nearest monitor
    info = MonitorInfo()
    info.size = ctypes.sizeof(info)
    if USER.GetMonitorInfoW(monitor, ctypes.byref(info)):
        area = info.work
        w, h = min(w, area.right-area.left), min(h, area.bottom-area.top)
        x = max(area.left, min(x, area.right-w))
        y = max(area.top, min(y, area.bottom-h))
    return x, y, w, h


class CaptionOverlay(tk.Toplevel):
    def __init__(self, root, subtitle, saved, on_place, history=(), style=None):
        super().__init__(root)
        self.withdraw()
        self.title("자막 오버레이")
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.history = history
        self.style = read_style(style)
        self.subtitle = subtitle
        self.on_place = on_place
        self.drag = None
        self.locked = True
        self.canvas = tk.Canvas(self, bd=0, highlightthickness=0, bg=KEY)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.draw)
        self.canvas.bind("<ButtonPress-1>", self.begin)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.end)
        self.canvas.bind("<Motion>", self.cursor)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        rect = ((sw-660)//2, max(0, sh-195), 660, 110)
        if (isinstance(saved, (tuple, list)) and len(saved) == 4
                and all(type(n) is int and abs(n) < 100000 for n in saved)
                and saved[2] >= 260 and saved[3] >= 72):
            rect = saved
        self.base_rect = fit_to_monitor(rect)
        self.place_rect(self.base_rect)
        self.trace = subtitle.trace_add("write", self.draw)
        self.update_idletasks()
        self.set_locked(True)
        self.deiconify()
        self.update_idletasks()
        self.set_locked(True)

    @property
    def hwnd(self):
        return USER.GetAncestor(self.winfo_id(), 2)  # Tk's outer HWND

    def place_rect(self, rect):
        x, y, width, height = rect
        # A leading plus addresses the virtual screen absolutely, including negative x/y.
        self.geometry(f"{width}x{height}+{x}+{y}")

    def rect(self):
        return self.winfo_rootx(), self.winfo_rooty(), self.winfo_width(), self.winfo_height()

    def set_locked(self, locked):
        if self.drag is not None:
            self.end()
        self.locked = locked
        if not locked:
            self.place_rect(self.base_rect)
        self.canvas.configure(bg=KEY if locked else NIGHT, cursor="" if locked else "fleur")
        self.attributes("-transparentcolor", KEY if locked else "")
        self.attributes("-alpha", 1.0 if locked else 0.93)
        style = USER.GetWindowLongW(self.hwnd, GWL_EXSTYLE) | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        style = style | WS_EX_TRANSPARENT if locked else style & ~WS_EX_TRANSPARENT
        USER.SetWindowLongW(self.hwnd, GWL_EXSTYLE, style)
        USER.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x33)  # topmost, frame changed, no activation
        self.draw()

    def draw(self, *_):
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        c.delete("all")
        offset = 0
        if not self.locked:
            c.create_rectangle(1, 1, w-2, h-2, outline=MINT, tags="edit")
            c.create_text(12, 8, anchor="nw", fill=MINT, font=(FONT, 9),
                          tags="edit", text="자막 위치 편집   ·   드래그로 이동")
            for inset in (5, 10, 15):
                c.create_line(w-inset-4, h-5, w-5, h-inset-4, fill=MINT, width=2, tags="edit")
            offset = 10
        entries = self.history
        style = self.style
        if not entries:
            entries = [("", self.subtitle.get())]
            style = {**style, "source": False, "target": True}
        needed, _ = render(c, entries, style, outline=True)
        if self.locked:
            x, y, width, base_height = self.base_rect
            height = max(base_height, needed)
            rect = fit_to_monitor((x, y, width, height))
            if self.rect() != rect:
                self.place_rect(rect)
        space = h - 2*offset
        shift = (space-needed)//2 if needed <= space else (0 if style["newest_first"] else space-needed)
        c.move("caption", 0, shift+2*offset)
        if not self.locked:
            c.tag_raise("edit")

    def at_grip(self, event):
        return event.x >= self.canvas.winfo_width()-26 and event.y >= self.canvas.winfo_height()-26

    def cursor(self, event):
        if not self.locked and self.drag is None:
            self.canvas.configure(cursor="size_nw_se" if self.at_grip(event) else "fleur")

    def begin(self, event):
        if not self.locked:
            self.drag = (self.at_grip(event), event.x_root, event.y_root, self.rect())
            self.canvas.grab_set()

    def motion(self, event):
        if self.drag is None or self.locked:
            return
        resize, x0, y0, (x, y, w, h) = self.drag
        dx, dy = event.x_root - x0, event.y_root - y0
        rect = (x, y, max(260, w+dx), max(72, h+dy)) if resize else (x+dx, y+dy, w, h)
        self.place_rect(rect)

    def end(self, event=None):
        if self.drag is None:
            return
        self.drag = None
        self.canvas.grab_release()
        self.update_idletasks()
        rect = fit_to_monitor(self.rect())
        self.place_rect(rect)
        self.base_rect = rect
        self.on_place(list(rect))

    def destroy(self):
        if self.drag is not None:
            self.end()
        self.subtitle.trace_remove("write", self.trace)
        super().destroy()
