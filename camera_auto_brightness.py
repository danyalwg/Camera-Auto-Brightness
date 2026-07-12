from __future__ import annotations

import json
import math
import os
import sys
import threading
import time
import tkinter as tk
import winreg
from dataclasses import asdict, dataclass
from pathlib import Path
from tkinter import messagebox

import cv2
import pystray
import screen_brightness_control as sbc
from PIL import Image, ImageDraw


APP_NAME = "Camera Auto Brightness"
APP_VERSION = "1.1.1"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
COLORS = {
    "bg": "#0f1115",
    "surface": "#181b21",
    "surface_2": "#22262e",
    "border": "#303641",
    "text": "#f5f7fa",
    "muted": "#9aa3b2",
    "accent": "#f7b731",
    "accent_hover": "#ffc857",
    "success": "#49d17d",
}


def app_data_dir() -> Path:
    path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "CameraAutoBrightness"
    path.mkdir(parents=True, exist_ok=True)
    return path


CONFIG_PATH = app_data_dir() / "settings.json"
LOG_PATH = app_data_dir() / "app.log"


@dataclass
class Settings:
    enabled: bool = True
    camera_index: int = 0
    minimum_brightness: int = 15
    maximum_brightness: int = 100
    sensitivity: float = 1.0
    sample_interval: int = 8
    smoothing: float = 0.25
    change_threshold: int = 3
    start_with_windows: bool = True

    @classmethod
    def load(cls) -> "Settings":
        if not CONFIG_PATH.exists():
            return cls()
        try:
            values = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            allowed = cls.__dataclass_fields__.keys()
            return cls(**{key: value for key, value in values.items() if key in allowed})
        except Exception as exc:
            log(f"Could not load settings: {exc}")
            return cls()

    def save(self) -> None:
        CONFIG_PATH.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


def log(message: str) -> None:
    try:
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")
    except Exception:
        pass


def executable_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    return f'"{sys.executable}" "{Path(__file__).resolve()}"'


def set_startup(enabled: bool) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, executable_command())
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass


def startup_is_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
            return value == executable_command()
    except FileNotFoundError:
        return False


def make_icon(enabled: bool = True, size: int = 64) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    scale = size / 64
    color = (247, 183, 49, 255) if enabled else (130, 135, 145, 255)
    draw.ellipse(tuple(int(v * scale) for v in (17, 17, 47, 47)), fill=color)
    for angle in range(0, 360, 45):
        radians = math.radians(angle)
        x1, y1 = 32 + 20 * math.cos(radians), 32 + 20 * math.sin(radians)
        x2, y2 = 32 + 28 * math.cos(radians), 32 + 28 * math.sin(radians)
        draw.line(tuple(int(v * scale) for v in (x1, y1, x2, y2)), fill=color, width=max(2, int(5 * scale)))
    return image


class AutoBrightnessApp:
    def __init__(self) -> None:
        self.settings = Settings.load()
        self.settings.start_with_windows = startup_is_enabled() or self.settings.start_with_windows
        self.stop_event = threading.Event()
        self.wake_event = threading.Event()
        self.lock = threading.RLock()
        self.measurement_lock = threading.Lock()
        self.filtered_light: float | None = None
        self.last_light: int | None = None
        self.last_brightness: int | None = None
        self.last_status = "Starting..."
        self.last_update = "Not measured yet"
        self.controls_open = False
        self.settings_open = False
        self.ui_root: tk.Tk | None = None
        self.icon = pystray.Icon(APP_NAME, make_icon(self.settings.enabled), APP_NAME)
        self.icon.menu = self.build_menu()

    def build_menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem("Open controls", self.open_controls, default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Auto brightness", self.toggle_enabled, checked=lambda _: self.settings.enabled),
            pystray.MenuItem("Measure now", self.adjust_now),
            pystray.MenuItem("Settings...", self.open_settings),
            pystray.MenuItem("Start with Windows", self.toggle_startup, checked=lambda _: startup_is_enabled()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda _: self.last_status, None, enabled=False),
            pystray.MenuItem("Exit", self.exit_app),
        )

    def update_menu(self) -> None:
        self.icon.icon = make_icon(self.settings.enabled)
        self.icon.update_menu()

    def open_controls(self, icon=None, item=None) -> None:
        with self.lock:
            if self.controls_open:
                return
            self.controls_open = True
        if self.ui_root is not None:
            self.ui_root.after(0, self._controls_window)

    def _controls_window(self) -> None:
        try:
            root = tk.Toplevel(self.ui_root)
            root.title(APP_NAME)
            root.resizable(False, False)
            root.attributes("-topmost", True)
            root.configure(bg=COLORS["bg"])
            width, height = 390, 470
            root.geometry(f"{width}x{height}+{root.winfo_screenwidth() - width - 18}+{root.winfo_screenheight() - height - 70}")
            panel = tk.Frame(root, bg=COLORS["bg"], padx=22, pady=20)
            panel.pack(fill="both", expand=True)

            header = tk.Frame(panel, bg=COLORS["bg"])
            header.pack(fill="x")
            tk.Label(header, text="SUN", bg=COLORS["accent"], fg="#111318", font=("Segoe UI Semibold", 8), padx=8, pady=8).pack(side="left", padx=(0, 12))
            title_box = tk.Frame(header, bg=COLORS["bg"])
            title_box.pack(side="left")
            tk.Label(title_box, text=APP_NAME, bg=COLORS["bg"], fg=COLORS["text"], font=("Segoe UI Semibold", 14)).pack(anchor="w")
            tk.Label(title_box, text=f"Adaptive camera lighting  |  v{APP_VERSION}", bg=COLORS["bg"], fg=COLORS["muted"], font=("Segoe UI", 8)).pack(anchor="w")

            state_text = tk.StringVar()
            status_text = tk.StringVar(value=self.last_status)
            light_text = tk.StringVar(value="--%")
            brightness_text = tk.StringVar(value="--%")
            update_text = tk.StringVar(value=self.last_update)

            status_card = tk.Frame(panel, bg=COLORS["surface"], highlightbackground=COLORS["border"], highlightthickness=1, padx=15, pady=13)
            status_card.pack(fill="x", pady=(20, 12))
            status_row = tk.Frame(status_card, bg=COLORS["surface"])
            status_row.pack(fill="x")
            status_dot = tk.Label(status_row, text="●", bg=COLORS["surface"], fg=COLORS["success"], font=("Segoe UI", 10))
            status_dot.pack(side="left")
            tk.Label(status_row, textvariable=status_text, bg=COLORS["surface"], fg=COLORS["text"], font=("Segoe UI Semibold", 9), wraplength=300, justify="left").pack(side="left", padx=(7, 0))
            tk.Label(status_card, textvariable=update_text, bg=COLORS["surface"], fg=COLORS["muted"], font=("Segoe UI", 8)).pack(anchor="w", pady=(5, 0))

            metrics = tk.Frame(panel, bg=COLORS["bg"])
            metrics.pack(fill="x", pady=(0, 12))
            for label, variable, pad in (("Ambient light", light_text, (0, 6)), ("Brightness", brightness_text, (6, 0))):
                card = tk.Frame(metrics, bg=COLORS["surface"], highlightbackground=COLORS["border"], highlightthickness=1, padx=14, pady=13)
                card.pack(side="left", expand=True, fill="both", padx=pad)
                tk.Label(card, text=label.upper(), bg=COLORS["surface"], fg=COLORS["muted"], font=("Segoe UI Semibold", 7)).pack(anchor="w")
                tk.Label(card, textvariable=variable, bg=COLORS["surface"], fg=COLORS["text"], font=("Segoe UI Semibold", 19)).pack(anchor="w", pady=(4, 0))

            def refresh() -> None:
                if not root.winfo_exists():
                    return
                state_text.set("Auto brightness is on" if self.settings.enabled else "Auto brightness is paused")
                status_text.set(self.last_status)
                light_text.set("--%" if self.last_light is None else f"{self.last_light}%")
                brightness_text.set("--%" if self.last_brightness is None else f"{self.last_brightness}%")
                update_text.set(self.last_update)
                toggle.configure(bg=COLORS["accent"] if self.settings.enabled else COLORS["surface_2"], fg="#111318" if self.settings.enabled else COLORS["text"])
                status_dot.configure(fg=COLORS["success"] if self.settings.enabled else COLORS["muted"])
                root.after(1000, refresh)

            toggle = tk.Button(panel, textvariable=state_text, command=self.toggle_enabled, bg=COLORS["accent"], fg="#111318", activebackground=COLORS["accent_hover"], relief="flat", font=("Segoe UI Semibold", 10), padx=12, pady=10, cursor="hand2", borderwidth=0)
            toggle.pack(fill="x")
            buttons = tk.Frame(panel, bg=COLORS["bg"])
            buttons.pack(fill="x", pady=(12, 0))
            tk.Button(buttons, text="Measure now", command=self.adjust_now, bg=COLORS["surface_2"], fg=COLORS["text"], activebackground=COLORS["border"], activeforeground=COLORS["text"], relief="flat", pady=8, cursor="hand2", borderwidth=0).pack(side="left", expand=True, fill="x", padx=(0, 6))

            def show_settings() -> None:
                close()
                self.open_settings()

            tk.Button(buttons, text="Settings", command=show_settings, bg=COLORS["surface_2"], fg=COLORS["text"], activebackground=COLORS["border"], activeforeground=COLORS["text"], relief="flat", pady=8, cursor="hand2", borderwidth=0).pack(side="left", expand=True, fill="x", padx=(6, 0))
            tk.Label(panel, text="PRIVATE BY DESIGN", bg=COLORS["bg"], fg=COLORS["muted"], font=("Segoe UI Semibold", 7)).pack(anchor="w", pady=(18, 3))
            tk.Label(panel, text="Frames are processed in memory and never saved or uploaded.", bg=COLORS["bg"], fg=COLORS["muted"], font=("Segoe UI", 8), wraplength=330, justify="left").pack(anchor="w")

            def close() -> None:
                with self.lock:
                    self.controls_open = False
                root.destroy()

            root.protocol("WM_DELETE_WINDOW", close)
            root.bind("<Escape>", lambda _: close())
            refresh()
        except Exception as exc:
            log(f"Controls window failed: {exc}")
            with self.lock:
                self.controls_open = False

    def toggle_enabled(self, icon=None, item=None) -> None:
        with self.lock:
            self.settings.enabled = not self.settings.enabled
            self.settings.save()
            self.last_status = "Automatic adjustment enabled" if self.settings.enabled else "Automatic adjustment paused"
            self.last_update = "Waiting for next reading" if self.settings.enabled else "Camera access stopped"
        self.wake_event.set()
        self.update_menu()

    def toggle_startup(self, icon=None, item=None) -> None:
        enabled = not startup_is_enabled()
        try:
            set_startup(enabled)
            self.settings.start_with_windows = enabled
            self.settings.save()
            self.last_status = "Starts with Windows" if enabled else "Windows startup disabled"
        except Exception as exc:
            self.last_status = "Could not change startup setting"
            log(f"Startup setting failed: {exc}")
        self.update_menu()

    def adjust_now(self, icon=None, item=None) -> None:
        threading.Thread(target=self.measure_and_adjust, daemon=True).start()

    def capture_light(self) -> float:
        camera = cv2.VideoCapture(int(self.settings.camera_index), cv2.CAP_DSHOW)
        if not camera.isOpened():
            camera.release()
            raise RuntimeError(f"Camera {self.settings.camera_index} could not be opened")
        try:
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, 320)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 240)
            frame = None
            for _ in range(8):
                ok, candidate = camera.read()
                if ok:
                    frame = candidate
                time.sleep(0.04)
            if frame is None:
                raise RuntimeError("Camera returned no image")
            return float(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).mean()) / 255.0
        finally:
            camera.release()

    def light_to_brightness(self, light: float) -> int:
        normalized = max(0.0, min(1.0, light * float(self.settings.sensitivity)))
        curved = normalized ** 0.65
        low, high = int(self.settings.minimum_brightness), int(self.settings.maximum_brightness)
        return round(low + curved * (high - low))

    def measure_and_adjust(self) -> None:
        if not self.settings.enabled or not self.measurement_lock.acquire(blocking=False):
            return
        try:
            self.last_status = "Measuring ambient light..."
            light = self.capture_light()
            alpha = float(self.settings.smoothing)
            self.filtered_light = light if self.filtered_light is None else alpha * light + (1 - alpha) * self.filtered_light
            target = self.light_to_brightness(self.filtered_light)
            values = sbc.get_brightness()
            current = round(sum(values) / len(values))
            self.last_light = round(light * 100)
            if abs(target - current) >= int(self.settings.change_threshold):
                sbc.fade_brightness(target, start=current, increment=2, interval=0.03)
                self.last_brightness = target
                self.last_status = "Brightness adjusted automatically"
            else:
                self.last_brightness = current
                self.last_status = "Brightness is already comfortable"
            self.last_update = f"Updated at {time.strftime('%I:%M:%S %p').lstrip('0')}"
            log(f"Light {self.last_light}% -> brightness {self.last_brightness}%")
        except Exception as exc:
            text = str(exc)
            self.last_status = "Camera is busy" if "opened" in text.lower() else f"Needs attention: {text[:38]}"
            self.last_update = "Will retry automatically"
            log(f"Adjustment failed: {exc}")
        finally:
            self.measurement_lock.release()
        self.update_menu()

    def worker(self) -> None:
        while not self.stop_event.is_set():
            if self.settings.enabled:
                self.measure_and_adjust()
            self.wake_event.wait(max(3, int(self.settings.sample_interval)))
            self.wake_event.clear()

    def open_settings(self, icon=None, item=None) -> None:
        with self.lock:
            if self.settings_open:
                return
            self.settings_open = True
        if self.ui_root is not None:
            self.ui_root.after(0, self._settings_window)

    def _settings_window(self) -> None:
        try:
            root = tk.Toplevel(self.ui_root)
            root.title(f"{APP_NAME} - Settings")
            root.geometry("480x555")
            root.resizable(False, False)
            root.attributes("-topmost", True)
            root.configure(bg=COLORS["bg"])
            frame = tk.Frame(root, bg=COLORS["bg"], padx=28, pady=24)
            frame.pack(fill="both", expand=True)
            tk.Label(frame, text="Settings", bg=COLORS["bg"], fg=COLORS["text"], font=("Segoe UI Semibold", 18)).pack(anchor="w")
            tk.Label(frame, text="Tune how camera light maps to your display.", bg=COLORS["bg"], fg=COLORS["muted"], font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 18))

            variables = {
                "camera_index": tk.IntVar(value=self.settings.camera_index),
                "minimum_brightness": tk.IntVar(value=self.settings.minimum_brightness),
                "maximum_brightness": tk.IntVar(value=self.settings.maximum_brightness),
                "sensitivity": tk.DoubleVar(value=self.settings.sensitivity),
                "sample_interval": tk.IntVar(value=self.settings.sample_interval),
                "change_threshold": tk.IntVar(value=self.settings.change_threshold),
            }
            rows = [
                ("Camera", "Which Windows camera should be sampled", "camera_index", 0, 10),
                ("Minimum brightness", "Never dim below this percentage", "minimum_brightness", 1, 100),
                ("Maximum brightness", "Never brighten above this percentage", "maximum_brightness", 1, 100),
                ("Sensitivity", "Higher values react more strongly", "sensitivity", 0.2, 3.0),
                ("Check every", "Seconds between light readings", "sample_interval", 3, 120),
                ("Change threshold", "Ignore tiny brightness differences", "change_threshold", 1, 20),
            ]
            form = tk.Frame(frame, bg=COLORS["surface"], highlightbackground=COLORS["border"], highlightthickness=1, padx=18, pady=9)
            form.pack(fill="x")
            for label, hint, key, minimum, maximum in rows:
                row = tk.Frame(form, bg=COLORS["surface"], pady=7)
                row.pack(fill="x")
                labels = tk.Frame(row, bg=COLORS["surface"])
                labels.pack(side="left")
                tk.Label(labels, text=label, bg=COLORS["surface"], fg=COLORS["text"], font=("Segoe UI Semibold", 9)).pack(anchor="w")
                tk.Label(labels, text=hint, bg=COLORS["surface"], fg=COLORS["muted"], font=("Segoe UI", 7)).pack(anchor="w")
                tk.Spinbox(row, from_=minimum, to=maximum, textvariable=variables[key], width=7, increment=0.1 if key == "sensitivity" else 1, bg=COLORS["surface_2"], fg=COLORS["text"], buttonbackground=COLORS["border"], insertbackground=COLORS["text"], relief="flat", font=("Segoe UI", 9)).pack(side="right", ipady=5)

            startup_value = tk.BooleanVar(value=startup_is_enabled())
            tk.Checkbutton(frame, text="Start automatically when I sign in to Windows", variable=startup_value, bg=COLORS["bg"], fg=COLORS["text"], activebackground=COLORS["bg"], activeforeground=COLORS["text"], selectcolor=COLORS["surface_2"], font=("Segoe UI", 9)).pack(anchor="w", pady=(16, 4))
            tk.Label(frame, text="The camera privacy indicator may briefly turn on during each reading.", bg=COLORS["bg"], fg=COLORS["muted"], font=("Segoe UI", 8)).pack(anchor="w")

            def close() -> None:
                with self.lock:
                    self.settings_open = False
                root.destroy()

            def save() -> None:
                try:
                    if variables["minimum_brightness"].get() >= variables["maximum_brightness"].get():
                        raise ValueError("Maximum brightness must be higher than minimum brightness.")
                    with self.lock:
                        for key, variable in variables.items():
                            setattr(self.settings, key, variable.get())
                        set_startup(startup_value.get())
                        self.settings.start_with_windows = startup_value.get()
                        self.settings.save()
                        self.filtered_light = None
                    self.last_status = "Settings saved"
                    self.last_update = "Waiting for a fresh reading"
                    self.wake_event.set()
                    close()
                    self.update_menu()
                except Exception as exc:
                    messagebox.showerror(APP_NAME, str(exc), parent=root)

            buttons = tk.Frame(frame, bg=COLORS["bg"])
            buttons.pack(fill="x", pady=(18, 0))
            tk.Button(buttons, text="Cancel", command=close, bg=COLORS["surface_2"], fg=COLORS["text"], activebackground=COLORS["border"], activeforeground=COLORS["text"], relief="flat", padx=18, pady=8).pack(side="right", padx=(8, 0))
            tk.Button(buttons, text="Save changes", command=save, bg=COLORS["accent"], fg="#111318", activebackground=COLORS["accent_hover"], relief="flat", padx=18, pady=8, font=("Segoe UI Semibold", 9)).pack(side="right")
            root.protocol("WM_DELETE_WINDOW", close)
            root.bind("<Escape>", lambda _: close())
        except Exception as exc:
            log(f"Settings window failed: {exc}")
            with self.lock:
                self.settings_open = False

    def exit_app(self, icon=None, item=None) -> None:
        self.stop_event.set()
        self.wake_event.set()
        self.icon.stop()
        if self.ui_root is not None:
            self.ui_root.after(0, self.ui_root.destroy)

    def run(self) -> None:
        if self.settings.start_with_windows and not startup_is_enabled():
            try:
                set_startup(True)
            except Exception as exc:
                log(f"Initial startup registration failed: {exc}")
        self.ui_root = tk.Tk()
        self.ui_root.withdraw()
        self.icon.run_detached()
        threading.Thread(target=self.worker, daemon=True).start()
        self.ui_root.mainloop()


if __name__ == "__main__":
    try:
        AutoBrightnessApp().run()
    except Exception as error:
        log(f"Fatal error: {error}")
        raise
