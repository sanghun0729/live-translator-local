"""Optional map scope for Squad game captions."""
import tkinter as tk
from tkinter import ttk

from appearance import MUTED

AUTO = "자동 (발화에서 확인)"
ALL = "전체 모드"


def selected_context(prefs):
    from squad_rules import MAP_MODES
    name, mode = prefs.get("game_map"), prefs.get("game_mode")
    if not isinstance(name, str) or name not in MAP_MODES:
        return None, None
    return name, mode if isinstance(mode, str) and mode in MAP_MODES[name] else None


def open_game_context(parent, prefs, save):
    from squad_rules import MAP_MODES
    win = tk.Toplevel(parent)
    win.title("게임 지도 설정")
    win.transient(parent)
    win.resizable(False, False)
    panel = ttk.Frame(win, padding=18)
    panel.pack()
    name, mode = selected_context(prefs)
    ttk.Label(panel, text="지도").pack(anchor="w")
    maps = ttk.Combobox(panel, state="readonly", width=34, values=(AUTO, *sorted(MAP_MODES)))
    maps.set(name or AUTO)
    maps.pack(fill="x", pady=(3, 12))
    ttk.Label(panel, text="게임 모드").pack(anchor="w")
    modes = ttk.Combobox(panel, state="readonly")
    modes.pack(fill="x", pady=(3, 12))

    def select_map(event=None):
        available = sorted(MAP_MODES.get(maps.get(), {}))
        modes.configure(values=(ALL, *available), state="readonly" if available else "disabled")
        modes.set(ALL)
    maps.bind("<<ComboboxSelected>>", select_map)
    select_map()
    modes.set(mode or ALL)
    ttk.Label(panel, text="영어 → 한국어 번역에서 선택한 지도의 지명을 원래 표기로 표시합니다.",
              wraplength=315, foreground=MUTED).pack(anchor="w")
    buttons = ttk.Frame(panel)
    buttons.pack(fill="x", pady=(16, 0))
    def apply():
        name = None if maps.get() == AUTO else maps.get()
        mode = None if modes.get() == ALL else modes.get()
        if save({"game_map": name, "game_mode": mode}):
            win.destroy()
    ttk.Button(buttons, text="적용", style="Primary.TButton", command=apply).pack(side="right")
    ttk.Button(buttons, text="취소", command=win.destroy).pack(side="right", padx=5)
    win.bind("<Escape>", lambda _: win.destroy())
    win.grab_set()
    return win
