"""Foreground-only Win32 controls and client PNG captures for replay viewing.

Python 3.10+, Windows 10 1703 or later. No elevation, hooks, clipboard, game
process memory, files or network. The caller must check foreground()['exe']
against the configured viewer before passing its handle to this module.
Window handles remain bound to their original process and thread.
"""

import ctypes as C
import ntpath
import struct
import sys
import zlib
from functools import lru_cache

_PNG = b"\x89PNG\r\n\x1a\n"
_MAX_PIXELS = 36_000_000
_MAX_BYTES = _MAX_PIXELS * 4
_I, _D, _H = C.c_int32, C.c_uint32, C.c_void_p
_WORD = C.c_uint16


class _Point(C.Structure):
    _fields_ = [("x", _I), ("y", _I)]


class _Rect(C.Structure):
    _fields_ = [(name, _I) for name in ("left", "top", "right", "bottom")]


class _Mouse(C.Structure):
    _fields_ = [
        ("dx", _I),
        ("dy", _I),
        ("data", _D),
        ("flags", _D),
        ("time", _D),
        ("extra", C.c_size_t),
    ]


class _Key(C.Structure):
    _fields_ = [
        ("vk", _WORD),
        ("scan", _WORD),
        ("flags", _D),
        ("time", _D),
        ("extra", C.c_size_t),
    ]


class _Payload(C.Union):
    _fields_ = [("mouse", _Mouse), ("key", _Key)]


class _Input(C.Structure):
    _fields_ = [("kind", _D), ("event", _Payload)]


def _require(ok, message):
    if not ok:
        raise RuntimeError(message)


def _dimensions(w, h):
    if not (0 < w <= 16384 and 0 < h <= 16384 and w * h <= _MAX_PIXELS):
        raise ValueError("客户区尺寸异常或超出上限")


def _chunk(kind, data):
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(data, zlib.crc32(kind)))
    )


def _png(w, h, rgb):
    _dimensions(w, h)
    if len(rgb) != w * h * 3:
        raise ValueError("RGB 像素数不符")
    stride = w * 3
    scan = b"".join(b"\0" + rgb[i : i + stride] for i in range(0, len(rgb), stride))
    header = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (
        _PNG
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(scan, 2))
        + _chunk(b"IEND", b"")
    )


def _scanlines(data):
    """Only accept the RGB, filter-0 single-IDAT PNGs produced above."""
    if (
        not isinstance(data, bytes)
        or not data.startswith(_PNG)
        or len(data) > _MAX_BYTES
    ):
        raise ValueError("需要本工具生成的 PNG")
    at = len(_PNG)
    parts = []
    for kind in (b"IHDR", b"IDAT", b"IEND"):
        if at + 12 > len(data) or data[at + 4 : at + 8] != kind:
            raise ValueError("PNG 数据块异常")
        n = struct.unpack_from(">I", data, at)[0]
        end = at + 8 + n
        if (
            end + 4 > len(data)
            or zlib.crc32(data[at + 4 : end]) != struct.unpack_from(">I", data, end)[0]
        ):
            raise ValueError("PNG 长度或校验异常")
        parts.append(data[at + 8 : end])
        at = end + 4
    header, packed, trailer = parts
    if (
        at != len(data)
        or trailer
        or len(header) != 13
        or header[8:] != b"\x08\x02\0\0\0"
    ):
        raise ValueError("PNG 格式不符")
    w, h = struct.unpack_from(">II", header)
    _dimensions(w, h)
    size = (3 * w + 1) * h
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(packed, size + 1)
    except zlib.error as exc:
        raise ValueError("PNG 解压失败") from exc
    if (
        len(raw) != size
        or not decoder.eof
        or decoder.unused_data
        or any(raw[:: 3 * w + 1])
    ):
        raise ValueError("PNG 长度或逐行过滤器不符")
    return w, h, raw


def crop(png_bytes, box):
    """Lossless crop of a capture. Left/top inclusive, right/bottom exclusive."""
    w, h, raw = _scanlines(png_bytes)
    if (
        not isinstance(box, (tuple, list))
        or len(box) != 4
        or any(type(v) is not int for v in box)
    ):
        raise ValueError("需要四个整数裁切坐标")
    left, top, right, bottom = box
    if not (0 <= left < right <= w and 0 <= top < bottom <= h):
        raise ValueError("裁切范围超出客户区")
    start = top * (3 * w + 1) + 1 + left * 3
    rgb = b"".join(
        raw[i : i + (right - left) * 3]
        for i in range(start, start + (bottom - top) * (3 * w + 1), 3 * w + 1)
    )
    return _png(right - left, bottom - top, rgb)


def _from_bgra(w, h, data):
    _dimensions(w, h)
    if len(data) != w * h * 4:
        raise ValueError("DIB 像素数不符")
    rgb = bytearray(w * h * 3)
    varied = False
    for channel in range(3):
        values = data[2 - channel :: 4]
        rgb[channel::3] = values
        if not varied and max(values) - min(values) > 8:
            varied = True
    return _png(w, h, rgb) if varied else None


class _Native:
    def __init__(self):
        if sys.platform != "win32":
            raise RuntimeError("窗口操作需要 Windows 10 或更高版本")
        user, kernel, gdi = (
            C.WinDLL(name, use_last_error=True)
            for name in ("user32", "kernel32", "gdi32")
        )

        def bind(lib, name, result, *args):
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = result, args
            setattr(self, name, fn)

        try:
            bind(user, "SetThreadDpiAwarenessContext", _H, _H)
        except AttributeError as exc:
            raise RuntimeError("需要支持每显示器 DPI 的 Windows 10 或更高版本") from exc
        bind(user, "GetForegroundWindow", _H)
        bind(user, "GetWindowThreadProcessId", _D, _H, C.POINTER(_D))
        bind(user, "IsWindowVisible", _I, _H)
        bind(user, "IsIconic", _I, _H)
        bind(user, "IsHungAppWindow", _I, _H)
        bind(user, "GetClientRect", _I, _H, C.POINTER(_Rect))
        bind(user, "GetWindowRect", _I, _H, C.POINTER(_Rect))
        bind(user, "GetWindowTextW", _I, _H, C.c_wchar_p, _I)
        bind(user, "GetAsyncKeyState", C.c_int16, _I)
        bind(user, "ClientToScreen", _I, _H, C.POINTER(_Point))
        bind(user, "ScreenToClient", _I, _H, C.POINTER(_Point))
        bind(user, "GetCursorPos", _I, C.POINTER(_Point))
        bind(user, "SetCursorPos", _I, _I, _I)
        bind(user, "WindowFromPoint", _H, _Point)
        bind(user, "GetAncestor", _H, _H, _D)
        bind(user, "GetTopWindow", _H, _H)
        bind(user, "GetWindow", _H, _H, _D)
        bind(user, "SendInput", _D, _D, C.POINTER(_Input), _I)
        bind(user, "GetDC", _H, _H)
        bind(user, "ReleaseDC", _I, _H, _H)
        bind(user, "PrintWindow", _I, _H, _H, _D)
        bind(kernel, "OpenProcess", _H, _D, _I, _D)
        bind(kernel, "CloseHandle", _I, _H)
        bind(
            kernel, "QueryFullProcessImageNameW", _I, _H, _D, C.c_wchar_p, C.POINTER(_D)
        )
        bind(gdi, "CreateCompatibleDC", _H, _H)
        bind(gdi, "DeleteDC", _I, _H)
        bind(gdi, "CreateDIBSection", _H, _H, _H, _D, C.POINTER(_H), _H, _D)
        bind(gdi, "SelectObject", _H, _H, _H)
        bind(gdi, "DeleteObject", _I, _H)
        bind(gdi, "GetClipBox", _I, _H, C.POINTER(_Rect))
        bind(gdi, "BitBlt", _I, _H, _I, _I, _I, _I, _H, _I, _I, _D)
        bind(gdi, "GdiFlush", _I)


@lru_cache(maxsize=1)
def _native():
    return _Native()


def _api():
    api = _native()
    _require(api.SetThreadDpiAwarenessContext(-4), "无法切换到真实像素坐标")
    return api


def pressed(vk):
    if type(vk) is not int or not 1 <= vk <= 254:
        raise ValueError("虚拟键码无效")
    return bool(_native().GetAsyncKeyState(vk) & 0x8000)


_bound = {}


def _guard(hwnd):
    if type(hwnd) is not int or hwnd <= 0:
        raise ValueError("窗口句柄无效")
    api = _api()
    _require(not pressed(0x7B), "F12 已按下，停止操作")
    _require(
        api.GetForegroundWindow() == hwnd
        and api.IsWindowVisible(hwnd)
        and not api.IsIconic(hwnd)
        and not api.IsHungAppWindow(hwnd),
        "目标窗口已失去前台、最小化或无响应",
    )
    pid, rect = _D(), _Rect()
    tid = api.GetWindowThreadProcessId(hwnd, C.byref(pid))
    _require(
        tid and pid.value and api.GetClientRect(hwnd, C.byref(rect)), "无法校验客户区"
    )
    ident = (pid.value, tid)
    _require(_bound.setdefault(hwnd, ident) == ident, "窗口已被其他进程或线程复用")
    _dimensions(rect.right, rect.bottom)
    return pid.value, rect.right, rect.bottom


def foreground():
    api = _api()
    hwnd = api.GetForegroundWindow()
    _require(hwnd, "没有前台窗口")
    pid, width, height = _guard(hwnd)
    # PROCESS_QUERY_LIMITED_INFORMATION only. Never open a VM_READ handle.
    process = api.OpenProcess(0x1000, 0, pid)
    _require(process, "无法读取前台程序名称")
    try:
        length = _D(32768)
        path = C.create_unicode_buffer(length.value)
        _require(
            api.QueryFullProcessImageNameW(process, 0, path, C.byref(length)),
            "无法核实前台程序路径",
        )
        exe = ntpath.basename(path.value).lower()
    finally:
        api.CloseHandle(process)
    title = C.create_unicode_buffer(2048)
    api.GetWindowTextW(hwnd, title, len(title))
    _require(exe and _guard(hwnd) == (pid, width, height), "前台窗口已变化")
    return {
        "hwnd": hwnd,
        "exe": exe,
        "width": width,
        "height": height,
        "title": title.value,
    }


def _point(hwnd, x, y):
    pid, w, h = _guard(hwnd)
    if type(x) is not int or type(y) is not int or not (0 <= x < w and 0 <= y < h):
        raise ValueError("坐标必须在客户区内")
    api, pt = _api(), _Point(x, y)
    _require(api.ClientToScreen(hwnd, C.byref(pt)), "无法转换客户区坐标")
    hit = api.WindowFromPoint(pt)
    owner = _D()
    _require(
        hit
        and api.GetAncestor(hit, 2) == hwnd
        and api.GetWindowThreadProcessId(hit, C.byref(owner))
        and owner.value == pid,
        "此处被其他窗口或进程遮挡",
    )
    return pt


def cursor(hwnd):
    _guard(hwnd)
    api, pt = _api(), _Point()
    _require(
        api.GetCursorPos(C.byref(pt)) and api.ScreenToClient(hwnd, C.byref(pt)),
        "无法读取鼠标位置",
    )
    _point(hwnd, pt.x, pt.y)
    return pt.x, pt.y


def move(hwnd, x, y):
    pt = _point(hwnd, x, y)
    _require_idle()
    _guard(hwnd)
    _require(_api().SetCursorPos(pt.x, pt.y), "无法移动鼠标")
    _require(cursor(hwnd) == (x, y), "鼠标或窗口已移动")


def _require_idle():
    _require(
        not any(pressed(key) for key in (1, 2, 4, 5, 6, 0x10, 0x11, 0x12, 0x5B, 0x5C)),
        "请先松开鼠标按钮和键盘修饰键",
    )


def _send(hwnd, events, point=None):
    api = _api()
    batch = (_Input * len(events))(*events)
    _require_idle()
    if point is not None:
        _require(cursor(hwnd) == point, "点击位置已变化")
    _guard(hwnd)
    sent = api.SendInput(len(batch), batch, C.sizeof(_Input))
    _require(sent == len(batch), "Windows 未接受全部输入，请停止并核对窗口权限")
    _guard(hwnd)


def click(hwnd, x, y):
    move(hwnd, x, y)
    _send(
        hwnd, [_Input(0, _Payload(mouse=_Mouse(flags=flag))) for flag in (2, 4)], (x, y)
    )


_MOD = {"ctrl": 17, "shift": 16, "alt": 18}
_KEYS = {
    "enter": 13,
    "return": 13,
    "esc": 27,
    "escape": 27,
    "tab": 9,
    "space": 32,
    "backspace": 8,
    "delete": 46,
    "home": 36,
    "end": 35,
    "left": 37,
    "right": 39,
    "up": 38,
    "down": 40,
    "pageup": 33,
    "pagedown": 34,
    "[": 0xDB,
    "]": 0xDD,
    "-": 0xBD,
    "=": 0xBB,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
    ";": 0xBA,
    "'": 0xDE,
    "pause": 19,
    **{chr(k).lower(): k for k in (*range(48, 58), *range(65, 91))},
    **{f"f{i}": 111 + i for i in range(1, 13)},
}


def _key(vk, up=False, char=0):
    flags = (2 if up else 0) | (4 if char else 0) | (1 if 33 <= vk <= 46 else 0)
    return _Input(1, _Payload(key=_Key(vk, char, flags, 0, 0)))


def _chord(keys):
    if not isinstance(keys, str) or not keys:
        raise ValueError("需要组合键字符串")
    *mods, final = [k.strip().lower() for k in keys.split("+")]
    if (
        len(mods) != len(set(mods))
        or any(m not in _MOD for m in mods)
        or final not in _KEYS
        or final == "f12"
        or ("alt" in mods and final in ("tab", "esc", "escape", "f4", "space"))
        or ("ctrl" in mods and final in ("esc", "escape"))
        or (
            {"ctrl", "alt"} <= set(mods)
            and final in ("up", "down", "left", "right", "delete")
        )
    ):
        raise ValueError("不支持的按键或系统快捷键")
    sequence = [_MOD[m] for m in mods] + [_KEYS[final]]
    return [_key(v) for v in sequence] + [_key(v, True) for v in reversed(sequence)]


def hotkey(hwnd, keys):
    _send(hwnd, _chord(keys))


def write_digits(hwnd, text):
    """Pass ASCII digits to a focused viewer input field without a clipboard."""
    if (
        not isinstance(text, str)
        or not 1 <= len(text) <= 32
        or not text.isascii()
        or not text.isdecimal()
    ):
        raise ValueError("仅允许 1 至 32 位 ASCII 数字")
    _send(hwnd, [_key(0, up, ord(digit)) for digit in text for up in (False, True)])


def _clear_client(hwnd, dims, dc):
    """Deny screen copying for partial regions, occlusion, or changed geometry."""
    api = _api()
    _require(_guard(hwnd) == dims, "窗口尺寸已变化")
    _, w, h = dims
    origin = _Point()
    _require(api.ClientToScreen(hwnd, C.byref(origin)), "无法定位客户区")
    x, y = origin.x, origin.y
    clip = _Rect()
    _require(
        api.GetClipBox(dc, C.byref(clip)) == 2
        and (clip.left, clip.top, clip.right, clip.bottom) == (0, 0, w, h),
        "客户区没有完整显示，无法安全截取",
    )
    current = api.GetTopWindow(None)
    seen = set()
    while current != hwnd:
        _require(
            current and current not in seen and len(seen) < 2048, "无法核实窗口层次"
        )
        seen.add(current)
        if api.IsWindowVisible(current):
            r = _Rect()
            _require(api.GetWindowRect(current, C.byref(r)), "无法检验窗口遮挡")
            _require(
                r.left >= x + w or r.right <= x or r.top >= y + h or r.bottom <= y,
                "客户区有上层窗口遮挡，请关闭悬浮层或通知",
            )
        current = api.GetWindow(current, 2)  # GW_HWNDNEXT
    for u, v in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, h // 2)):
        pt = _point(hwnd, u, v)
        _require((pt.x, pt.y) == (x + u, y + v), "窗口已移动或客户区未完整显示")
    return x, y


def _render(hwnd, dims, dc, memory, bits):
    api = _api()
    _, w, h = dims
    count = 4 * w * h
    _require(_guard(hwnd) == dims, "窗口尺寸已变化")
    C.memset(bits, 0, count)
    # PW_CLIENTONLY | PW_RENDERFULLCONTENT. No title bar or desktop.
    if api.PrintWindow(hwnd, memory, 3):
        _require(api.GdiFlush() and _guard(hwnd) == dims, "截图过程窗口已变化")
        result = _from_bgra(w, h, C.string_at(bits, count))
        if result is not None:
            return result
    # Copy from the client DC only. No desktop DC, no CAPTUREBLT flag.
    origin = _clear_client(hwnd, dims, dc)
    C.memset(bits, 0, count)
    _require(
        api.BitBlt(memory, 0, 0, w, h, dc, 0, 0, 0x00CC0020) and api.GdiFlush(),
        "Windows 无法截取客户区，请尝试窗口化显示",
    )
    _require(_clear_client(hwnd, dims, dc) == origin, "截图过程窗口位置发生变化")
    result = _from_bgra(w, h, C.string_at(bits, count))
    _require(result is not None, "客户区截图为空、全黑或单色，请尝试窗口化显示")
    return result


def capture(hwnd):
    """Capture the foreground client in physical pixels as a non-interlaced RGB PNG."""
    dims = _guard(hwnd)
    _, w, h = dims
    api = _api()
    dc = api.GetDC(hwnd)
    _require(dc, "无法打开客户区绘图设备")
    memory = bitmap = old = None
    try:
        memory = api.CreateCompatibleDC(dc)
        _require(memory, "无法建立截图绘图设备")
        # Top-down 32-bit BI_RGB DIB. Only this Python-owned DIB is read.
        header = C.create_string_buffer(
            struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, w * h * 4, 0, 0, 0, 0)
        )
        bits = _H()
        bitmap = api.CreateDIBSection(dc, header, 0, C.byref(bits), None, 0)
        _require(bitmap and bits.value, "无法建立客户区位图")
        old = api.SelectObject(memory, bitmap)
        _require(old and old != _H(-1).value, "无法选入客户区位图")
        image = _render(hwnd, dims, dc, memory, bits)
        _require(_guard(hwnd) == dims, "截图前后窗口不一致")
        return image
    finally:
        if old and old != _H(-1).value:
            api.SelectObject(memory, old)
        if memory:
            api.DeleteDC(memory)
        if bitmap:
            api.DeleteObject(bitmap)
        api.ReleaseDC(hwnd, dc)
