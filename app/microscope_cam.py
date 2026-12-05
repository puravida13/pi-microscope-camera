#!/usr/bin/env python3
"""
Microscope camera app - Raspberry Pi 5 (or 4) + HQ Camera + touchscreen.

Full-screen live preview with big touch buttons:
  REC    - start/stop 1080p30 H.264 recording to an .mp4 file on the SD card
  STREAM - start/stop sending the live feed to the network for OBS
           (published through MediaMTX at rtsp://<pi-ip>:8554/microscope)
  SNAP   - take a photo (full 12 MP when idle, a 1080p frame while
           recording or streaming)
  LAPSE  - time-lapse: pick the interval and when it stops (or stop it by
           hand); photos go to ~/Videos/microscope/timelapse_<date>/ and an
           .mp4 is built automatically when it ends
  CAM    - camera settings panel: auto/manual exposure, brightness,
           flicker fix, shutter, gain and white balance. Changes apply live
           and are remembered in ~/.config/microscope_cam.json
  EXIT   - close the app

REC and STREAM can run at the same time; both share one H.264 encoder.
Files are saved to ~/Videos/microscope/

Options:
  --no-gl      use the software preview (try this if the preview is black)
  --windowed   run in a window instead of full screen (handy over VNC)
"""

import argparse
import json
import math
import os
import shutil
import subprocess
import socket
import sys
import time
import traceback
from datetime import datetime

from PyQt5.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QLabel,
                             QPushButton, QSlider, QStackedWidget, QVBoxLayout,
                             QWidget)

from picamera2 import Picamera2
from picamera2.encoders import H264Encoder
from picamera2.outputs import FfmpegOutput

# ---- Settings you might want to change -------------------------------------
SAVE_DIR = os.path.expanduser("~/Videos/microscope")
VIDEO_SIZE = (1920, 1080)   # 1080p30: Pi 4 hardware encoder limit, easy for Pi 5
FPS = 30
BITRATE = 12_000_000        # 12 Mbit/s: ~5.4 GB per hour on SD, easy on Wi-Fi
PANEL_WIDTH = 150           # width of the button column, in pixels
MIN_FREE_GB = 1.0           # refuse to start / auto-stop below this much free space

# Streaming: the app pushes to MediaMTX running on the Pi itself, and OBS
# pulls from MediaMTX. That way OBS can connect/disconnect at any time.
STREAM_PATH = "microscope"
STREAM_PORT = 8554
STREAM_PUSH_URL = f"rtsp://localhost:{STREAM_PORT}/{STREAM_PATH}"

# Camera settings panel
SETTINGS_FILE = os.path.expanduser("~/.config/microscope_cam.json")
SETTINGS_PANEL_WIDTH = 380  # the button column widens to this while CAM is open
SHUTTER_MIN_US = 100        # 1/10000 s
SHUTTER_MAX_US = 33000      # ~1/30 s, the longest exposure possible at 30 fps
SHUTTER_STEPS = 200         # slider resolution (log scale)
DEFAULT_CAM = {
    "mode": "auto",         # "auto" or "manual"
    "ev": 0.0,              # auto mode brightness, -2.0 .. +2.0
    "flicker": "off",       # auto mode: "off", "120" (US mains) or "100"
    "shutter_us": 8333,     # manual mode shutter time
    "gain": 2.0,            # manual mode analogue gain
    "awb": "auto",          # white balance preset
}
# libcamera AwbMode values
AWB_MODES = {"auto": 0, "tungsten": 2, "indoor": 4, "daylight": 5, "cloudy": 6}

# Time-lapse
LAPSE_FPS = 15              # playback speed of the finished time-lapse video
LAPSE_MB_PER_PHOTO = 0.8    # rough size of one 1080p JPEG, for the estimate
LAPSE_INTERVALS = [("10s", 10), ("30s", 30), ("1m", 60), ("2m", 120), ("5m", 300),
                   ("10m", 600), ("15m", 900), ("30m", 1800), ("1h", 3600)]
LAPSE_DURATIONS = [("1h", 3600), ("2h", 7200), ("6h", 21600), ("12h", 43200),
                   ("24h", 86400), ("48h", 172800), ("MANUAL", 0)]   # 0 = until STOP
LAPSE_DEFAULT_INTERVAL = 300
LAPSE_DEFAULT_DURATION = 86400
# -----------------------------------------------------------------------------

BUTTON_STYLE = """
QPushButton { background-color: #333; color: white; font-size: 22px;
              font-weight: bold; border-radius: 10px; }
QPushButton:pressed { background-color: #555; }
QPushButton:disabled { color: #777; }
"""
REC_ACTIVE_STYLE = """
QPushButton { background-color: #c00; color: white; font-size: 22px;
              font-weight: bold; border-radius: 10px; }
QPushButton:pressed { background-color: #e33; }
"""
STREAM_ACTIVE_STYLE = """
QPushButton { background-color: #06c; color: white; font-size: 22px;
              font-weight: bold; border-radius: 10px; }
QPushButton:pressed { background-color: #28e; }
"""
CHOICE_STYLE = """
QPushButton { background-color: #333; color: white; font-size: 15px;
              font-weight: bold; border-radius: 8px; }
QPushButton:checked { background-color: #06c; }
QPushButton:disabled { color: #777; }
"""
SLIDER_STYLE = """
QSlider::groove:horizontal { height: 8px; background: #555; border-radius: 4px; }
QSlider::sub-page:horizontal { background: #06c; border-radius: 4px; }
QSlider::handle:horizontal { background: #eee; width: 34px; margin: -13px 0;
                             border-radius: 17px; }
"""
LABEL_STYLE = "color: white; font-size: 15px;"
LAPSE_ACTIVE_STYLE = """
QPushButton { background-color: #080; color: white; font-size: 22px;
              font-weight: bold; border-radius: 10px; }
QPushButton:pressed { background-color: #2a2; }
"""


class JobSignal(QObject):
    """Carries a finished camera job from the camera thread to the Qt thread."""
    done = pyqtSignal(object)


def free_gb(path):
    return shutil.disk_usage(path).free / 1e9


def stamp():
    return datetime.now().strftime("%Y-%m-%d_%H-%M-%S")


def load_cam_settings():
    cam = dict(DEFAULT_CAM)
    try:
        with open(SETTINGS_FILE) as f:
            cam.update({k: v for k, v in json.load(f).items() if k in DEFAULT_CAM})
    except (OSError, ValueError):
        pass
    return cam


def save_cam_settings(cam):
    try:
        os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
        with open(SETTINGS_FILE, "w") as f:
            json.dump(cam, f, indent=2)
    except OSError:
        pass


def shutter_to_pos(us):
    us = min(max(us, SHUTTER_MIN_US), SHUTTER_MAX_US)
    return round(SHUTTER_STEPS * math.log(us / SHUTTER_MIN_US)
                 / math.log(SHUTTER_MAX_US / SHUTTER_MIN_US))


def pos_to_shutter(pos):
    return int(SHUTTER_MIN_US * (SHUTTER_MAX_US / SHUTTER_MIN_US) ** (pos / SHUTTER_STEPS))


def build_controls(cam, available):
    """Turn the saved settings into libcamera controls, using only the
    controls this camera/libcamera version actually offers."""
    c = {}
    manual = cam["mode"] == "manual"
    if "ExposureTimeMode" in available:          # newer libcamera
        c["ExposureTimeMode"] = 1 if manual else 0
        if "AnalogueGainMode" in available:
            c["AnalogueGainMode"] = 1 if manual else 0
    elif "AeEnable" in available:                # older libcamera
        c["AeEnable"] = not manual
    if manual:
        c["ExposureTime"] = int(cam["shutter_us"])
        c["AnalogueGain"] = float(cam["gain"])
    else:
        if "ExposureValue" in available:
            c["ExposureValue"] = float(cam["ev"])
        if "AeFlickerMode" in available:
            if cam["flicker"] == "off":
                c["AeFlickerMode"] = 0
            else:
                c["AeFlickerMode"] = 1   # manual flicker period
                c["AeFlickerPeriod"] = 8333 if cam["flicker"] == "120" else 10000
    if "AwbMode" in available:
        if "AwbEnable" in available:
            c["AwbEnable"] = True
        c["AwbMode"] = AWB_MODES.get(cam["awb"], 0)
    return c


def local_ip():
    """Best guess at the Pi's LAN address (no traffic is actually sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "pi-ip"
    finally:
        s.close()


class MicroscopeApp(QWidget):
    def __init__(self, picam2, still_config, use_gl=True):
        super().__init__()
        self.picam2 = picam2
        self.still_config = still_config
        self.recording = False
        self.streaming = False
        self.rec_start = 0.0
        self.stream_start = 0.0
        self.current_file = None
        self.encoder = None          # shared H.264 encoder (REC and STREAM)
        self.rec_output = None
        self.stream_output = None
        self.busy = False            # True while a photo is being taken
        self.message = ""
        self.message_until = 0.0
        self.cam = load_cam_settings()
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(lambda: save_cam_settings(self.cam))

        # Time-lapse state
        self.lapse_running = False
        self.lapse_interval = LAPSE_DEFAULT_INTERVAL
        self.lapse_duration = LAPSE_DEFAULT_DURATION
        self.lapse_dir = None
        self.lapse_count = 0
        self.lapse_target = 0          # 0 = manual stop
        self.lapse_start = 0.0
        self.lapse_next = 0.0
        self.lapse_capturing = False
        self.lapse_builds = []         # (ffmpeg process, output path)
        self.lapse_timer = QTimer(self)
        self.lapse_timer.timeout.connect(self.lapse_tick)
        self.lapse_signal = JobSignal()
        self.lapse_signal.done.connect(self.lapse_capture_done)

        screen = QApplication.primaryScreen().size()
        prev_w = screen.width() - PANEL_WIDTH
        prev_h = screen.height()

        if use_gl:
            from picamera2.previews.qt import QGlPicamera2 as Preview
        else:
            from picamera2.previews.qt import QPicamera2 as Preview
        self.preview = Preview(picam2, width=prev_w, height=prev_h, keep_ar=True)
        self.preview.done_signal.connect(self.snap_done)

        # Button column
        self.rec_btn = self.make_button("● REC", self.toggle_record, 75)
        self.stream_btn = self.make_button("STREAM", self.toggle_stream, 75)
        self.snap_btn = self.make_button("SNAP", self.snap, 75)
        self.lapse_btn = self.make_button("LAPSE", self.open_lapse, 60)
        self.cam_btn = self.make_button("CAM", self.open_settings, 60)
        self.exit_btn = self.make_button("EXIT", self.close, 55)

        self.status = QLabel()
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: white; font-size: 15px;")

        panel = QVBoxLayout()
        panel.addWidget(self.rec_btn)
        panel.addWidget(self.stream_btn)
        panel.addWidget(self.snap_btn)
        panel.addWidget(self.lapse_btn)
        panel.addWidget(self.cam_btn)
        panel.addWidget(self.status, 1)
        panel.addWidget(self.exit_btn)

        main_page = QWidget()
        main_page.setLayout(panel)

        # The side area flips between the buttons and the camera settings
        self.side = QStackedWidget()
        self.side.addWidget(main_page)
        self.side.addWidget(self.build_settings_page())
        self.side.addWidget(self.build_lapse_page())
        self.side.setFixedWidth(PANEL_WIDTH)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.preview, 1)
        layout.addWidget(self.side)

        self.setStyleSheet("background-color: black;")

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_status)
        self.timer.start(500)
        self.update_status()
        self.apply_camera(save=False)   # restore last session's settings

    # ---- helpers -------------------------------------------------------------
    def make_button(self, text, slot, height):
        b = QPushButton(text)
        b.setMinimumHeight(height)
        b.setStyleSheet(BUTTON_STYLE)
        b.setFocusPolicy(Qt.NoFocus)
        b.clicked.connect(slot)
        return b

    def flash(self, text, seconds=3):
        self.message = text
        self.message_until = time.monotonic() + seconds
        self.update_status()

    def encoding(self):
        return self.encoder is not None

    def refresh_exit(self):
        self.exit_btn.setEnabled(not (self.recording or self.streaming
                                      or self.lapse_running))

    # ---- shared encoder: add/remove outputs ----------------------------------
    def current_outputs(self):
        """Encoder.output returns a single object when there is one output
        and a list when there are several, so normalise it to a list."""
        outs = self.encoder.output
        return list(outs) if isinstance(outs, (list, tuple)) else [outs]

    def add_output(self, output):
        """Attach an output to the shared encoder, starting it if needed."""
        if self.encoder is None:
            # repeat=True + iperiod=FPS: SPS/PPS headers and a keyframe every
            # second, so an output that joins mid-stream starts cleanly.
            self.encoder = H264Encoder(bitrate=BITRATE, repeat=True, iperiod=FPS)
            self.picam2.start_encoder(self.encoder, output)
        else:
            output.start()
            self.encoder.output = self.current_outputs() + [output]

    def remove_output(self, output):
        """Detach an output; stop the encoder when nothing is left."""
        if self.encoder is None or output is None:
            return
        remaining = [o for o in self.current_outputs() if o is not output]
        if remaining:
            self.encoder.output = remaining
            output.stop()
        else:
            self.picam2.stop_encoder()
            self.encoder = None

    # ---- recording -----------------------------------------------------------
    def toggle_record(self):
        if self.recording:
            self.stop_recording()
        else:
            self.start_recording()

    def start_recording(self):
        if self.busy:
            return
        if free_gb(SAVE_DIR) < MIN_FREE_GB:
            self.flash("Not enough free space")
            return
        self.current_file = os.path.join(SAVE_DIR, f"video_{stamp()}.mp4")
        self.rec_output = FfmpegOutput(self.current_file)
        self.add_output(self.rec_output)
        self.recording = True
        self.rec_start = time.monotonic()
        self.rec_btn.setText("■ STOP")
        self.rec_btn.setStyleSheet(REC_ACTIVE_STYLE)
        self.refresh_exit()
        self.update_status()

    def stop_recording(self):
        if not self.recording:
            return
        self.remove_output(self.rec_output)
        self.rec_output = None
        self.recording = False
        self.rec_btn.setText("● REC")
        self.rec_btn.setStyleSheet(BUTTON_STYLE)
        self.refresh_exit()
        self.flash("Saved " + os.path.basename(self.current_file))

    # ---- streaming -----------------------------------------------------------
    def toggle_stream(self):
        if self.streaming:
            self.stop_stream()
        else:
            self.start_stream()

    def start_stream(self):
        if self.busy:
            return
        # FfmpegOutput passes this string straight to ffmpeg as the output
        self.stream_output = FfmpegOutput(
            f"-f rtsp -rtsp_transport tcp {STREAM_PUSH_URL}")
        self.add_output(self.stream_output)
        self.streaming = True
        self.stream_start = time.monotonic()
        self.stream_btn.setText("■ LIVE")
        self.stream_btn.setStyleSheet(STREAM_ACTIVE_STYLE)
        self.refresh_exit()
        self.update_status()

    def stop_stream(self, message="Stream stopped"):
        if not self.streaming:
            return
        self.remove_output(self.stream_output)
        self.stream_output = None
        self.streaming = False
        self.stream_btn.setText("STREAM")
        self.stream_btn.setStyleSheet(BUTTON_STYLE)
        self.refresh_exit()
        self.flash(message)

    def stream_alive(self):
        """False if the ffmpeg process feeding MediaMTX has died."""
        proc = getattr(self.stream_output, "ffmpeg", None)
        return proc is None or proc.poll() is None

    # ---- camera settings panel -----------------------------------------------
    def open_settings(self):
        self.side.setFixedWidth(SETTINGS_PANEL_WIDTH)
        self.side.setCurrentIndex(1)

    def close_settings(self):
        self.side.setCurrentIndex(0)
        self.side.setFixedWidth(PANEL_WIDTH)

    def text_label(self, text=""):
        lbl = QLabel(text)
        lbl.setStyleSheet(LABEL_STYLE)
        return lbl

    def make_slider(self, lo, hi, value, slot):
        sl = QSlider(Qt.Horizontal)
        sl.setRange(lo, hi)
        sl.setValue(value)
        sl.setMinimumHeight(44)
        sl.setStyleSheet(SLIDER_STYLE)
        sl.setFocusPolicy(Qt.NoFocus)
        sl.valueChanged.connect(slot)
        return sl

    def choice_row(self, options, current, slot):
        """A row of buttons where exactly one is selected."""
        group = QButtonGroup(self)
        group.setExclusive(True)
        row = QHBoxLayout()
        row.setSpacing(4)
        for text, key in options:
            b = QPushButton(text)
            b.setCheckable(True)
            b.setMinimumHeight(44)
            b.setStyleSheet(CHOICE_STYLE)
            b.setFocusPolicy(Qt.NoFocus)
            b.setProperty("key", key)
            b.setChecked(key == current)
            group.addButton(b)
            row.addWidget(b)
        group.buttonClicked.connect(lambda b: slot(b.property("key")))
        return group, row

    @staticmethod
    def select_choice(group, key):
        for b in group.buttons():
            b.setChecked(b.property("key") == key)

    def build_settings_page(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(5)

        top = QHBoxLayout()
        title = QLabel("CAMERA")
        title.setStyleSheet("color: white; font-size: 20px; font-weight: bold;")
        top.addWidget(title, 1)
        done_btn = self.make_button("DONE", self.close_settings, 46)
        done_btn.setMinimumWidth(110)
        top.addWidget(done_btn)
        v.addLayout(top)

        v.addWidget(self.text_label("Exposure"))
        self.mode_group, row = self.choice_row(
            [("AUTO", "auto"), ("MANUAL", "manual")], self.cam["mode"], self.set_mode)
        v.addLayout(row)

        # Auto exposure: brightness and flicker fix
        self.auto_box = QWidget()
        a = QVBoxLayout(self.auto_box)
        a.setContentsMargins(0, 0, 0, 0)
        a.setSpacing(4)
        self.ev_label = self.text_label()
        self.ev_slider = self.make_slider(-20, 20, int(round(self.cam["ev"] * 10)),
                                          self.ev_changed)
        a.addWidget(self.ev_label)
        a.addWidget(self.ev_slider)
        a.addWidget(self.text_label("Flicker fix"))
        self.flicker_group, row = self.choice_row(
            [("OFF", "off"), ("120 Hz", "120"), ("100 Hz", "100")],
            self.cam["flicker"], self.set_flicker)
        a.addLayout(row)
        v.addWidget(self.auto_box)

        # Manual exposure: shutter and gain
        self.manual_box = QWidget()
        m = QVBoxLayout(self.manual_box)
        m.setContentsMargins(0, 0, 0, 0)
        m.setSpacing(4)
        self.shutter_label = self.text_label()
        self.shutter_slider = self.make_slider(0, SHUTTER_STEPS,
                                               shutter_to_pos(self.cam["shutter_us"]),
                                               self.shutter_changed)
        self.gain_label = self.text_label()
        self.gain_slider = self.make_slider(10, 160, int(round(self.cam["gain"] * 10)),
                                            self.gain_changed)
        m.addWidget(self.shutter_label)
        m.addWidget(self.shutter_slider)
        m.addWidget(self.gain_label)
        m.addWidget(self.gain_slider)
        v.addWidget(self.manual_box)

        v.addWidget(self.text_label("White balance"))
        self.awb_group, row = self.choice_row(
            [("AUTO", "auto"), ("DAY", "daylight"), ("CLOUD", "cloudy"),
             ("INDOOR", "indoor"), ("WARM", "tungsten")],
            self.cam["awb"], self.set_awb)
        v.addLayout(row)

        v.addStretch(1)
        v.addWidget(self.make_button("RESET", self.reset_camera, 46))
        return page

    def refresh_settings_view(self):
        manual = self.cam["mode"] == "manual"
        self.auto_box.setVisible(not manual)
        self.manual_box.setVisible(manual)
        self.ev_label.setText(f"Brightness  {self.cam['ev']:+.1f}")
        us = self.cam["shutter_us"]
        self.shutter_label.setText(f"Shutter  1/{round(1e6 / us)} s  ({us} \u00b5s)")
        self.gain_label.setText(f"Gain  {self.cam['gain']:.1f}x")

    def apply_camera(self, save=True):
        """Send the current settings to the camera (takes effect live)."""
        ctrl = build_controls(self.cam, self.picam2.camera_controls)
        self.picam2.set_controls(ctrl)
        self.refresh_settings_view()
        if save:
            self.save_timer.start(1000)   # write the file once sliders settle

    def set_mode(self, key):
        self.cam["mode"] = key
        self.apply_camera()

    def set_flicker(self, key):
        self.cam["flicker"] = key
        self.apply_camera()

    def set_awb(self, key):
        self.cam["awb"] = key
        self.apply_camera()

    def ev_changed(self, value):
        self.cam["ev"] = value / 10
        self.apply_camera()

    def shutter_changed(self, pos):
        self.cam["shutter_us"] = pos_to_shutter(pos)
        self.apply_camera()

    def gain_changed(self, value):
        self.cam["gain"] = value / 10
        self.apply_camera()

    def reset_camera(self):
        self.cam = dict(DEFAULT_CAM)
        for sl, val in ((self.ev_slider, 0),
                        (self.shutter_slider, shutter_to_pos(self.cam["shutter_us"])),
                        (self.gain_slider, int(round(self.cam["gain"] * 10)))):
            sl.blockSignals(True)
            sl.setValue(val)
            sl.blockSignals(False)
        self.select_choice(self.mode_group, self.cam["mode"])
        self.select_choice(self.flicker_group, self.cam["flicker"])
        self.select_choice(self.awb_group, self.cam["awb"])
        self.apply_camera()
        self.flash("Camera settings reset")

    # ---- time-lapse --------------------------------------------------------------
    def open_lapse(self):
        self.side.setFixedWidth(SETTINGS_PANEL_WIDTH)
        self.side.setCurrentIndex(2)
        self.refresh_lapse_view()

    def build_lapse_page(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(5)

        top = QHBoxLayout()
        title = QLabel("TIME-LAPSE")
        title.setStyleSheet("color: white; font-size: 20px; font-weight: bold;")
        top.addWidget(title, 1)
        done_btn = self.make_button("DONE", self.close_settings, 46)
        done_btn.setMinimumWidth(110)
        top.addWidget(done_btn)
        v.addLayout(top)

        v.addWidget(self.text_label("Take a photo every"))
        self.interval_group, row1 = self.choice_row(
            [(t, str(sec)) for t, sec in LAPSE_INTERVALS[:5]],
            str(self.lapse_interval), self.set_lapse_interval)
        _, row2 = self.choice_row(
            [(t, str(sec)) for t, sec in LAPSE_INTERVALS[5:]],
            str(self.lapse_interval), self.set_lapse_interval)
        # merge the second row's buttons into the same exclusive group
        for i in range(row2.count()):
            b = row2.itemAt(i).widget()
            b.group().removeButton(b)
            self.interval_group.addButton(b)
        v.addLayout(row1)
        v.addLayout(row2)

        v.addWidget(self.text_label("Stop after"))
        self.duration_group, row3 = self.choice_row(
            [(t, str(sec)) for t, sec in LAPSE_DURATIONS[:4]],
            str(self.lapse_duration), self.set_lapse_duration)
        _, row4 = self.choice_row(
            [(t, str(sec)) for t, sec in LAPSE_DURATIONS[4:]],
            str(self.lapse_duration), self.set_lapse_duration)
        for i in range(row4.count()):
            b = row4.itemAt(i).widget()
            b.group().removeButton(b)
            self.duration_group.addButton(b)
        v.addLayout(row3)
        v.addLayout(row4)

        self.lapse_info = self.text_label()
        self.lapse_info.setWordWrap(True)
        v.addWidget(self.lapse_info)
        v.addStretch(1)
        self.lapse_start_btn = self.make_button("START", self.toggle_lapse, 60)
        v.addWidget(self.lapse_start_btn)
        return page

    def set_lapse_interval(self, key):
        self.lapse_interval = int(key)
        self.refresh_lapse_view()

    def set_lapse_duration(self, key):
        self.lapse_duration = int(key)
        self.refresh_lapse_view()

    def refresh_lapse_view(self):
        if not hasattr(self, "lapse_info"):
            return
        for b in self.interval_group.buttons() + self.duration_group.buttons():
            b.setEnabled(not self.lapse_running)
        if self.lapse_running:
            secs_to_next = max(0, int(self.lapse_next - time.monotonic()))
            total = f" of {self.lapse_target}" if self.lapse_target else ""
            text = (f"<b>Running</b> \u2014 photo {self.lapse_count}{total}<br>"
                    f"Next photo in {secs_to_next // 60}:{secs_to_next % 60:02d}<br>"
                    f"Elapsed {self.hms(time.monotonic() - self.lapse_start)}")
            if not self.lapse_target:
                text += "<br>Runs until you tap STOP"
            self.lapse_info.setText(text)
        elif self.lapse_duration:
            frames = self.lapse_duration // self.lapse_interval + 1
            secs = frames / LAPSE_FPS
            mb = frames * LAPSE_MB_PER_PHOTO
            size = f"{mb / 1000:.1f} GB" if mb >= 1000 else f"{mb:.0f} MB"
            self.lapse_info.setText(
                f"{frames} photos \u2192 {secs:.0f} s video at {LAPSE_FPS} fps<br>"
                f"About {size} of photos")
        else:
            per_hour = 3600 / self.lapse_interval
            self.lapse_info.setText(
                f"Runs until you tap STOP<br>"
                f"{per_hour:.0f} photos per hour \u2192 "
                f"{per_hour / LAPSE_FPS:.1f} s of video per hour")

    def toggle_lapse(self):
        if self.lapse_running:
            self.stop_lapse()
        else:
            self.start_lapse()

    def start_lapse(self):
        if free_gb(SAVE_DIR) < MIN_FREE_GB:
            self.flash("Not enough free space")
            return
        self.lapse_dir = os.path.join(SAVE_DIR, f"timelapse_{stamp()}")
        os.makedirs(self.lapse_dir, exist_ok=True)
        self.lapse_count = 0
        self.lapse_target = (self.lapse_duration // self.lapse_interval + 1
                             if self.lapse_duration else 0)
        self.lapse_running = True
        self.lapse_start = time.monotonic()
        self.lapse_next = self.lapse_start          # first photo right away
        self.lapse_timer.start(500)
        self.lapse_start_btn.setText("STOP")
        self.lapse_start_btn.setStyleSheet(REC_ACTIVE_STYLE)
        self.lapse_btn.setStyleSheet(LAPSE_ACTIVE_STYLE)
        self.refresh_exit()
        self.refresh_lapse_view()
        self.lapse_tick()

    def lapse_tick(self):
        if not self.lapse_running:
            return
        now = time.monotonic()
        if now >= self.lapse_next and not self.lapse_capturing:
            if free_gb(SAVE_DIR) < MIN_FREE_GB:
                self.stop_lapse("Card full - time-lapse stopped")
                return
            self.lapse_count += 1
            self.lapse_next += self.lapse_interval
            if self.lapse_next < now:                 # fell behind; don't burst
                self.lapse_next = now + self.lapse_interval
            path = os.path.join(self.lapse_dir, f"img_{self.lapse_count:05d}.jpg")
            self.lapse_capturing = True
            # Frame from the running video stream: no mode switch, so it never
            # interrupts the preview, REC or STREAM
            self.picam2.capture_file(path, signal_function=self.lapse_signal.done.emit)
        if self.side.currentIndex() == 2:
            self.refresh_lapse_view()

    def lapse_capture_done(self, job):
        self.lapse_capturing = False
        try:
            self.picam2.wait(job)
        except Exception as e:
            self.flash(f"Time-lapse photo failed: {e}")
        if self.lapse_running and self.lapse_target and self.lapse_count >= self.lapse_target:
            self.stop_lapse()

    def stop_lapse(self, message=None):
        if not self.lapse_running:
            return
        self.lapse_running = False
        self.lapse_timer.stop()
        self.lapse_start_btn.setText("START")
        self.lapse_start_btn.setStyleSheet(BUTTON_STYLE)
        self.lapse_btn.setStyleSheet(BUTTON_STYLE)
        self.refresh_exit()
        self.refresh_lapse_view()
        if self.lapse_count >= 2:
            self.build_lapse_video(self.lapse_dir)
            self.flash(message or f"Time-lapse done: {self.lapse_count} photos, "
                                  f"building video...", seconds=6)
        else:
            self.flash(message or "Time-lapse stopped (too few photos for a video)")

    def build_lapse_video(self, folder):
        """Turn the photos into an .mp4 in the background (ffmpeg)."""
        out = folder + ".mp4"
        cmd = ["ffmpeg", "-y", "-loglevel", "error",
               "-framerate", str(LAPSE_FPS),
               "-i", os.path.join(folder, "img_%05d.jpg"),
               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", out]
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
            self.lapse_builds.append((proc, out))
        except OSError as e:
            self.flash(f"Could not build video: {e}")

    def check_lapse_builds(self):
        still_running, finished = [], []
        for proc, out in self.lapse_builds:
            if proc.poll() is None:
                still_running.append((proc, out))
            else:
                finished.append((proc.returncode, out))
        # update the list before flashing: flash() redraws the status column,
        # which calls back into this check
        self.lapse_builds = still_running
        for code, out in finished:
            if code == 0:
                self.flash("Saved " + os.path.basename(out), seconds=6)
            else:
                self.flash("Time-lapse video failed (photos are kept)", seconds=6)

    # ---- photos --------------------------------------------------------------
    def snap(self):
        if self.busy:
            return
        self.busy = True
        self.snap_btn.setEnabled(False)
        self.rec_btn.setEnabled(False)
        self.stream_btn.setEnabled(False)
        self.last_photo = os.path.join(SAVE_DIR, f"photo_{stamp()}.jpg")
        if self.encoding() or self.lapse_running:
            # Grab a frame from the video stream without interrupting
            # REC/STREAM or a running time-lapse
            self.picam2.capture_file(self.last_photo,
                                     signal_function=self.preview.signal_done)
        else:
            # Use the same exposure/white balance for the still as the preview
            try:
                self.still_config["controls"].update(
                    build_controls(self.cam, self.picam2.camera_controls))
            except Exception:
                pass
            # Switch to full 12 MP still mode, capture, then switch back
            self.picam2.switch_mode_and_capture_file(
                self.still_config, self.last_photo,
                signal_function=self.preview.signal_done)

    def snap_done(self, job):
        try:
            self.picam2.wait(job)
            self.flash("Photo saved")
        except Exception as e:  # keep the app alive if a capture fails
            self.flash(f"Photo failed: {e}")
        self.busy = False
        self.snap_btn.setEnabled(True)
        self.rec_btn.setEnabled(True)
        self.stream_btn.setEnabled(True)

    # ---- status column -------------------------------------------------------
    @staticmethod
    def hms(secs):
        secs = int(secs)
        return f"{secs // 3600}:{secs // 60 % 60:02d}:{secs % 60:02d}"

    def update_status(self):
        free = free_gb(SAVE_DIR)
        lines = []
        if self.recording:
            lines.append(f"<b style='color:#f44'>REC "
                         f"{self.hms(time.monotonic() - self.rec_start)}</b>")
            if free < MIN_FREE_GB:
                self.stop_recording()
                self.flash("Card full - stopped")
        if self.streaming:
            if not self.stream_alive():
                self.stop_stream("Stream failed - is MediaMTX running?")
            else:
                lines.append(f"<b style='color:#4af'>LIVE "
                             f"{self.hms(time.monotonic() - self.stream_start)}</b>")
                lines.append(f"<span style='font-size:12px'>rtsp://{local_ip()}:"
                             f"{STREAM_PORT}/{STREAM_PATH}</span>")
        if self.lapse_running:
            total = f"/{self.lapse_target}" if self.lapse_target else ""
            lines.append(f"<b style='color:#4c4'>LAPSE {self.lapse_count}{total}</b>")
        if self.lapse_builds:
            self.check_lapse_builds()
            if self.lapse_builds:
                lines.append("<span style='color:#4c4'>Building video...</span>")
        mins_left = int(free * 8e9 / BITRATE / 60)
        lines.append(f"{free:.1f} GB free")
        lines.append(f"~{mins_left // 60}h {mins_left % 60}m video")
        if self.message and time.monotonic() < self.message_until:
            lines.append(f"<span style='color:#8f8'>{self.message}</span>")
        self.status.setText("<br>".join(lines))

    def closeEvent(self, event):
        self.stop_recording()
        self.stop_stream()
        self.stop_lapse()
        save_cam_settings(self.cam)
        event.accept()


def main():
    ap = argparse.ArgumentParser(description="Microscope camera app")
    ap.add_argument("--no-gl", action="store_true",
                    help="software preview (use if the preview stays black)")
    ap.add_argument("--windowed", action="store_true",
                    help="run in a window instead of full screen")
    args = ap.parse_args()

    os.makedirs(SAVE_DIR, exist_ok=True)

    picam2 = Picamera2()
    video_config = picam2.create_video_configuration(
        main={"size": VIDEO_SIZE}, controls={"FrameRate": FPS})
    still_config = picam2.create_still_configuration()
    picam2.configure(video_config)

    app = QApplication(sys.argv)
    window = MicroscopeApp(picam2, still_config, use_gl=not args.no_gl)

    # PyQt5 kills the whole app on an unhandled error in a button handler.
    # Print the error to the terminal and show it on screen instead.
    def show_error(exc_type, exc, tb):
        traceback.print_exception(exc_type, exc, tb)
        try:
            window.flash(f"Error: {exc}", seconds=8)
        except Exception:
            pass
    sys.excepthook = show_error
    picam2.start()

    if args.windowed:
        window.resize(1024, 600)
        window.show()
    else:
        window.showFullScreen()

    rc = app.exec_()
    picam2.stop()
    sys.exit(rc)


if __name__ == "__main__":
    main()
