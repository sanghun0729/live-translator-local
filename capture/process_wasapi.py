"""Windows process-tree loopback. All COM audio interfaces live on the capture worker."""
import ctypes as c
import threading
import uuid
from contextlib import contextmanager, ExitStack

P, U, H = c.c_void_p, c.c_uint32, c.c_int32
ptr = c.byref
CALL = c.WINFUNCTYPE


def guid(value):
    return (c.c_byte * 16).from_buffer_copy(uuid.UUID(value).bytes_le)


CLIENT = guid("1cb9ad4c-dbfa-4c32-b178-c2f568a703b2")
CAPTURE = guid("c8adbd64-e71e-48a0-a4de-185c395cd317")
SUPPORTED = {bytes(guid(x)) for x in (
    "00000000-0000-0000-c000-000000000046",  # IUnknown
    "94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90",  # IAgileObject
    "41d949ab-9862-444a-80f6-c261334da5eb",  # completion handler
)}


def check(hr):
    if hr < 0:
        raise OSError(f"Windows 프로그램 오디오 오류 0x{hr & 0xffffffff:08X}")


def invoke(obj, index, types=(), *args):
    table = c.cast(obj, c.POINTER(c.POINTER(P))).contents
    return CALL(H, P, *types)(table[index])(obj, *args)


# Hold each callback until Windows releases its last reference, including late
# completions after a timeout. The callback only signals the owning MTA thread.
_pending = {}
_refs = threading.Lock()


@CALL(U, P)
def add_ref(this):
    with _refs:
        obj = _pending[this]
        obj.refs += 1
        return obj.refs


@CALL(U, P)
def release(this):
    with _refs:
        obj = _pending[this]
        obj.refs -= 1
        if not obj.refs:
            del _pending[this]
        return obj.refs


@CALL(H, P, P, c.POINTER(P))
def query(this, iid, out):
    out[0] = None
    if c.string_at(iid, 16) not in SUPPORTED:
        return -2147467262
    add_ref(this)
    out[0] = this
    return 0


@CALL(H, P, P)
def complete(this, operation):
    _pending[this].done.set()
    return 0


_table = (P * 4)(*[c.cast(f, P) for f in (query, add_ref, release, complete)])


class Activation(c.Structure):
    _fields_ = [('table', P)]


class Variant(c.Structure):
    # VT_BLOB, PROPVARIANT header followed by the byte count and aligned pointer.
    _fields_ = [('vt', c.c_uint64), ('size', U), ('data', P)]


@contextmanager
def audio(pid):
    ole = c.WinDLL('ole32')
    check(ole.CoInitializeEx(None, 0))
    with ExitStack() as stack:
        stack.callback(ole.CoUninitialize)
        obj = Activation(c.addressof(_table))
        obj.done, obj.refs = threading.Event(), 1
        address = c.addressof(obj)
        # AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK, include target and children.
        obj.params = (U * 3)(1, pid, 0)
        obj.variant = Variant(65, c.sizeof(obj.params), c.addressof(obj.params))
        activate = c.WinDLL('Mmdevapi').ActivateAudioInterfaceAsync
        activate.argtypes = [c.c_wchar_p, P, P, P, P]
        operation, client, capture = P(), P(), P()
        _pending[address] = obj
        stack.callback(release, address)
        check(activate(r'VAD\Process_Loopback', ptr(CLIENT), ptr(obj.variant), address, ptr(operation)))
        stack.callback(invoke, operation, 2)
        if not obj.done.wait(4):
            raise TimeoutError("프로그램 오디오 연결 시간 초과")
        result = H()
        check(invoke(operation, 3, (P, P), ptr(result), ptr(client)))
        check(result.value)
        stack.callback(invoke, client, 2)
        # WAVEFORMATEX PCM16 stereo, 48 kHz. Shared loopback with automatic conversion.
        import struct
        fmt = c.create_string_buffer(struct.pack('<HHIIHHH', 1, 2, 48000, 192000, 4, 16, 0))
        check(invoke(client, 3, (U, U, c.c_int64, c.c_int64, P, P),
                     0, 0x80020000, 2000000, 0, fmt, None))
        check(invoke(client, 14, (P, P), ptr(CAPTURE), ptr(capture)))
        stack.callback(invoke, capture, 2)
        check(invoke(client, 10))
        stack.callback(invoke, client, 11)
        yield capture


def packet(capture):
    import numpy as np
    count, flags, data = U(), U(), P()
    check(invoke(capture, 5, (P,), ptr(count)))
    if not count.value:
        return None
    hr = invoke(capture, 3, (P, P, P, P, P), ptr(data), ptr(count), ptr(flags), None, None)
    check(hr)
    if hr == 0x8890001:  # AUDCLNT_S_BUFFER_EMPTY
        return None
    try:
        if flags.value & 2:
            return np.zeros((count.value, 1), dtype=np.float32)
        raw = c.string_at(data, count.value * 4)
        return np.frombuffer(raw, '<i2').reshape(-1, 2).mean(axis=1, dtype=np.float32)[:, None] / 32768
    finally:
        check(invoke(capture, 4, (U,), count.value))
