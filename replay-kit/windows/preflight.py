"""Check actual Windows window capture and OCR against local, labelled test digits."""

import os
import time
import uuid

import winui
from core import PILOT, need, valid_clock
from winocr import OCR


def check(backend):
    need(os.name == "nt", "原生桌面诊断请在 Windows 主机运行")
    import tkinter as tk
    from ctypes import byref, c_ulong, c_void_p, windll

    with OCR(backend) as engine:
        winui._api()
        root = tk.Tk()
        title = "Replay OCR check " + uuid.uuid4().hex[:10]
        root.title(title)
        root.attributes("-topmost", True)
        root.resizable(False, False)
        canvas = tk.Canvas(
            root, width=480, height=212, bg="#112431", highlightthickness=0
        )
        canvas.pack()
        canvas.create_text(
            240, 22, text="Local OCR test only", fill="#ddeeff", font=("Segoe UI", -17)
        )
        for i, value in enumerate((PILOT, "39:47", "12345")):
            canvas.create_text(
                240, 65 + i * 55, text=value, font=("Arial", -35, "bold"), fill="white"
            )
        root.update()
        root.focus_force()
        try:
            for _ in range(8):
                root.update()
                time.sleep(0.08)
            w = winui.foreground()
            pid = c_ulong()
            windll.user32.GetWindowThreadProcessId(c_void_p(w["hwnd"]), byref(pid))
            need(
                w["title"] == title and pid.value == os.getpid(),
                "自检窗口不在前台，取消截图",
            )
            png = winui.capture(w["hwnd"])
        finally:
            root.destroy()
        values = engine.read(
            png, [(95, 42 + i * 55, 385, 88 + i * 55) for i in range(3)]
        )
        print("OCR", engine.backend, values)
        need(
            values[0].strip() == PILOT
            and valid_clock(values[1]) == 2387
            and values[2].strip() == "12345",
            "试读结果不符。检查屏幕缩放、已安装语言和 OCR。",
        )
        print("已通过本机测试窗口的截图与识别。真实游戏窗口仍须游牧回放验证。")
