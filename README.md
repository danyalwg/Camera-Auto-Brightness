# Camera Auto Brightness

## Webcam-Based Adaptive Display Brightness for Windows

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?style=flat-square&logo=python)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078d4?style=flat-square&logo=windows)
![Privacy](https://img.shields.io/badge/Privacy-Local%20Processing-49d17d?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-f7b731?style=flat-square)

**Camera Auto Brightness** is a lightweight Windows tray application that turns a laptop webcam into an ambient-light sensor. It briefly samples the selected camera, estimates the surrounding light level, maps that reading to a comfortable display-brightness range, and applies smooth hardware brightness transitions automatically.

The application is intended for Windows laptops that support software brightness control but do not include a dedicated ambient-light sensor.

---

## Table of Contents

- [Why This Project Exists](#why-this-project-exists)
- [Main Features](#main-features)
- [How It Works](#how-it-works)
- [Privacy Design](#privacy-design)
- [Installation](#installation)
- [Using the Application](#using-the-application)
- [Settings](#settings)
- [Build From Source](#build-from-source)
- [Project Structure](#project-structure)
- [Validation Performed](#validation-performed)
- [Troubleshooting](#troubleshooting)
- [Known Limitations](#known-limitations)

---

## Why This Project Exists

Many Windows laptops expose display brightness through WMI but lack a physical ambient-light sensor. Windows therefore cannot automatically react when the user moves between a dark room, normal indoor lighting, and a bright environment.

This project provides that missing behavior by using the existing front camera as a local light sensor. It runs quietly from the notification area and provides a compact dashboard instead of requiring a full application window to remain open.

## Main Features

- Uses a selected Windows camera as an ambient-light sensor.
- Smoothly adjusts real display brightness instead of drawing a dim overlay.
- Compact dark-themed dashboard with live light and brightness values.
- One-click pause/resume control from the tray or dashboard.
- Configurable minimum and maximum brightness limits.
- Adjustable sensitivity, sample interval, and change threshold.
- Exponential smoothing to avoid sudden brightness jumps.
- Prevents overlapping camera reads when a manual measurement is requested.
- Releases the camera after every reading to reduce conflicts with meeting apps.
- Starts automatically with Windows when enabled.
- Processes every frame locally in memory.
- Packages as a single standalone Windows executable.

## How It Works

1. The application briefly opens the configured camera.
2. Several low-resolution frames are read while camera exposure settles.
3. The final frame is converted to grayscale and its average luminance is calculated.
4. Exponential smoothing reduces rapid changes between readings.
5. A gamma curve maps camera luminance to the configured brightness range.
6. The current display brightness is read through Windows.
7. If the difference exceeds the configured threshold, the display fades smoothly to the new value.
8. The camera is released and the application waits for the next interval.

## Privacy Design

Camera frames are processed only in memory. The application does not:

- save photographs or video;
- transmit camera data over the network;
- use cloud inference or analytics;
- include telemetry or advertising.

Windows may briefly show its camera privacy indicator during each measurement. This is expected and makes camera access visible to the user.

## Installation

Download `CameraAutoBrightness.exe` from the repository's latest GitHub release and run it. The application appears as a sun icon in the Windows notification area.

On first launch, Windows may display a SmartScreen warning because community builds are not code-signed. Review the publisher information and choose **Run anyway** only if the executable was downloaded from this repository.

## Using the Application

- **Left-click the tray icon** to open the compact controls dashboard.
- **Right-click the tray icon** for the full context menu.
- Select **Auto brightness** to pause or resume automatic adjustment.
- Select **Measure now** to request an immediate camera reading.
- Open **Settings** to calibrate the response for the laptop and room.
- Select **Exit** to stop camera access and close the application.

## Settings

| Setting | Purpose |
|---|---|
| Camera | Selects the Windows camera index. The built-in webcam is usually `0`. |
| Minimum brightness | Prevents the display from becoming uncomfortably dim. |
| Maximum brightness | Caps brightness to reduce glare and power use. |
| Sensitivity | Controls how strongly camera luminance affects brightness. |
| Check every | Sets the number of seconds between readings. |
| Change threshold | Ignores small differences that would cause unnecessary adjustments. |
| Start with Windows | Launches the tray application after sign-in. |

## Build From Source

### Requirements

- Windows 10 or Windows 11
- Python 3.10 or newer
- PowerShell

### Build Steps

```powershell
git clone https://github.com/danyalwg/Camera-Auto-Brightness.git
cd Camera-Auto-Brightness
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

The build script creates an isolated virtual environment, installs pinned dependencies, generates the application icon, and packages the standalone executable at:

```text
dist\CameraAutoBrightness.exe
```

To run directly from source:

```powershell
python -m pip install -r requirements.txt
python camera_auto_brightness.py
```

## Project Structure

```text
Camera-Auto-Brightness/
├── assets/
│   ├── camera-auto-brightness.ico
│   └── camera-auto-brightness.png
├── camera_auto_brightness.py
├── generate_assets.py
├── build.ps1
├── requirements.txt
├── LICENSE
└── README.md
```

## Validation Performed

The current Windows build has been validated for:

- camera discovery and frame capture through DirectShow;
- built-in laptop brightness discovery through WMI;
- live brightness reads and smooth brightness writes;
- automatic camera release after sampling;
- tray icon startup and left-click dashboard behavior;
- pause/resume state persistence;
- Windows sign-in startup registration;
- standalone PyInstaller launch without a Python installation.

## Troubleshooting

### The Camera Is Busy

Another application may have exclusive access to the webcam. Close the camera application or video call, then choose **Measure now**. The app also retries automatically.

### The Wrong Camera Is Used

Open **Settings** and change the camera number. The integrated laptop camera is usually camera `0`.

### Brightness Does Not Change

- Confirm Windows exposes a normal brightness slider for the display.
- On an external monitor, enable DDC/CI in the monitor's physical menu.
- Some docks and display adapters do not forward DDC/CI commands.
- Review `%LOCALAPPDATA%\CameraAutoBrightness\app.log` for the latest error.

### Brightness Is Too Low or Too High

Adjust the minimum and maximum brightness limits first. Then tune sensitivity in small increments.

## Known Limitations

- A webcam is not a calibrated lux sensor; values are relative rather than physical lux measurements.
- Camera auto-exposure can reduce sensitivity to very gradual lighting changes.
- The webcam cannot always be sampled while another application holds exclusive access.
- External-monitor control depends on DDC/CI hardware, cable, dock, and driver support.
- The current release applies one target brightness across detected displays.

## License

Released under the [MIT License](LICENSE).
