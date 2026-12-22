"""A short-lived UI worker. All model children die with this window."""

import ctypes as ct
from ctypes import wintypes as wt
import logging
import os
import sys
import threading
import tkinter as tk
from tkinter import messagebox

from . import components


def lifetime():
    import msvcrt

    lock = (components.DATA / "window.lock").open("a+b")
    lock.seek(0)
    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wt.HANDLE
    job = kernel.CreateJobObjectW(None, None)
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION on Windows x64.
    info = ct.create_string_buffer(144)
    ct.c_uint32.from_buffer(info, 16).value = 0x2000  # KILL_ON_JOB_CLOSE
    if not (
        job
        and kernel.SetInformationJobObject(wt.HANDLE(job), 9, ct.byref(info), ct.sizeof(info))
        and kernel.AssignProcessToJobObject(wt.HANDLE(job), wt.HANDLE(-1))
    ):
        raise ct.WinError(ct.get_last_error())
    return lock, job


def run():
    if not components.enabled() or sys.stdin is None:
        return 1
    logging.disable(logging.CRITICAL)
    _lease = lifetime()
    from .main import App

    root = tk.Tk()
    try:
        app = App(root)
    except Exception as error:
        root.withdraw()
        messagebox.showerror(
            "한→영 무전 · TTS",
            str(error)
            if isinstance(error, ValueError)
            else "무전 구성을 열지 못했습니다. 설치 파일을 확인하세요.",
        )
        root.destroy()
        return 1

    def monitor():
        try:
            os.read(sys.stdin.fileno(), 1)
        finally:
            app.post("shutdown", None)

    threading.Thread(target=monitor, daemon=True).start()
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(run())
