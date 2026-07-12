from pathlib import Path

from camera_auto_brightness import make_icon


assets = Path(__file__).resolve().parent / "assets"
assets.mkdir(exist_ok=True)
icon = make_icon(True, 256)
icon.save(assets / "camera-auto-brightness.png")
icon.save(assets / "camera-auto-brightness.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
