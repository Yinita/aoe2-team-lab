"""Foreground-only recorded-game runner. No arbitrary macros or process injection."""

import base64
import time
from pathlib import Path

import calibrate
import winui
from core import FIELDS, SCREENS, clock, digest, load, need, number, store, valid_clock

ALLOWED = {
    "captureage.exe",
    "captureagede.exe",
    "captureage.de.exe",
    "captureage-de.exe",
    "aoe2de_s.exe",
    "aoe2de.exe",
    "aoe2de_ms.exe",
}
F7, F8, F9, F12 = 118, 119, 120, 123


def signature(win):
    need(win["exe"] in ALLOWED, "当前前台并非 CaptureAge 或帝国时代 II DE")
    return [win["exe"], win["width"], win["height"]]


def patch(png, box):
    _, _, pixels = winui._scanlines(winui.crop(png, box))
    return pixels[:: max(1, len(pixels) // 4096)]


def marker(png, box):
    data = patch(png, box)
    need(
        max(data) - min(data) > 50 and sum(x > 100 for x in data) > 12,
        "标记太暗或太小，请框选固定文字",
    )
    return {"box": box, "sample": base64.b64encode(data).decode()}


def agrees(png, key):
    ref = base64.b64decode(key["sample"], validate=True)
    b = patch(png, key["box"])
    return len(b) == len(ref) and sum(abs(x - y) for x, y in zip(b, ref)) <= 11 * len(
        ref
    )


def decode_table(ocr, png, kind, layout):
    keys = ("slot", *FIELDS[kind])
    boxes = layout["boxes"]
    need(len(boxes) == len(keys) * 8, "列标定不完整")
    raw = ocr.read(png, boxes)
    need(len(raw) == len(boxes), "OCR 行数不符")
    rows = [
        dict(zip(keys, [number(s) for s in raw[i : i + len(keys)]]))
        for i in range(0, len(raw), len(keys))
    ]
    if sorted([r["slot"] or 0 for r in rows]) != list(range(1, 9)):
        for r in rows:
            r["slot"] = None
    stamp = (
        valid_clock(ocr.read(png, [layout["timer"]])[0])
        if layout.get("timer")
        else None
    )
    return {"rows": rows, "time_s": stamp, "raw": raw}


class Progress:
    def __init__(self, duration):
        self.duration = duration
        self.first = self.last = None
        self.ticks = 0
        self.done = False
        self.last_change = time.monotonic()

    def observe(self, t):
        if t is None or t * 1000 > self.duration + 2000:
            return False
        now = time.monotonic()
        if self.first is None:
            if t > 180:
                return False
            self.first = t
        if self.last is not None:
            if t < self.last or t - self.last > max(40, 25 * (now - self.last_change)):
                return False
            if self.last == t:
                self.done = (
                    self.ticks >= 3
                    and abs(t * 1000 - self.duration) <= 2000
                    and now - self.last_change >= 3
                )
                return True
        self.ticks += 1
        self.last = t
        self.last_change = now
        return True


def guard_stop():
    if winui.pressed(F12):
        raise InterruptedError("F12 已停止")


def pause(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        guard_stop()
        time.sleep(min(0.07, max(0, end - time.monotonic())))


def key_event(keys=(F8,), timeout=900):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        guard_stop()
        for key in keys:
            if winui.pressed(key):
                win = winui.foreground()
                signature(win)
                pos = winui.cursor(win["hwnd"]) if key == F8 else None
                while winui.pressed(key):
                    pause(0.04)
                return key, win, pos
        time.sleep(0.03)
    raise TimeoutError("等待操作超时")


def beep():
    import winsound

    winsound.MessageBeep()


def ready(spec=None, timeout=16):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        guard_stop()
        try:
            win = winui.foreground()
        except RuntimeError:
            pause(0.25)
            continue
        if win["exe"] in ALLOWED and (spec is None or signature(win) == spec):
            return win
        pause(0.25)
    raise RuntimeError("窗口、程序或客户区大小变化，暂停批次")


def frozen(spec):
    win = ready(spec)
    return win, winui.capture(win["hwnd"])


class Session:
    def __init__(self, ocr, profile_path, learn=False):
        self.ocr = ocr
        self.path = Path(profile_path)
        self.learn = learn
        self.config = {} if learn else load(self.path)

    def snap(self, name, png):
        need(name not in self.receipt["proof"], "重复采集同一图证")
        store(self.folder / name, png)
        self.receipt["proof"][name] = digest(png)
        self.write()

    def write(self):
        store(self.folder / "capture.json", self.receipt)

    def learn_actions(self, stage, description):
        if stage == "open_military":
            description += (
                " 如需用 CaptureAge 默认热键打开统计，请把 CA 放到前台并按 F7。"
            )
        calibrate.prompt(
            description
            + "\n逐个把鼠标放到要点的按钮上，按 F8 让程序代点一次。等画面稳定再进行下一步。到目标界面后把鼠标移到空白处按 F9。无需点击时直接按 F9。"
        )
        actions = []
        while True:
            key, w, pos = key_event(
                (F8, F9, F7) if stage == "open_military" else (F8, F9)
            )
            if key == F9:
                break
            need(len(actions) < 12, "单个过程最多 12 步")
            if key == F7:
                need(
                    w["exe"].startswith("captureage"), "仅在 CaptureAge 中发送统计热键"
                )
                actions.append([signature(w), None, None, "statistics"])
                winui.hotkey(w["hwnd"], "ctrl+alt+s")
                pause(0.8)
                continue
            # A replay result row varies by name. That one is guarded by
            # the exact filename OCR in select(). Wait for other buttons.
            extra = None
            if stage != "launch" or actions or self.config.get("search") is None:
                x, y = pos
                bounds = [
                    max(0, x - 29),
                    max(0, y - 12),
                    min(w["width"], x + 30),
                    min(w["height"], y + 13),
                ]
                pause(0.24)
                page = winui.capture(w["hwnd"])
                try:
                    extra = marker(page, bounds)
                except ValueError:
                    bounds = calibrate.region(
                        page, "请框选这个按钮旁的固定图标或文字，用于等待界面就绪"
                    )
                    extra = marker(page, bounds)
                    w = ready(signature(w))
            actions.append([signature(w), *pos, extra])
            winui.click(w["hwnd"], *pos)
            pause(0.45)
        beep()
        if stage == "launch":
            need(actions, "开始回放需要至少一次 F8 代点")
        self.config[stage] = actions
        pause(0.6)
        return w, winui.capture(w["hwnd"])

    def actions(self, stage, description):
        if self.learn:
            return self.learn_actions(stage, description)
        steps = self.config[stage]
        need(len(steps) <= 12, "定位文件异常")
        for spec, x, y, extra in steps:
            w = ready(spec, 90)
            if extra == "statistics":
                need(
                    stage == "open_military" and w["exe"].startswith("captureage"),
                    "统计窗口定位不符",
                )
                winui.hotkey(w["hwnd"], "ctrl+alt+s")
                pause(1.4)
                continue
            if extra:
                winui.move(w["hwnd"], x, y)
                for _ in range(100):
                    pause(0.40)
                    if agrees(winui.capture(w["hwnd"]), extra):
                        break
                else:
                    raise TimeoutError(f"{stage} 按钮未出现，暂停，未点击")
            winui.click(w["hwnd"], x, y)
            pause(1.2)
        pause(0.65)
        return None, None

    def anchor(self, key, win, png, box=None):
        if self.learn:
            self.config[key] = {"window": signature(win), "guard": marker(png, box)}
            return win, png
        a = self.config[key]
        for _ in range(18):
            w, frame = frozen(a["window"])
            if agrees(frame, a["guard"]):
                return w, frame
            pause(0.5)
        raise RuntimeError("未识别到标定的界面 " + key)

    def select(self):
        if self.learn:
            calibrate.prompt(
                "有文件名搜索栏时，移到框中按 F8，由程序搜索。\n"
                "无法搜索文件名时，切到录像浏览器后按 F9。每局手选录像，程序核对局号并从固定播放按钮开始。"
            )
            key, w, pos = key_event((F8, F9))
            screen = winui.capture(w["hwnd"])
            box = calibrate.region(
                screen, "框选录像浏览器固定标题，不要框选搜索内容、动态列表或账号"
            )
            self.anchor("browser", w, screen, box)
            self.config["search"] = pos if key == F8 else None
            w = ready(signature(w))
        else:
            w, _ = self.anchor("browser", None, None)
        if self.config["search"] is None:
            calibrate.prompt(
                f"请手动选中 #{self.mid}，确认选中项显示该局号和固定播放按钮。暂勿播放。移到空白处按 F8。"
            )
            _, current, _ = key_event()
            need(signature(current) == signature(w), "请回到原录像浏览器")
            w, screen = self.anchor_checked()
            self.config["idbox"] = calibrate.region(
                screen, "只框选已选录像的九位数字局号。不可框选搜索框或其他行。"
            )
        else:
            hwnd = w["hwnd"]
            winui.click(hwnd, *self.config["search"])
            pause(0.25)
            winui.hotkey(hwnd, "ctrl+a")
            winui.write_digits(hwnd, self.mid)
            pause(1.5)
            if self.learn:
                screen = winui.capture(hwnd)
                self.config["idbox"] = calibrate.region(
                    screen,
                    "框选结果列表第一行文件名中纯数字的九位局号。不能框搜索框或文件扩展名。",
                )
        for _ in range(10):
            w, screen = self.anchor_checked()
            value = self.ocr.read(screen, [self.config["idbox"]])[0]
            if value.replace(" ", "").strip() == self.mid:
                self.snap("browser.png", screen)
                self.receipt["selected"] = self.mid
                return
            pause(0.6)
        raise RuntimeError(
            "未在录像浏览器中读到正确局号。请刷新、确认文件名可见或用菜单 7 重新定位。"
        )

    def anchor_checked(self):
        browser = self.config["browser"]
        w, screen = frozen(browser["window"])
        need(agrees(screen, browser["guard"]), "录像浏览器标志变化，请重新定位")
        return w, screen

    def watch(self):
        action = (
            "在已选中本局的页面点固定播放按钮，不要再点列表行。"
            if self.config["search"] is None
            else "选择当前唯一录像并开始播放。"
        )
        w, png = self.actions(
            "launch",
            action
            + "如需加速，等回放正常后点击加速按钮。游戏时钟可见并开始走动后按 F9。遇到不兼容提示请按 F12 停止。",
        )
        start_frame = time.monotonic()
        if self.learn:
            self.config["clock"] = {
                "window": signature(w),
                "box": calibrate.region(
                    png, "框选正在走动的游戏时钟，保留小时、分、秒，不带速度倍数"
                ),
            }
        layout = self.config["clock"]
        progress = Progress(self.rule["duration_ms"])
        begin = time.monotonic()
        last_label = -1
        if self.learn:
            t = valid_clock(self.ocr.read(png, [layout["box"]])[0])
            need(
                progress.observe(t),
                "首个时钟需为有效开局（不超过 3 分钟）。首次不要过早加速。",
            )
            progress.last_change = start_frame
            self.receipt["first_s"] = t
            self.snap("clock.png", png)
        while True:
            guard_stop()
            if time.monotonic() - progress.last_change > 120:
                raise TimeoutError(
                    "120 秒未读到时钟推进。检查版本、失步、前台和时钟区域。"
                )
            if time.monotonic() - begin > self.rule["duration_ms"] / 500 + 300:
                raise TimeoutError("超出回放时间上限")
            w = ready(layout["window"], 90 if progress.first is None else 12)
            try:
                screen = winui.capture(w["hwnd"])
            except RuntimeError:
                if progress.first is not None:
                    raise
                pause(0.5)
                continue
            t = valid_clock(self.ocr.read(screen, [layout["box"]])[0])
            if progress.observe(t):
                if "clock.png" not in self.receipt["proof"]:
                    self.receipt["first_s"] = progress.first
                    self.snap("clock.png", screen)
                if t // 60 != last_label:
                    print(
                        f"#{self.mid}　{clock(t)} / {clock(self.rule['duration_ms'] // 1000)}",
                        flush=True,
                    )
                    last_label = t // 60
                if progress.done:
                    self.receipt.update(
                        first_s=progress.first, end_s=t, ticks=progress.ticks
                    )
                    break
            pause(0.65)
        if self.learn:
            calibrate.prompt(
                "确认录像已经正常结束、无失步并显示终局面板。将鼠标移到空白处，按 F8 截取终局标志。"
            )
            _, w, _ = key_event()
            screen = winui.capture(w["hwnd"])
            box = calibrate.region(
                screen,
                "框选仅正常结束时出现的静态图标或标题。不要包含胜者、动态时钟或比分",
            )
            self.anchor("finished", w, screen, box)
        else:
            _, screen = self.anchor("finished", None, None)
        self.snap("finish.png", screen)

    def table(self, kind):
        army = kind.startswith("army")
        stage = "open_" + kind
        desc = "打开" + SCREENS[kind] + "，确保八人都在同一屏。"
        if army:
            desc = "打开显示每名选手军队资源价值的时序图。标题和整条时间轴都要可见。不要使用队伍合计、军队数量、总分或杀敌价值。"
        w, screen = self.actions(stage, desc)
        if army:
            if self.learn:
                axis = calibrate.mark(
                    screen,
                    "时间轴（线性，完整全局）",
                    [
                        ("点图表 0:00 的位置，纵坐标放在可悬停处", True),
                        ("点图表结束时间的最右端", True),
                    ],
                )
                need(axis[1][0] > axis[0][0] + 50, "图表宽度不足")
                self.config["axis_" + kind] = {"points": axis, "window": signature(w)}
            axis = self.config["axis_" + kind]
            (x, y), (right, _) = axis["points"]
            target = int(kind[4:]) * 60000
            w = ready(axis["window"])
            winui.move(
                w["hwnd"], round(x + (right - x) * target / self.rule["duration_ms"]), y
            )
            pause(0.8)
            screen = winui.capture(w["hwnd"])
        if self.learn:
            box, layout = calibrate.grid(screen, kind)
            self.config[kind] = layout
            self.anchor("tab_" + kind, w, screen, box)
        else:
            w, screen = self.anchor("tab_" + kind, None, None)
        if army:
            screen = self.nearest_sample(w, kind, screen, x, right, y, target // 1000)
        self.snap(kind + ".png", screen)
        self.receipt["tables"][kind] = decode_table(
            self.ocr, screen, kind, self.config[kind]
        )
        self.write()

    def nearest_sample(self, w, kind, screen, x, right, y, target):
        # Do not assign the requested timestamp. Keep the best *actual*
        # tooltip and store its observed clock, even if off by one second.
        timer = self.config[kind]["timer"]
        best = screen
        best_error = 31
        step = (right - x) * 1000 / self.rule["duration_ms"]
        pos = round(x + step * target)
        visited = {pos}
        for _ in range(4):
            stamp = valid_clock(self.ocr.read(screen, [timer])[0])
            if stamp is None or abs(stamp - target) > 30:
                break
            if abs(stamp - target) < best_error:
                best, best_error = screen, abs(stamp - target)
            if best_error == 0:
                break
            delta = round((target - stamp) * step) or (1 if stamp < target else -1)
            pos += delta
            if not x <= pos <= right or pos in visited:
                break
            visited.add(pos)
            winui.move(w["hwnd"], pos, y)
            pause(0.48)
            screen = winui.capture(w["hwnd"])
            if not agrees(screen, self.config["tab_" + kind]["guard"]):
                break
        return best

    def run(self, mid, rule, folder):
        self.mid, self.rule, self.folder = mid, rule, Path(folder)
        self.folder.mkdir(parents=True, exist_ok=False)
        self.receipt = {
            "match": mid,
            "replay": rule["sha256"],
            "build": rule["build"],
            "duration_ms": rule["duration_ms"],
            "status": "running",
            "tables": {},
            "proof": {},
            "ocr": self.ocr.backend,
        }
        self.write()
        try:
            self.select()
            self.watch()
            for kind in ("military", "economy"):
                self.table(kind)
            if self.learn:
                self.config["army"] = calibrate.yes(
                    "当前界面能否在同一张线性全局图中看到八人各自的存活军队资源价值和悬停时钟？\n不支持、看不到或无法确认口径时选「否」，保留空值。"
                )
            if self.config["army"]:
                for kind in ("army20", "army30"):
                    if rule["duration_ms"] >= int(kind[4:]) * 60000:
                        if not self.learn and kind not in self.config:
                            print("跳过未标定的可选时点", kind)
                            continue
                        try:
                            self.table(kind)
                        except (RuntimeError, ValueError, TimeoutError) as e:
                            self.receipt["army_warning"] = str(e)
                            self.receipt["status"] = "captured"
                            self.write()
                            raise
            self.receipt["status"] = "captured"
            self.write()
            self.actions(
                "back", "关闭统计面板，停止观看，回到原录像浏览器。请勿退出游戏。"
            )
            if self.learn:
                self.learn = False
                self.anchor("browser", None, None)
                store(self.path, self.config)
            else:
                self.anchor("browser", None, None)
            return self.receipt
        except Exception as exc:
            if self.receipt["status"] != "captured":
                self.receipt["status"] = "failed"
            self.receipt["error"] = str(exc)[:300]
            self.write()
            if self.learn:
                store(self.folder / "layout-partial.json", self.config)
            raise
