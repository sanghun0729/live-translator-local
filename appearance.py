"""Shared desktop colors and controls."""
from tkinter import ttk

BG = "#EEF2F4"
PAPER = "#FFFFFF"
INK = "#142A35"
MUTED = "#526974"
SEA = "#126B61"
MINT = "#85E7C8"
NIGHT = "#132B37"
FONT = "Malgun Gothic"


def theme(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    root.configure(bg=BG)
    root.option_add("*Font", (FONT, 10))
    style.configure(".", font=(FONT, 10), background=PAPER, foreground=INK)
    style.configure("TLabel", background=PAPER)
    style.configure("TFrame", background=PAPER)
    style.configure("TCheckbutton", background=PAPER, padding=3)
    style.configure("TButton", padding=(10, 6), background="#E5EDEE", borderwidth=0,
                    focusthickness=1, focuscolor=SEA)
    style.map("TButton", background=[("active", "#D3E5E3")], foreground=[("disabled", "#819098")])
    style.configure("Primary.TButton", font=(FONT, 10, "bold"), background=SEA, foreground="white", padding=(15, 9))
    style.map("Primary.TButton", background=[("disabled", "#C4D0D3"), ("active", "#0B574F")],
              foreground=[("disabled", "#53666F"), ("!disabled", "white")])
    style.configure("TCombobox", padding=(7, 4), arrowsize=13, borderwidth=1, bordercolor="#CDD8DC")
    style.map("TCombobox", fieldbackground=[("readonly", "#F5F8F9")], foreground=[("readonly", INK)])
    style.configure("Heading.TLabel", font=(FONT, 15, "bold"), foreground=INK)
    style.configure("TSeparator", background="#CFDADC")
