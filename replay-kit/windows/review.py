"""Offline, human-verified replay screenshots. No game access or OCR calls."""

import json
import struct
from pathlib import Path

import core

_PAGES = {
    "browser": "录像选择",
    "clock": "开局时钟",
    "finish": "终局时钟",
    **core.SCREENS,
}
_REQUIRED = ("browser", "clock", "finish", "military", "economy")
_COLORS = (
    "#1456be",
    "#bb2f32",
    "#128154",
    "#a27600",
    "#13a3ae",
    "#a4419d",
    "#6b7280",
    "#d46900",
)
_INK, _MUTED, _BLUE = "#162d40", "#455d72", "#065b8c"


def _read(path, limit):
    path = core.plain_path(path)
    core.need(
        path.is_file() and 0 < path.stat().st_size <= limit,
        "文件缺失或过大 " + path.name,
    )
    return path.read_bytes()


def _image(folder, receipt, kind):
    name = kind + ".png"
    data = _read(folder / name, 45_000_000)
    core.need(core.digest(data) == receipt["proof"][name], "截图内容已变化 " + name)
    core.need(
        len(data) > 32 and data[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR",
        "截图格式异常 " + name,
    )
    w, h = struct.unpack_from(">II", data, 16)
    core.need(0 < w <= 16384 and 0 < h <= 16384 and w * h <= 36_000_000, "截图尺寸异常")
    return data


def _check(folder, raw, rule, people):
    receipt = json.loads(raw)
    core.need(
        set(people) == set(range(1, 9)) and rule["won"] in (0, 1), "缺少明确阵容或胜方"
    )
    core.need(
        receipt["status"] == "captured"
        and receipt["match"] == receipt["selected"]
        and receipt["replay"] == rule["sha256"]
        and receipt["build"] == rule["build"],
        "采集未完成或录像身份不一致",
    )
    core.need(
        receipt.get("duration_ms") == rule["duration_ms"]
        and type(receipt.get("first_s")) is int
        and type(receipt.get("end_s")) is int
        and 0 <= receipt["first_s"] <= 180
        and receipt["first_s"] < receipt["end_s"]
        and abs(receipt["end_s"] * 1000 - rule["duration_ms"]) <= 2000
        and type(receipt.get("ticks")) is int
        and receipt["ticks"] >= 3,
        "回放起止时钟不符或缺少连续回放",
    )
    core.need(
        {k + ".png" for k in _REQUIRED} <= receipt["proof"].keys() <= core.PNGS,
        "缺少关键截图或包含未知截图",
    )
    for name in receipt["proof"]:
        _image(folder, receipt, name[:-4])
    for kind in ("military", "economy"):
        core.need(_available(receipt, kind), "缺少八行原始表格 " + _PAGES[kind])
    return receipt


def _available(receipt, kind):
    table = receipt["tables"].get(kind)
    if kind + ".png" not in receipt["proof"] or not isinstance(table, dict):
        return False
    rows = table.get("rows")
    keys = {"slot", *core.FIELDS[kind]}
    return (
        isinstance(rows, list)
        and len(rows) == 8
        and all(isinstance(row, dict) and keys <= row.keys() for row in rows)
        and (not kind.startswith("army") or "time_s" in table)
    )


def _table(kind, values, timer):
    rows = []
    used = set()
    for i, row in enumerate(values, 1):
        location = f"{_PAGES[kind]} 第 {i} 行"
        color = core.number(row["slot"], 8)
        core.need(color and color not in used, location + " 的颜色号无效或重复")
        used.add(color)
        item = {"slot": color}
        for key in core.FIELDS[kind]:
            limit = 50_000 if key in ("kills", "losses") else 2_000_000
            value = core.number(row[key], limit)
            core.need(value is not None, location + " 缺少有效的" + core.LABELS[key])
            item[key] = value
        rows.append(item)
    core.need(len(used) == 8, "需要全部八人")
    result = {"rows": rows}
    if kind.startswith("army"):
        t = core.valid_clock(timer)
        core.need(
            t is not None and abs(t - int(kind[4:]) * 60) <= 30,
            _PAGES[kind] + " 需要画面上的实测时间，允许偏差 30 秒",
        )
        result["time_s"] = t
    return result


def _save(folder, raw, rule, people, tables, previous):
    """Recheck the exact receipt and images seen in the UI before publishing a review."""
    core.need(
        _read(folder / "capture.json", 2_000_000) == raw, "采集记录已变化，请重新打开"
    )
    receipt = _check(folder, raw, rule, people)
    core.need(all(_available(receipt, k) for k in tables), "缺少勾选表格的原始八行记录")
    mid = receipt["match"]
    doc = {
        "match": mid,
        "receipt": core.digest(raw),
        "confirmed": True,
        "tables": tables,
    }
    expected = core.score(rule, people, receipt, doc)
    path = core.plain_path(folder / "review.json")
    core.need(
        (_read(path, 2_000_000) if path.exists() else None) == previous,
        "已有复核结果发生变化，请重新打开",
    )
    encoded = json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False).encode()
    core.store(path, encoded)
    try:
        core.need(
            core.evidence(folder, mid, rule, people) == expected, "写入后复核不一致"
        )
    except Exception:
        # Preserve a previous review and never remove a concurrently changed file.
        if path.exists() and _read(path, 2_000_000) == encoded:
            if previous is None:
                path.unlink()
            else:
                core.store(path, previous)
        raise


def review(folder: Path, rule: dict, people: dict) -> bool:
    """Review screenshots locally. False on cancel, True only after evidence validation."""
    import tkinter as tk
    from tkinter import messagebox, ttk

    folder = core.plain_path(folder)
    raw = _read(folder / "capture.json", 2_000_000)
    receipt = _check(folder, raw, rule, people)
    previous_path = core.plain_path(folder / "review.json")
    previous = _read(previous_path, 2_000_000) if previous_path.exists() else None
    prior = {}
    if previous:
        core.evidence(folder, receipt["match"], rule, people)
        prior = json.loads(previous)["tables"]

    root = tk._default_root
    win = tk.Toplevel(root) if root else tk.Tk()
    win.title("多人局实力对比  ·  截图复核")
    width = min(1560, win.winfo_screenwidth() - 48)
    height = min(970, win.winfo_screenheight() - 88)
    win.geometry(f"{width}x{height}")
    win.minsize(min(width, 900), min(height, 550))
    win.configure(bg="white")
    win.rowconfigure(2, weight=1)
    win.columnconfigure(0, weight=1)
    completed = False
    title = ("Microsoft YaHei UI", -17, "bold")
    body = ("Microsoft YaHei UI", -14)
    detail = ("Microsoft YaHei UI", -13)
    prefix = (
        f"#{receipt['match']}   {rule.get('map', '')}   ·   游戏构建 {rule['build']}"
    )
    duration = rule["duration_ms"]
    expected = f"{core.clock(duration // 1000)}.{duration % 1000:03}"
    winner = int(rule["won"]) + 1
    header = tk.Frame(win, bg=_INK, padx=15, pady=10)
    header.grid(row=0, column=0, sticky="ew")
    tk.Label(header, text=prefix, bg=_INK, fg="white", font=title).pack(side="left")
    tk.Label(
        header,
        text=f"录像时长 {expected}     胜方 {winner} 队",
        bg=_INK,
        fg="white",
        font=body,
    ).pack(side="right")

    def label(parent, text, **opts):
        defaults = {
            "bg": "white",
            "fg": _INK,
            "anchor": "w",
            "justify": "left",
            "font": body,
        }
        return tk.Label(parent, text=text, **{**defaults, **opts})

    def button(parent, text, command, active=False):
        return tk.Button(
            parent,
            text=text,
            command=command,
            font=detail,
            relief="flat",
            borderwidth=0,
            padx=10,
            pady=5,
            cursor="hand2",
            fg="white" if active else _BLUE,
            bg=_BLUE if active else "#e7f1f7",
        )

    pages = [k for k in _PAGES if k in _REQUIRED or _available(receipt, k)]
    nav = tk.Frame(win, bg="white", padx=8, pady=7)
    nav.grid(row=1, column=0, sticky="ew")
    split = tk.PanedWindow(
        win, orient="horizontal", bg="#cad7e1", sashwidth=6, borderwidth=0
    )
    split.grid(row=2, column=0, sticky="nsew")
    view = tk.Frame(split, bg="white")
    panel = tk.Frame(split, bg="white")
    split.add(view, minsize=260, width=max(300, width - 641), stretch="always")
    split.add(panel, minsize=480, width=635, stretch="never")
    view.rowconfigure(1, weight=1)
    view.columnconfigure(0, weight=1)
    toolbar = tk.Frame(view, bg="white")
    toolbar.grid(row=0, column=0, sticky="ew", padx=6, pady=4)
    area = tk.Canvas(view, bg="#152432", highlightthickness=0, width=260, height=220)
    area.grid(row=1, column=0, sticky="nsew")
    barx = ttk.Scrollbar(view, orient="horizontal", command=area.xview)
    bary = ttk.Scrollbar(view, orient="vertical", command=area.yview)
    barx.grid(row=2, column=0, sticky="ew")
    bary.grid(row=1, column=1, sticky="ns")
    area.configure(xscrollcommand=barx.set, yscrollcommand=bary.set)
    area.bind("<ButtonPress-1>", lambda e: area.scan_mark(e.x, e.y))
    area.bind("<B1-Motion>", lambda e: area.scan_dragto(e.x, e.y, gain=1))
    area.bind(
        "<MouseWheel>", lambda e: area.yview_scroll(-1 if e.delta > 0 else 1, "units")
    )
    current = ""
    picture = rendered = None
    zoom = 0

    def display(scale):
        nonlocal rendered, zoom
        if picture is None:
            return
        zoom = scale
        w, h = picture.width(), picture.height()
        if scale == 0:
            pw, ph = max(1, area.winfo_width()), max(1, area.winfo_height())
            step = max(1, (w + pw - 1) // pw, (h + ph - 1) // ph)
            rendered = picture.subsample(step) if step > 1 else picture
        elif scale == 2 and w * h <= 9_000_000:
            rendered = picture.zoom(2)
        else:
            rendered = picture
        area.delete("all")
        x = max(0, (area.winfo_width() - rendered.width()) // 2)
        y = max(0, (area.winfo_height() - rendered.height()) // 2)
        area.create_image(x, y, image=rendered, anchor="nw")
        area.configure(
            scrollregion=(0, 0, rendered.width() + 2 * x, rendered.height() + 2 * y)
        )
        area.xview_moveto(0)
        area.yview_moveto(0)

    for i, text in enumerate(("适应", "原图", "放大")):
        b = button(toolbar, text, lambda s=i: display(s))
        b.pack(side="left", padx=2)
        if i == 2:
            enlarge = b
    label(toolbar, "拖动图片平移", fg=_MUTED, font=detail).pack(side="left", padx=8)
    area.bind("<Configure>", lambda _e: display(0) if zoom == 0 else None)

    # Keep the eight rows accessible on narrow or high-DPI displays.
    panel.columnconfigure(0, weight=1)
    panel.rowconfigure(0, weight=1)
    pane = tk.Canvas(panel, bg="white", highlightthickness=0)
    pane.grid(row=0, column=0, sticky="nsew")
    sb = ttk.Scrollbar(panel, command=pane.yview)
    sb.grid(row=0, column=1, sticky="ns")
    sx = ttk.Scrollbar(panel, orient="horizontal", command=pane.xview)
    sx.grid(row=1, column=0, sticky="ew")
    pane.configure(yscrollcommand=sb.set, xscrollcommand=sx.set)
    form = tk.Frame(pane, bg="white", padx=10, pady=8)
    pane.create_window(0, 0, anchor="nw", window=form)
    form.bind("<Configure>", lambda _e: pane.configure(scrollregion=pane.bbox("all")))
    footer = tk.Frame(win, bg="white", padx=10, pady=8)
    footer.grid(row=3, column=0, sticky="ew")
    status = label(footer, "", font=body, fg=_MUTED)
    status.pack(side="left")
    checked = {k: tk.BooleanVar(win, False) for k in pages}
    included = {
        k: tk.BooleanVar(win, k in prior) for k in pages if k.startswith("army")
    }
    fields, timers, links = {}, {}, {}

    def selected(k):
        return k in _REQUIRED or included[k].get()

    def refresh(*_):
        active = [k for k in pages if selected(k)]
        total = sum(checked[k].get() for k in active)
        status.config(text=f"已核准 {total} / {len(active)} 页     本机复核")
        for k, tab in links.items():
            tag = "✓ " if selected(k) and checked[k].get() else ""
            tab.config(
                text=tag
                + (_PAGES[k] if k not in included else "军队 " + k[4:] + " 分"),
                fg="white" if current == k else _BLUE,
                bg=_BLUE if current == k else "#e7f1f7",
            )

    def invalidate(k):
        checked[k].set(False)
        refresh()

    for kind in pages:
        if kind not in core.FIELDS:
            continue
        source = prior.get(kind, receipt["tables"][kind])
        fields[kind] = []
        for row in source["rows"]:
            values = {}
            for key in ("slot", *core.FIELDS[kind]):
                v = row.get(key)
                values[key] = tk.StringVar(win, str(v) if type(v) is int else "")
                values[key].trace_add("write", lambda *_, k=kind: invalidate(k))
            fields[kind].append(values)
        if kind in included:
            t = source.get("time_s")
            timers[kind] = tk.StringVar(
                win, core.clock(t) if type(t) is int and t >= 0 else ""
            )
            timers[kind].trace_add("write", lambda *_, k=kind: invalidate(k))

    def table(k):
        rows = [{key: var.get() for key, var in row.items()} for row in fields[k]]
        return _table(k, rows, timers[k].get() if k in timers else "")

    def confirm(k):
        if k in fields and checked[k].get():
            try:
                table(k)
            except ValueError as exc:
                checked[k].set(False)
                messagebox.showwarning("尚未核准", str(exc), parent=win)
        refresh()

    def checkline(parent, text, var, action):
        return tk.Checkbutton(
            parent,
            variable=var,
            text=text,
            command=action,
            bg="white",
            font=body,
            fg=_BLUE,
            justify="left",
            anchor="w",
            wraplength=550,
        )

    def person(slot):
        p = people[slot]
        name = p.get("label") or p["name"]
        return name, f"{p['team']} 队 · 席 {p['slot']} · {p['civ']}"

    def roster(parent):
        grid = tk.Frame(parent, bg="white")
        grid.pack(anchor="w", pady=7)
        for j, heading in enumerate(("颜色", "标识", "游戏名称", "分队 / 席位 / 文明")):
            label(grid, heading, font=detail, fg=_MUTED).grid(
                row=0, column=j, sticky="w", padx=4, pady=3
            )
        for i in range(1, 9):
            _, info = person(i)
            label(
                grid, str(i), bg=_COLORS[i - 1], fg="white", width=3, anchor="center"
            ).grid(row=i, column=0, padx=4, pady=3)
            label(grid, people[i].get("label") or "—", wraplength=126).grid(
                row=i, column=1, sticky="w", padx=4
            )
            label(grid, people[i]["name"], font=detail, wraplength=200).grid(
                row=i, column=2, sticky="w", padx=4
            )
            label(grid, info, font=detail, fg=_MUTED).grid(
                row=i, column=3, sticky="w", padx=4
            )

    def edit(parent, k):
        if k in included:
            checkline(
                parent,
                "纳入此时刻的军队价值",
                included[k],
                lambda: (invalidate(k), draw(k)),
            ).pack(anchor="w")
            line = tk.Frame(parent, bg="white")
            line.pack(anchor="w")
            label(line, "画面实际时间").pack(side="left")
            tk.Entry(line, textvariable=timers[k], width=11, font=body).pack(
                side="left", padx=8
            )
            label(
                line, "分:秒 或 时:分:秒    允许偏差 30 秒", font=detail, fg=_MUTED
            ).pack(side="left")
        grid = tk.Frame(parent, bg="white")
        grid.pack(anchor="w", pady=6)
        headings = [
            "行",
            "颜色号",
            "玩家与席位",
            *(core.LABELS[v] for v in core.FIELDS[k]),
        ]
        for j, value in enumerate(headings):
            label(grid, value, font=detail, fg=_MUTED).grid(
                row=0, column=j, padx=3, pady=3
            )
        for i, row in enumerate(fields[k], 1):
            badge = label(grid, str(i), width=2, anchor="center", font=detail)
            badge.grid(row=i, column=0, padx=3, pady=2)
            identity = label(grid, "", width=23, wraplength=165, font=detail)
            identity.grid(row=i, column=2, sticky="w", padx=3, pady=2)
            for j, (name, var) in enumerate(row.items()):
                slot = name == "slot"
                entry = tk.Entry(
                    grid,
                    textvariable=var,
                    width=4 if slot else 8,
                    font=body,
                    justify="center" if slot else "right",
                    relief="solid",
                    bd=1,
                )
                entry.grid(row=i, column=1 if slot else j + 2, padx=3, pady=3, ipady=3)
                if slot:

                    def tint(*_, v=var, item=identity, swatch=badge):
                        n = core.number(v.get(), 8)
                        item.config(
                            text="\n".join(person(n)) if n else "请核对颜色号\n "
                        )
                        swatch.config(bg=_COLORS[n - 1] if n else "#6b7280", fg="white")

                    trace = var.trace_add("write", tint)
                    entry.bind(
                        "<Destroy>",
                        lambda _e, v=var, t=trace: v.trace_remove("write", t),
                    )
                    tint()
        label(
            parent,
            "逐行照图填写颜色号，不按座位或队伍顺序推断。缺失值不可填 0。",
            font=detail,
            fg=_MUTED,
        ).pack(anchor="w", pady=5)

    prompts = {
        "browser": f"已核对局号 {receipt['match']}、八人身份、颜色和分队。",
        "clock": "版本兼容，开局时间正确，回放全程无失步或异常中断。",
        "finish": f"已核对终局时长 {expected}，并确认 {winner} 队获胜。",
        "military": "已核对八人单位击杀和单位损失，未混入建筑、队伍合计。",
        "economy": "已核对八人四资源累计采集，未使用资源库存。",
    }

    def draw(k):
        for child in form.winfo_children():
            child.destroy()
        pane.yview_moveto(0)
        pane.xview_moveto(0)
        label(form, _PAGES[k], font=title).pack(anchor="w", pady=4)
        if k in fields:
            edit(form, k)
        else:
            if k in ("clock", "finish"):
                seconds = receipt["first_s"] if k == "clock" else receipt["end_s"]
                label(
                    form,
                    "识别时间 " + core.clock(seconds) + "    请与左侧画面核对",
                    fg=_MUTED,
                ).pack(anchor="w")
            roster(form)
        if selected(k):
            prompt = prompts.get(
                k,
                "已核对实测时钟及八人的个人存活军队价值，未使用分数、人口或队伍合计。",
            )
            checkline(form, prompt, checked[k], lambda: confirm(k)).pack(
                anchor="w", pady=5
            )
        else:
            label(form, "此页未纳入。无法从图中确认时，请保持未勾选。", fg=_MUTED).pack(
                anchor="w"
            )
        if k == "finish":
            skipped = [
                name[4:]
                for name in core.FIELDS
                if name.startswith("army") and name not in included
            ]
            if skipped:
                label(
                    form,
                    "无完整原图和八行数据，跳过军队价值   "
                    + "、".join(skipped)
                    + " 分钟",
                    fg=_MUTED,
                    font=detail,
                ).pack(anchor="w")

    def show(k):
        nonlocal current, picture, rendered
        try:
            image = tk.PhotoImage(
                master=win, data=_image(folder, receipt, k), format="png"
            )
        except (ValueError, OSError, tk.TclError) as exc:
            checked[k].set(False)
            refresh()
            messagebox.showerror("无法显示原图", str(exc), parent=win)
            return
        current = k
        picture, rendered = image, None
        enlarge.config(
            state="normal"
            if image.width() * image.height() <= 9_000_000
            else "disabled"
        )
        display(0)
        draw(k)
        refresh()

    def save():
        nonlocal completed
        for k in pages:
            if selected(k) and not checked[k].get():
                show(k)
                messagebox.showwarning(
                    "核准未完成", "请检查并确认本页内容。", parent=win
                )
                return
        try:
            tables = {k: table(k) for k in fields if selected(k)}
            if previous and not messagebox.askyesno(
                "更新复核结果", "用本次复核覆盖已有的 review.json？", parent=win
            ):
                return
            _save(folder, raw, rule, people, tables, previous)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            messagebox.showerror("未保存", str(exc), parent=win)
            return
        completed = True
        win.destroy()

    for k in pages:
        links[k] = button(nav, "", lambda v=k: show(v))
        links[k].pack(side="left", padx=3)
    button(footer, "核验并保存", save, True).pack(side="right", padx=4)
    button(
        footer,
        "下一页",
        lambda: (
            show(pages[(pages.index(current) + 1) % len(pages)])
            if current
            else show(pages[0])
        ),
    ).pack(side="right", padx=4)
    button(footer, "取消", win.destroy).pack(side="right", padx=4)
    win.update_idletasks()
    show(pages[0])
    if root is not None:
        win.grab_set()
    win.wait_window()
    return completed
