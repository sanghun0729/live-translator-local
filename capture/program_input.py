"""Choose a local executable and follow its process tree across restarts."""
import ctypes as c
import ntpath
import threading
import time
from contextlib import contextmanager

from capture.devices import DeviceSelectionError

DISCONNECTED = "program_disconnected"
BACKEND = "process_loopback"


def selected(value):
    return isinstance(value, dict) and value.get("backend") == BACKEND


def reference(path):
    if (not isinstance(path, str) or not ntpath.isabs(path) or not ntpath.splitdrive(path)[0]
            or not path.lower().endswith(".exe")):
        raise DeviceSelectionError("프로그램 실행 파일을 다시 선택하세요.")
    return dict(backend=BACKEND, name=ntpath.normpath(path))


def label(value):
    return "프로그램 소리 · " + ntpath.basename(reference(value.get("name"))["name"])


def roots(rows, path):
    """Only select an unambiguous top-level instance of this exact executable."""
    matches = {pid: parent for pid, parent, exe in rows
               if ntpath.normcase(exe) == ntpath.normcase(path)}
    return [pid for pid, parent in matches.items() if parent not in matches]


class Entry(c.Structure):
    _fields_ = [('size', c.c_uint32), ('usage', c.c_uint32), ('pid', c.c_uint32),
                ('heap', c.c_size_t), ('module', c.c_uint32), ('threads', c.c_uint32),
                ('parent', c.c_uint32), ('priority', c.c_int32), ('flags', c.c_uint32),
                ('exe', c.c_wchar * 260)]


def kernel():
    lib = c.WinDLL('kernel32')
    lib.OpenProcess.restype = lib.CreateToolhelp32Snapshot.restype = c.c_void_p
    return lib


@contextmanager
def process(pid):
    lib = kernel()
    handle = c.c_void_p(lib.OpenProcess(0x101000, False, pid))
    if not handle:
        yield None, None
        return
    try:
        size = c.c_uint32(32768)
        buf = c.create_unicode_buffer(size.value)
        if lib.QueryFullProcessImageNameW(handle, 0, buf, c.byref(size)):
            yield buf.value, lambda: lib.WaitForSingleObject(handle, 0) == 258
        else:
            yield None, None
    finally:
        lib.CloseHandle(handle)


def running(name=None):
    lib = kernel()
    snap = c.c_void_p(lib.CreateToolhelp32Snapshot(2, 0))
    if snap.value == c.c_void_p(-1).value:
        raise OSError("실행 중인 프로그램 목록을 읽지 못했습니다.")
    rows = []
    try:
        item = Entry()
        item.size = c.sizeof(item)
        found = lib.Process32FirstW(snap, c.byref(item))
        while found:
            if not name or item.exe.casefold() == name.casefold():
                with process(item.pid) as (path, alive):
                    if path and path.lower().endswith('.exe') and alive():
                        rows.append((item.pid, item.parent, path))
            found = lib.Process32NextW(snap, c.byref(item))
    finally:
        lib.CloseHandle(snap)
    return rows


class ProgramStream:
    rate = 48000

    def __init__(self, selection, capture):
        self.path = reference(selection.get("name"))["name"]
        self.capture = capture
        self.stopped = threading.Event()
        self.status = "프로그램을 찾는 중입니다."
        self.connected = threading.Event()
        self.worker = threading.Thread(target=self._run, name="program-audio", daemon=True)

    @property
    def active(self):
        return self.worker.is_alive()

    def start(self):
        self.worker.start()

    def close(self):
        self.stopped.set()
        if self.worker.is_alive():
            self.worker.join(timeout=5)

    stop = close

    def _run(self):
        import numpy as np
        from capture import process_wasapi
        name = ntpath.basename(self.path)
        while not self.stopped.is_set():
            try:
                ids = roots(running(name), self.path)
                if len(ids) != 1:
                    self.status = (f"{name} 실행 대기 · 같은 경로로 실행하면 자동 연결됩니다."
                                   if not ids else f"{name}이 여러 개입니다. 하나만 실행해 주세요.")
                else:
                    with process(ids[0]) as (path, alive):
                        if path and ntpath.normcase(path) == ntpath.normcase(self.path) and alive():
                            with process_wasapi.audio(ids[0]) as stream:
                                self.status = f"{name} 연결됨 · 이 프로그램과 하위 프로세스 소리만 받습니다."
                                self.connected.set()
                                try:
                                    self._read(stream, alive, process_wasapi.packet, np)
                                finally:
                                    self.connected.clear()
                                    self.status = f"{name} 재연결 대기"
                                    if not self.stopped.is_set():
                                        self.capture(None, 0, None, DISCONNECTED)
            except (OSError, AttributeError, ValueError) as exc:
                self.status = f"{name} 연결 실패 · Windows 지원 및 실행 권한 확인 · {exc}"
            self.stopped.wait(1)

    def _read(self, stream, alive, packet, np):
        last = time.monotonic()
        while not self.stopped.is_set() and alive():
            block = packet(stream)
            if block is None:
                # End a spoken segment even when the program stops rendering.
                if time.monotonic() - last < .04:
                    self.stopped.wait(.005)
                    continue
                block = np.zeros((1920, 1), dtype=np.float32)
            if not self.stopped.is_set() and alive():
                self.capture(block, len(block), None, None)
            last = time.monotonic()


def choose(parent, accept):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    dialog = tk.Toplevel(parent)
    dialog.title("프로그램 소리 선택")
    dialog.transient(parent)
    dialog.geometry("740x490")
    box = ttk.Frame(dialog, padding=14)
    box.pack(fill="both", expand=True)
    ttk.Label(box, text="번역할 프로그램", font=("Malgun Gothic", 15, "bold")).pack(anchor="w")
    ttk.Label(box, text="선택한 프로그램과 하위 프로세스의 소리만 번역합니다. 브라우저는 여러 탭의 소리가 함께 들어올 수 있습니다.").pack(anchor="w", pady=(4, 12))
    ttk.Label(box, text="실행 파일 이름 또는 경로 검색").pack(anchor="w")
    query = tk.StringVar()
    entry = ttk.Entry(box, textvariable=query)
    entry.pack(fill="x", pady=8)
    footer = ttk.Frame(box)
    footer.pack(side="bottom", fill="x", pady=6)
    tree = ttk.Treeview(box, columns=("name","path"), show="headings", selectmode="browse")
    tree.heading("name", text="실행 파일")
    tree.heading("path", text="위치")
    tree.column("name", width=215)
    tree.column("path", width=415)
    scroll = ttk.Scrollbar(box, command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    tree.pack(fill="both", expand=True)
    paths = []
    count = tk.StringVar()
    ttk.Label(footer, textvariable=count).pack(side="left", padx=(0, 10))

    def render(*_):
        tree.delete(*tree.get_children())
        for path in paths:
            if query.get().casefold() in path.casefold():
                tree.insert("", "end", values=(ntpath.basename(path), path))
        count.set(f"{len(tree.get_children())}개" if tree.get_children() else "검색 결과 없음")
        if tree.get_children():
            tree.selection_set(tree.get_children()[0])

    def refresh():
        try:
            paths[:] = sorted({p for _, _, p in running()}, key=lambda p: (
                'squadgame' not in ntpath.basename(p).lower(), ntpath.basename(p).lower()))
        except OSError as exc:
            messagebox.showerror("프로그램 목록", str(exc), parent=dialog)
        render()

    def select(path):
        if path:
            try:
                value = reference(path)
            except DeviceSelectionError as exc:
                messagebox.showerror("프로그램 선택", str(exc), parent=dialog)
                return
            dialog.destroy()
            accept(value)

    def current(*_):
        if tree.selection():
            select(tree.item(tree.selection()[0], 'values')[1])

    def browse():
        select(filedialog.askopenfilename(parent=dialog, filetypes=[("프로그램", "*.exe")]))

    query.trace_add("write", render)
    tree.bind("<Double-1>", current)
    dialog.bind("<Return>", current)
    dialog.bind("<Escape>", lambda _: dialog.destroy())
    ttk.Button(footer, text="새로고침", command=refresh).pack(side="left")
    ttk.Button(footer, text="실행 파일 찾기", command=browse).pack(side="left", padx=6)
    ttk.Button(footer, text="이 프로그램 선택", style="Primary.TButton", command=current).pack(side="right")
    refresh()
    dialog.grab_set()
    entry.focus_set()
