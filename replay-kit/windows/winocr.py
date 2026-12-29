"""Offline OCR for small single-line fields in 8-bit screenshots.

OCR() uses Windows.Media.Ocr on Windows and an installed Tesseract elsewhere.
Select explicitly with OCR("windows", "en-US") or OCR("tesseract", "eng").
No network, installers, shell commands, or geometry inferred from game data.
read(png, boxes) preserves order and returns raw text, "" when not detected.
Coordinates use pixels with exclusive right and bottom boundaries.
"""

import base64
import json
import os
import queue
import re
import shutil
import struct
import subprocess
import threading
import zlib
from collections import Counter
from pathlib import Path

_SIG = b"\x89PNG\r\n\x1a\n"
_BAND = 50
_LIMIT = 2400


def _check(valid, reason):
    if not valid:
        raise ValueError(reason)


def _pixels(png):
    """Decode only the PNG forms used by desktop captures, with bounded inflation."""
    _check(
        isinstance(png, bytes)
        and 8 < len(png) <= 96 * 1024**2
        and png.startswith(_SIG),
        "需要有效的 PNG 截图",
    )
    pos = 8
    header = None
    chunks = []
    while pos + 12 <= len(png):
        size, kind = struct.unpack_from(">I4s", png, pos)
        end = pos + 8 + size
        _check(
            end + 4 <= len(png)
            and zlib.crc32(png[pos + 4 : end]) == struct.unpack_from(">I", png, end)[0],
            "PNG 长度或 CRC 错误",
        )
        data = png[pos + 8 : end]
        pos = end + 4
        if kind == b"IHDR":
            _check(header is None and size == 13 and pos == 33, "PNG 头异常")
            header = struct.unpack(">IIBBBBB", data)
        elif kind == b"IDAT":
            chunks.append(data)
        elif kind == b"IEND":
            _check(size == 0 and pos == len(png), "PNG 末尾异常")
            break
        else:
            _check(kind[0] & 32 or kind == b"PLTE", "不支持的 PNG 数据块")
    else:
        raise ValueError("PNG 不完整")
    _check(header is not None and chunks, "PNG 无图像数据")
    width, height, depth, color, comp, filter_mode, interlaced = header
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(color)
    _check(
        channels and depth == 8 and not (comp or filter_mode or interlaced),
        "仅支持 8 位非交错灰度、RGB 或 RGBA PNG",
    )
    _check(
        0 < width <= 16384 and 0 < height <= 16384 and width * height <= 36_000_000,
        "PNG 尺寸超限",
    )
    stride = channels * width
    expected = (stride + 1) * height
    d = zlib.decompressobj()
    try:
        raw = d.decompress(b"".join(chunks), expected + 1)
    except zlib.error as e:
        raise ValueError("PNG 解压失败") from e
    _check(d.eof and not d.unused_data and len(raw) == expected, "PNG 像素尺寸不符")
    return width, height, channels, memoryview(raw)


def _unfilter(kind, row, previous, channels):
    if kind == 0:
        return row
    _check(1 <= kind <= 4, "未知 PNG 行过滤器")
    out = bytearray(row)
    for k, x in enumerate(row):
        a = out[k - channels] if k >= channels else 0
        b = previous[k]
        if kind == 1:
            val = a
        elif kind == 2:
            val = b
        elif kind == 3:
            val = (a + b) // 2
        else:
            c = previous[k - channels] if k >= channels else 0
            da, db, dc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
            val = a if da <= db and da <= dc else b if db <= dc else c
        out[k] = (val + x) & 255
    return out


def _crops(png, boxes):
    width, height, channels, raw = _pixels(png)
    needed = {}
    samples = []
    total = 0
    for box in boxes:
        _check(
            isinstance(box, (tuple, list))
            and len(box) == 4
            and all(type(v) is int for v in box),
            "取样框须为四个整数像素坐标",
        )
        left, top, right, bottom = box
        _check(
            0 <= left < right <= width and 0 <= top < bottom <= height,
            "取样框为空或超出截图范围",
        )
        total += (right - left) * (bottom - top)
        _check(
            total <= 4_000_000 and bottom - top <= 1024, "取样框过大，请框选单行文字"
        )
        buf = bytearray()
        samples.append((buf, right - left, bottom - top))
        for y in range(top, bottom):
            needed.setdefault(y, []).append((buf, left * channels, right * channels))
    stride = width * channels
    # Filter 0 has no dependencies, so native unfiltered screen captures only
    # touch the requested rectangles, even for a clock near the bottom.
    origin = min(needed)
    while origin > 0 and raw[origin * (stride + 1)] not in (0, 1):
        origin -= 1
    prev = bytes(stride)
    for y in range(origin, max(needed) + 1):
        at = y * (stride + 1)
        prev = _unfilter(raw[at], raw[at + 1 : at + 1 + stride], prev, channels)
        for buf, left, right in needed.get(y, ()):
            region = prev[left:right]
            if channels <= 2:
                buf.extend(bytes(region[::channels]))
            else:
                for k in range(0, right - left, channels):
                    r, g, b = region[k : k + 3]
                    buf.append((r * 3 + g * 6 + b + max(r, g, b) * 6) // 16)
    return samples


def _contrast(sample):
    buf, w, h = sample
    hist = Counter(buf)

    def quantile(rank):
        for value in sorted(hist):
            rank -= hist[value]
            if rank < 0:
                return value
        return 255

    lo = quantile(len(buf) // 100)
    hi = quantile(len(buf) - 1 - len(buf) // 100)
    if hi - lo < 12:
        return None
    dark = quantile(len(buf) // 2) < (lo + hi) / 2
    values = [min(255, max(0, (v - lo) * 255 // (hi - lo))) for v in range(256)]
    lut = bytes(255 - v for v in values) if dark else bytes(values)
    return buf.translate(lut), w, h


def _chunk(kind, data):
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data))
    )


def _sheet(samples):
    """One row per field; never concatenate adjacent players' cells."""
    bands = []
    for buf, w, h in samples:
        factor = min(5, (_BAND - 12) / h)
        ww, hh = max(1, round(w * factor)), max(1, round(h * factor))
        _check(ww + 28 <= _LIMIT, "请缩小取样框宽度，单框只含一个字段")
        xmap = [min(w - 1, int((x + 0.5) * w / ww)) for x in range(ww)]
        rows = []
        for y in range(hh):
            start = min(h - 1, int((y + 0.5) * h / hh)) * w
            rows.append(bytes(buf[start + x] for x in xmap))
        bands.append((ww, rows))
    width = max(ww for ww, _ in bands) + 28
    height = len(bands) * _BAND
    raw = bytearray((b"\0" + b"\xff" * width) * height)
    for index, (ww, rows) in enumerate(bands):
        y = index * _BAND + (_BAND - len(rows)) // 2
        for i, row in enumerate(rows):
            offset = (y + i) * (width + 1) + 15
            raw[offset : offset + ww] = row
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        _SIG
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(raw, 1))
        + _chunk(b"IEND", b"")
    )


def _assign(words, count):
    rows = [[] for _ in range(count)]
    for x, y, h, text in words:
        i = int((y + h / 2) // _BAND)
        # Drop boxes spanning multiple lines rather than attributing the
        # result to whichever player's band the OCR engine chose as centre.
        if (
            0 <= i < count
            and h > 0
            and y >= i * _BAND - 1
            and y + h <= (i + 1) * _BAND + 1
            and text.strip()
        ):
            rows[i].append((x, text.strip()))
    return [" ".join(t for _, t in sorted(row)) for row in rows]


def _pump(stream, messages):
    try:
        for line in stream:
            messages.put(line)
    finally:
        messages.put(None)


class OCR:
    """Reuse one local Windows OCR engine across requests. No silent fallback."""

    def __init__(self, backend="auto", language=None, *, timeout=30):
        if backend == "auto":
            backend = "windows" if os.name == "nt" else "tesseract"
        if backend in ("winrt", "winocr"):
            backend = "windows"
        _check(
            backend in ("windows", "tesseract"),
            "OCR 后端须选 auto、windows 或 tesseract",
        )
        _check(
            language is None or re.fullmatch(r"[A-Za-z][A-Za-z0-9_+-]{0,39}", language),
            "OCR 语言标识无效",
        )
        _check(0 < timeout <= 180, "OCR 超时设置无效")
        self.backend = backend
        self.language = language
        self.timeout = timeout
        self._process = None
        self._exe = None
        self._thread = None

    def __enter__(self):
        self._start()
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        p, self._process = self._process, None
        if p is not None:
            try:
                p.stdin.close()
            except OSError:
                pass
            try:
                p.wait(timeout=2)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=5)
            self._thread.join(timeout=2)
            p.stdout.close()

    def _start(self):
        if self.backend == "tesseract":
            if self._exe:
                return
            self._exe = shutil.which("tesseract")
            if not self._exe:
                raise RuntimeError(
                    "未找到本机 Tesseract，请检查 PATH，Windows 可选 windows 内置识别。"
                )
            self.language = self.language or "eng"
            return
        if self._process is not None:
            return
        if os.name != "nt":
            raise RuntimeError(
                "Windows.Media.Ocr 仅适用于 Windows 10/11。其他系统可选择本机 Tesseract。"
            )
        exe = (
            Path(os.environ.get("SystemRoot", r"C:\Windows"))
            / "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        script = Path(__file__).resolve().with_suffix(".ps1")
        if not exe.is_file() or not script.is_file():
            raise RuntimeError("未找到 Windows PowerShell 5.1 或同目录的 winocr.ps1。")
        cmd = [
            str(exe),
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-MTA",
            "-File",
            str(script),
        ]
        if self.language:
            cmd += ["-Language", self.language]
        try:
            self._process = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError as e:
            raise RuntimeError(
                f"无法启动本机 PowerShell，请检查本机程序权限。{e}"
            ) from e
        self._messages = queue.Queue()
        self._thread = threading.Thread(
            target=_pump, args=(self._process.stdout, self._messages), daemon=True
        )
        self._thread.start()
        try:
            self.language = self._reply()["language"]
        except Exception:
            self.close()
            raise

    def _reply(self):
        log = []
        for _ in range(24):
            try:
                raw = self._messages.get(timeout=self.timeout)
            except queue.Empty as e:
                raise RuntimeError("Windows OCR 无响应，已停止本次识别。") from e
            if raw is None:
                break
            line = raw.decode("utf-8", "replace").strip().lstrip("\ufeff")
            if not line.startswith("OCR:"):
                log.append(line[:200])
                continue
            try:
                reply = json.loads(line[4:])
            except ValueError as e:
                raise RuntimeError("Windows OCR 返回数据不完整。") from e
            if not reply.get("ok"):
                raise RuntimeError(
                    "Windows OCR 失败，请检查本机已安装的 OCR 语言与权限。"
                    + str(reply.get("error", ""))[:700]
                )
            return reply
        raise RuntimeError(
            "Windows OCR 未启动。请检查 PowerShell 脚本执行权限及本机 OCR 语言。不会修改系统策略。"
            + " ".join(log)[:700]
        )

    def _recognize(self, data):
        if self.backend == "windows":
            try:
                self._process.stdin.write(base64.b64encode(data) + b"\n")
                self._process.stdin.flush()
                return self._reply()["words"]
            except OSError as e:
                self.close()
                raise RuntimeError(f"Windows OCR 进程通信失败。{e}") from e
            except Exception:
                self.close()
                raise
        cmd = [
            self._exe,
            "stdin",
            "stdout",
            "-l",
            self.language,
            "--psm",
            "6",
            "--dpi",
            "300",
            "tsv",
        ]
        try:
            p = subprocess.run(
                cmd,
                input=data,
                capture_output=True,
                check=False,
                timeout=self.timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RuntimeError(f"本机 Tesseract 未能完成识别。{e}") from e
        if p.returncode:
            raise RuntimeError(
                f"Tesseract 失败，请检查本机语言包 {self.language}。"
                + p.stderr.decode("utf-8", "replace")[:500]
            )
        words = []
        for line in p.stdout.decode("utf-8").splitlines():
            cols = line.split("\t", 11)
            if len(cols) == 12 and cols[0] == "5":
                words.append((int(cols[6]), int(cols[7]), int(cols[9]), cols[11]))
        return words

    def read(self, png: bytes, boxes: list[tuple[int, int, int, int]]) -> list[str]:
        boxes = list(boxes)
        _check(len(boxes) <= 256, "每次最多识别 256 个单行字段")
        if not boxes:
            return []
        active = []
        result = [""] * len(boxes)
        for i, crop in enumerate(_crops(png, boxes)):
            sample = _contrast(crop)
            if sample is not None:
                active.append((i, sample))
        if active:
            self._start()
        for start in range(0, len(active), _LIMIT // _BAND):
            batch = active[start : start + _LIMIT // _BAND]
            words = self._recognize(_sheet([v for _, v in batch]))
            for (i, _), text in zip(batch, _assign(words, len(batch)), strict=True):
                result[i] = text
        return result
