"""Caption typography, ordering and shared canvas layout."""
from copy import deepcopy
import re
import tkinter as tk
from tkinter import colorchooser, messagebox, ttk

from appearance import FONT, MINT, NIGHT, PAPER

KEY = "#151a20"
MAX_CAPTIONS = 10
ALIGNMENTS = {"왼쪽": "left", "가운데": "center", "오른쪽": "right"}
LINES = (("source", "원문"), ("target", "번역문"))


def valid_color(value):
    return isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) and value.lower() != KEY


def read_style(saved):
    saved = saved if isinstance(saved, dict) else {}
    count = saved.get("count")
    align = saved.get("alignment")
    style = dict(count=count if type(count) is int and 1 <= count <= MAX_CAPTIONS else 1,
                 alignment=align if align in ALIGNMENTS.values() else "center",
                 source=saved.get("source") is True, target=saved.get("target") is not False,
                 newest_first=saved.get("newest_first") is True, backdrop=saved.get("backdrop") is True)
    if not style["source"] and not style["target"]:
        style["target"] = True
    ranks = saved.get("ranks")
    style["ranks"] = []
    for i in range(MAX_CAPTIONS):
        saved_rank = ranks[i] if isinstance(ranks, list) and i < len(ranks) else {}
        rank = {}
        for key, _ in LINES:
            line = saved_rank.get(key) if isinstance(saved_rank, dict) else None
            line = line if isinstance(line, dict) else {}
            target = key == "target"
            size = line.get("size")
            color = line.get("color")
            rank[key] = dict(size=size if type(size) is int and 8 <= size <= 48 else (16 if target else 11),
                             bold=line.get("bold", target and i == 0) is True,
                             color=color if valid_color(color) else ("#FFFFFF" if target and i == 0 else "#BFC7D5"))
        style["ranks"].append(rank)
    return style


def render(canvas, history, style, *, outline=False):
    """Draw in reading order. Return the height and rank bounds for scrolling or fitting."""
    canvas.delete("caption")
    width = max(40, canvas.winfo_width())
    align = style["alignment"]
    x, anchor = {"left": (14, "nw"), "center": (width//2, "n"), "right": (width-14, "ne")}[align]
    entries = list(enumerate(reversed(list(history)[-style["count"]:])))
    y = 6
    bounds = {}
    for rank, pair in entries if style["newest_first"] else reversed(entries):
        start = y
        tag = f"rank{rank}"
        for (key, _), text in zip(LINES, pair):
            if not text or not style[key]:
                continue
            line = style["ranks"][rank][key]
            opts = dict(text=text, font=(FONT, line["size"], "bold" if line["bold"] else "normal"),
                        width=max(20, width-28), justify=align, anchor=anchor, tags=("caption", tag))
            if outline and not style["backdrop"]:
                for dx, dy in ((-1,-1), (1,-1), (-1,1), (1,1)):
                    canvas.create_text(x+dx, y+dy, fill="#101820", **opts)
            item = canvas.create_text(x, y, fill=line["color"], **opts)
            y = canvas.bbox(item)[3] + 2
        if style["backdrop"]:
            bg = canvas.create_rectangle(5, start-3, width-5, y+1, fill="#10171E", outline="",
                                         tags=("caption", tag))
            canvas.tag_lower(bg)
        bounds[rank] = (start-3, y+1)
        y += 6
    return y, bounds



SAMPLES = [
    ("The truck is back at main.", "트럭이 메인으로 돌아왔어요."),
    ("Squad four, wait thirty seconds.", "4분대, 30초만 기다려 주세요."),
    ("Can you hear me?", "제 목소리 들리나요?"),
    ("We're crossing the bridge.", "다리를 건너고 있어요."),
    ("I'll pick you up.", "데리러 갈게요."),
    ("The road is clear.", "길이 비었어요."),
    ("Meet us at the station.", "역에서 만나요."),
    ("We have two vehicles.", "차량이 두 대 있어요."),
    ("I'm on my way.", "지금 가고 있어요."),
    ("Copy that.", "확인했습니다."),
]


class StyleDialog(tk.Toplevel):
    def __init__(self, parent, style, save):
        super().__init__(parent)
        self.withdraw()
        self.title("자막 스타일")
        self.transient(parent)
        self.configure(bg=PAPER)
        self.save = save
        self.count = tk.StringVar(self)
        self.alignment = tk.StringVar(self)
        self.flags = {key: tk.BooleanVar(self) for key in ("source", "target", "newest_first", "backdrop")}
        self.index = 0
        self.pending = None
        self.bind("<Escape>", lambda _: self.destroy())
        body = ttk.Frame(self, padding=18)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(1, weight=1)
        ttk.Label(body, text="자막 스타일", style="Heading.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 12))
        ttk.Label(body, text="미리보기 · 편집할 자막을 클릭하세요", foreground="#ADB0BF").grid(
            row=0, column=1, sticky="sw", padx=18, pady=(0, 12))
        left = ttk.Frame(body)
        left.grid(row=1, column=0, sticky="nw")
        display = ttk.LabelFrame(left, text="표시 방식", padding=12)
        display.pack(fill="x")
        ttk.Label(display, text="자막 개수").grid(row=0, column=0, sticky="w")
        count = ttk.Combobox(display, textvariable=self.count, width=7, state="readonly",
                             values=list(range(1, MAX_CAPTIONS + 1)))
        count.grid(row=0, column=1, sticky="w")
        count.bind("<<ComboboxSelected>>", self.change_count)
        ttk.Label(display, text="정렬").grid(row=0, column=2, padx=(12, 4))
        align = ttk.Combobox(display, textvariable=self.alignment, width=7, state="readonly",
                             values=list(ALIGNMENTS))
        align.grid(row=0, column=3, sticky="w")
        align.bind("<<ComboboxSelected>>", self.refresh)
        for row, (key, text) in enumerate((*LINES, ("newest_first", "최신 자막을 위에"), ("backdrop", "어두운 배경"))):
            ttk.Checkbutton(display, text=text, variable=self.flags[key], command=self.refresh).grid(
                row=1 + row // 2, column=(row % 2) * 2, columnspan=2, sticky="w", pady=(7, 0))

        editor = ttk.LabelFrame(left, text="순서별 글자 설정", padding=12)
        editor.pack(fill="x", pady=(12, 0))
        self.rank = ttk.Combobox(editor, state="readonly")
        self.rank.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 10))
        self.rank.bind("<<ComboboxSelected>>", self.change_rank)
        for col, title in enumerate(("크기 (pt)", "굵게", "글자 색상"), 1):
            ttk.Label(editor, text=title, foreground="#ADB0BF").grid(row=1, column=col, padx=5)
        self.sizes, self.bold, self.colors = {}, {}, {}
        for row, (key, text) in enumerate(LINES, 2):
            ttk.Label(editor, text=text).grid(row=row, column=0, sticky="w", padx=(0, 8))
            self.sizes[key] = tk.StringVar(self)
            size = ttk.Combobox(editor, width=5, state="readonly", textvariable=self.sizes[key],
                                values=list(range(8, 49)))
            size.grid(row=row, column=1, pady=5)
            size.bind("<<ComboboxSelected>>", self.edit)
            self.bold[key] = tk.BooleanVar(self)
            ttk.Checkbutton(editor, variable=self.bold[key], command=self.edit).grid(row=row, column=2)
            button = tk.Button(editor, width=10, relief="flat", cursor="hand2",
                               command=lambda k=key: self.pick_color(k))
            button.grid(row=row, column=3, padx=4)
            self.colors[key] = button
        self.copy_button = ttk.Button(editor, text="이 스타일을 더 오래된 자막에 복사", command=self.copy_older)
        self.copy_button.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(10, 0))

        preview = ttk.Frame(body)
        preview.grid(row=1, column=1, sticky="nsew", padx=(18, 0))
        self.canvas = tk.Canvas(preview, bg=NIGHT, width=380, height=300, highlightthickness=0)
        scroll = ttk.Scrollbar(preview, orient="vertical", command=self.canvas.yview)
        scroll.pack(side="right", fill="y")
        self.canvas.configure(yscrollcommand=scroll.set)
        self.canvas.pack(fill="both", expand=True)
        for rank in range(MAX_CAPTIONS):
            self.canvas.tag_bind(f"rank{rank}", "<Button-1>", lambda event, i=rank: self.select_rank(i))
        self.canvas.bind("<Configure>", self.refresh)
        self.bind("<MouseWheel>", self.scroll_preview)
        footer = ttk.Frame(body)
        footer.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        ttk.Button(footer, text="기본값 복원", command=lambda: self.load(read_style({}))).pack(side="left")
        self.apply_button = ttk.Button(footer, text="저장", style="Primary.TButton", command=self.apply)
        self.apply_button.pack(side="right")
        ttk.Button(footer, text="취소", command=self.destroy).pack(side="right", padx=8)
        self.notice = ttk.Label(footer, foreground="#ADB0BF")
        self.notice.pack(side="left", padx=10)
        self.load(style)
        self.update_idletasks()
        self.minsize(self.winfo_reqwidth() - 180, self.winfo_reqheight())
        self.deiconify()
        self.grab_set()
        self.focus_set()

    def load(self, style):
        self.ranks = deepcopy(style["ranks"])
        self.count.set(str(style["count"]))
        self.alignment.set(next(label for label, value in ALIGNMENTS.items() if value == style["alignment"]))
        for key, var in self.flags.items():
            var.set(style[key])
        self.index = 0
        self.change_count()

    def change_count(self, event=None):
        count = int(self.count.get())
        self.rank.configure(values=["최신 자막"] + [f"최근 {n}번째 자막" for n in range(2, count + 1)])
        self.rank.current(min(self.index, count - 1))
        self.change_rank()

    def select_rank(self, index):
        self.rank.current(index)
        self.change_rank()

    def change_rank(self, event=None):
        self.index = self.rank.current()
        for key, line in self.ranks[self.index].items():
            self.sizes[key].set(str(line["size"]))
            self.bold[key].set(line["bold"])
            color = line["color"]
            red, green, blue = self.winfo_rgb(color)
            ink = "black" if (red * .299 + green * .587 + blue * .114) > 34000 else "white"
            self.colors[key].configure(text=color.upper(), bg=color, fg=ink)
        self.copy_button.configure(state="normal" if self.index < int(self.count.get()) - 1 else "disabled")
        self.refresh()

    def edit(self, event=None):
        for key, line in self.ranks[self.index].items():
            line.update(size=int(self.sizes[key].get()), bold=self.bold[key].get())
        self.refresh()

    def pick_color(self, key):
        line = self.ranks[self.index][key]
        color = colorchooser.askcolor(line["color"], parent=self, title="자막 글자 색상")[1]
        if color:
            if not valid_color(color):
                messagebox.showwarning("글자 색상", "투명 처리에 쓰이는 색입니다. 다른 색을 선택하세요.", parent=self)
                return
            line["color"] = color
            self.change_rank()

    def copy_older(self):
        for index in range(self.index + 1, int(self.count.get())):
            self.ranks[index] = deepcopy(self.ranks[self.index])
        self.refresh()

    def values(self):
        return dict(count=int(self.count.get()), alignment=ALIGNMENTS[self.alignment.get()], ranks=self.ranks,
                    **{key: var.get() for key, var in self.flags.items()})

    def scroll_preview(self, event):
        if event.widget is self.canvas:
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def refresh(self, event=None):
        if self.pending is None:
            self.pending = self.after_idle(self.draw_preview)

    def draw_preview(self):
        self.pending = None
        style = self.values()
        enabled = style["source"] or style["target"]
        self.apply_button.configure(state="normal" if enabled else "disabled")
        self.notice.configure(text="" if enabled else "원문과 번역문 중 하나 이상을 선택하세요.")
        samples = list(reversed(SAMPLES[:style["count"]]))
        height, bounds = render(self.canvas, samples, style)
        width = self.canvas.winfo_width()
        self.canvas.configure(scrollregion=(0, 0, width, height))
        top, bottom = bounds[self.index]
        self.canvas.create_rectangle(2, top, width-2, bottom, outline=MINT, tags=("caption", f"rank{self.index}"))
        self.canvas.yview_moveto(max(0, top-4) / max(1, height))

    def destroy(self):
        if self.pending is not None:
            self.after_cancel(self.pending)
            self.pending = None
        super().destroy()

    def apply(self):
        style = self.values()
        if (style["source"] or style["target"]) and self.save(style):
            self.destroy()
