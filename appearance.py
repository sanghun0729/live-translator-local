"""Desktop palette and native Tk controls, shared by all translator windows."""
from tkinter import ttk

BG = "#101114"
PAPER = "#191A20"
INK = "#F4F5FA"
MUTED = "#ADB0BF"
SEA = "#BABFFF"
MINT = "#A9ADFF"
NIGHT = "#14151B"
LINE = "#34353F"
FIELD = "#23242D"
ACCENT = "#5964CE"
FONT = "Malgun Gothic"


def theme(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    root.configure(bg=BG)
    root.option_add("*Font", (FONT, 10))
    for key, value in {"background": FIELD, "foreground": INK, "selectBackground": ACCENT,
                       "selectForeground": INK, "insertBackground": INK}.items():
        root.option_add("*" + key, value)
    style.configure(".", font=(FONT, 10), background=PAPER, foreground=INK, bordercolor=LINE,
                    lightcolor=LINE, darkcolor=LINE, troughcolor=BG, arrowcolor=MUTED, focuscolor=MINT)
    style.configure("TLabel", background=PAPER)
    style.configure("TFrame", background=PAPER)
    style.configure("TCheckbutton", padding=3, indicatorbackground=FIELD, indicatorforeground=INK)
    style.map("TCheckbutton", background=[("active", FIELD)], foreground=[("disabled", "#858897")],
              indicatorbackground=[("selected", ACCENT)])
    style.configure("TButton", padding=(9, 6), background=FIELD, borderwidth=1, relief="flat")
    style.map("TButton", background=[("disabled", PAPER), ("pressed", LINE), ("active", "#30313D")],
              bordercolor=[("focus", MINT), ("active", "#56586A")], foreground=[("disabled", "#868997")])
    style.configure("Source.TButton", foreground="#D4D6FF", background="#303250")
    style.configure("Primary.TButton", font=(FONT, 11, "bold"), background=ACCENT, foreground="white",
                    borderwidth=0, padding=(16, 10))
    style.map("Primary.TButton", background=[("disabled", LINE), ("active", "#6872DE")],
              foreground=[("disabled", MUTED), ("!disabled", "white")])
    style.configure("Stop.TButton", background="#813744", foreground="white", padding=(16, 10),
                    font=(FONT, 11, "bold"))
    style.map("Stop.TButton", background=[("active", "#994355")])
    for name in ("TCombobox", "TEntry", "TSpinbox"):
        style.configure(name, padding=(7, 5), arrowsize=13, fieldbackground=FIELD, background=FIELD,
                        insertcolor=INK, selectbackground=ACCENT, selectforeground=INK)
        style.map(name, fieldbackground=[("disabled", PAPER), ("readonly", FIELD)],
                  foreground=[("disabled", MUTED), ("readonly", INK)], bordercolor=[("focus", MINT)],
                  background=[("active", LINE), ("readonly", FIELD)])
    style.configure("Heading.TLabel", font=(FONT, 15, "bold"), foreground=INK)
    style.configure("TSeparator", background=LINE)
    style.configure("Treeview", background=NIGHT, fieldbackground=NIGHT, rowheight=30)
    style.configure("Treeview.Heading", background=FIELD, foreground=MUTED, padding=6)
    style.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", "white")])
    style.map("Treeview.Heading", background=[("active", LINE)])
    style.configure("Horizontal.TProgressbar", background=MINT)
    style.configure("Horizontal.TScale", background=MINT)
