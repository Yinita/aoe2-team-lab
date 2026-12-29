"""Mark a real CaptureAge/DE layout once. Store only the local layout."""

import itertools
import math
import struct

from core import FIELDS, LABELS, SCREENS, need


def prompt(text):
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        need(
            messagebox.askokcancel(
                "团战采集 · 首次定位",
                text + "\n\n确定后请切回目标窗口。长按 F12 可以停止。",
                parent=root,
            ),
            "已取消定位",
        )
    finally:
        root.destroy()


def yes(text):
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        return messagebox.askyesno("团战采集 · 可选功能", text, parent=root)
    finally:
        root.destroy()


def mark(png, title, steps):
    """DPI-independent input. Each step is (text, is_point)."""
    import tkinter as tk

    root = tk.Tk()
    root.title(title)
    root.attributes("-topmost", True)
    w, h = struct.unpack_from(">II", png, 16)
    scale = max(
        1,
        math.ceil(w / (root.winfo_screenwidth() - 50)),
        math.ceil(h / (root.winfo_screenheight() - 158)),
    )
    src = tk.PhotoImage(data=png)
    view = src.subsample(scale)
    msg = tk.StringVar()
    tk.Label(
        root,
        textvariable=msg,
        fg="#125749",
        font=("Microsoft YaHei", 12, "bold"),
        wraplength=min(view.width(), 1120),
        justify="left",
    ).pack(pady=5)
    canvas = tk.Canvas(
        root,
        width=view.width(),
        height=view.height(),
        highlightthickness=0,
        cursor="crosshair",
    )
    canvas.pack()
    canvas.create_image(0, 0, image=view, anchor="nw")
    answers = []
    down = []
    done = []

    def show():
        i = len(answers)
        msg.set(
            f"{i + 1} / {len(steps)}　" + steps[i][0]
            if i < len(steps)
            else "请核对框选位置，然后点「保存」"
        )
        save.config(state="normal" if i == len(steps) else "disabled")

    def start(e):
        if len(answers) >= len(steps):
            return
        down[:] = [e.x, e.y]

    def drag(e):
        if not down:
            return
        canvas.delete("preview")
        canvas.create_rectangle(
            *down, e.x, e.y, outline="#00ffff", width=2, tags="preview"
        )

    def end(e):
        canvas.delete("preview")
        if not down:
            return
        x, y = down
        down.clear()
        tag = "pos" + str(len(answers))
        if steps[len(answers)][1]:
            canvas.create_oval(x - 3, y - 3, x + 3, y + 3, fill="#ffdd44", tags=tag)
            answers.append([x * scale, y * scale])
        else:
            l, t, r, b = min(x, e.x), min(y, e.y), max(x, e.x), max(y, e.y)
            if (
                l < 0
                or t < 0
                or r * scale > w
                or b * scale > h
                or r - l < 3
                or b - t < 3
            ):
                return
            canvas.create_rectangle(l, t, r, b, outline="#ffcc33", width=2, tags=tag)
            answers.append([l * scale, t * scale, r * scale, b * scale])
        show()

    def undo():
        if answers:
            answers.pop()
            canvas.delete("pos" + str(len(answers)))
            show()

    def finish():
        if len(answers) == len(steps):
            done.append(True)
            root.destroy()

    canvas.bind("<Button-1>", start)
    canvas.bind("<B1-Motion>", drag)
    canvas.bind("<ButtonRelease-1>", end)
    bar = tk.Frame(root)
    bar.pack()
    tk.Button(bar, text="撤销上一个", command=undo).pack(side="left")
    save = tk.Button(bar, text="保存", command=finish)
    save.pack(side="left", padx=20)
    tk.Button(bar, text="停止", command=root.destroy).pack(side="left")
    root.bind("<Escape>", lambda _: root.destroy())
    root.bind("<BackSpace>", lambda _: undo())
    root.bind("<Return>", lambda _: finish())
    show()
    root.mainloop()
    need(done, "取消框选")
    return answers


def region(png, text):
    return mark(png, "标记区域", [(text, False)])[0]


def grid(png, kind):
    title = SCREENS[kind]
    prompts = [("框选本页固定标题或栏头中有辨识度的字，不含选手、数字或鼠标", False)]
    if kind.startswith("army"):
        prompts.append(("框选图表提示框内的实际游戏时钟（分:秒）", False))
    prompts.extend(
        [
            (
                f"在首位玩家这一行，框选「{LABELS[key]}」数字。留足最大位数，勿包含邻列。"
                + (
                    "若没有颜色数字可框姓名，复核时手选颜色号。"
                    if key == "slot"
                    else ""
                ),
                False,
            )
            for key in ("slot", *FIELDS[kind])
        ]
    )
    prompts.extend(
        [
            (f"点第 {i} 位玩家数字的纵向中心，按画面从上到下，跳过队伍合计行", True)
            for i in range(1, 9)
        ]
    )
    ans = mark(png, title, prompts)
    guard = ans.pop(0)
    timer = ans.pop(0) if kind.startswith("army") else None
    ys = [y for _, y in ans[-8:]]
    need(all(a < b for a, b in itertools.pairwise(ys)), "请按从上向下的顺序标记八人")
    boxes = [
        [x1, y1 + y - ys[0], x2, y2 + y - ys[0]]
        for y in ys
        for x1, y1, x2, y2 in ans[:-8]
    ]
    return guard, {"boxes": boxes, "timer": timer}
