# Pi Microscope Camera

A Raspberry Pi 5 + HQ Camera turned into a touchscreen camera for a trinocular
stereo microscope. Built for watch work, but it works for anything you put under
a stereo scope.

![The finished rig, streaming to OBS](images/rig_streaming.jpg)

*The Pi 5 and HQ camera ride on a printed collar on the 0.5X adapter in the
trinocular port. The touchscreen (right) shows the live view, and the same feed
is streaming over Wi-Fi into OBS on the PC (left).*

![Close-up of the Pi collar on the camera adapter](images/rig_collar_closeup.jpg)

*Close-up of the printed collar: it clamps the 0.5X C-mount adapter with two M3
screws and holds the Pi 5 right beside the HQ camera, so a short ribbon cable is
all you need.*

- Full-screen live view on a 7" touchscreen
- **REC** – 1080p30 H.264 video to the SD card
- **STREAM** – live feed to OBS over Wi-Fi (via MediaMTX / WebRTC)
- **SNAP** – full 12 MP photo
- **LAPSE** – time-lapse with your choice of interval and stop time, video built automatically
- **CAM** – live exposure, brightness, flicker, shutter, gain and white-balance controls, remembered across reboots
- 3D-printable mounts: a collar that carries the Pi on the camera adapter, and a screen back plate that drops onto the microscope pole

| Main screen | Camera settings | Time-lapse |
|---|---|---|
| ![Main screen](images/ui_main.png) | ![Camera settings](images/ui_camera_settings.png) | ![Time-lapse](images/ui_timelapse.png) |

---

## Parts

| Part | Notes |
|---|---|
| Raspberry Pi 5 (4 GB or more) | A Pi 4 also runs the app (it was written to work on both). |
| Raspberry Pi Active Cooler | Recommended; the Pi 5 encodes H.264 in software. |
| Official Pi 27 W USB-C power supply | |
| Raspberry Pi HQ Camera (IMX477), C/CS-mount, **no lens** | The microscope optics are the lens. |
| 0.5X C-mount reduction adapter for the photo tube | 23.2 mm barrel for a standard trinocular photo port. The 0.5X keeps the field of view close to what you see in the eyepieces. |
| CSI camera cable, 22-pin to 15-pin, ~300–600 mm | Pi 5 side is the small 22-pin connector. |
| Waveshare 7" HDMI LCD (C), 1024×600, USB touch | Plus a micro-HDMI to HDMI cable/adapter. |
| microSD card, 32 GB or larger | Video is about 5.4 GB per hour. |
| M2.5 screws (×4) | Pi to the collar standoffs. |
| M3 screws + nuts (×2) | Collar lock screws. |
| M3 screws + nuts (×4) | Display corners to the back plate. |
| M5 screw + nut (×1) | Back-plate pole lock. |

### Camera stack

```
microscope photo tube
  └─ 0.5X C-mount adapter (23.2 mm barrel)
       └─ HQ camera (keep the C-CS spacer ring on – the adapter is C-mount)
```

The C-CS ring that comes on the HQ camera **stays on** with a C-mount adapter.
If the image won't come into focus at the same time as the eyepieces, see
[Focus](#focus) below.

---

## 3D-printed parts

All designs are parametric OpenSCAD files in [`hardware/`](hardware/). STLs are
included, but measure your parts and re-export – printers and scopes differ.

### Pi collar – `pi_adapter_clamp.scad` / `pi_adapter_mount.stl`

![Pi collar](images/pi_adapter_clamp.png)

A solid collar that slides over the 0.5X adapter body and carries the Pi on
standoffs (58 × 49 mm pattern, M2.5). Two M3 lock screws with captive nuts hold it
in place. Solid instead of split so it's safe in PLA (split clamps in PLA tend to crack
over time).

- `adapter_d` – your adapter's body diameter (calipers).
- `clamp_clear` – extra clearance. Printed holes come out undersized, so **print
  `bore_test_rings.stl` first** and use the one that slides on.
  On my printer a 27.4 mm adapter needed a 28.3 mm bore.
- Prints with no supports (teardrop bores, drop-in nut slots).

### Bore test rings – `bore_test_rings.scad`

![Test rings](images/bore_test_rings.png)

Four rings, 27.9 / 28.1 / 28.3 / 28.5 mm. Notches on the outside tell them
apart (1 notch = smallest). Print them with the same settings as the collar.

### Screen back plate – `microscope_screen_mount.scad`

![Screen mount](images/microscope_screen_mount.png)

Bolts to the Waveshare 7" (C) corner tabs and has a socket that drops onto the
microscope stand's vertical pole, tilted 10° toward you. An M5 screw with a
captive nut locks it on the pole.

- `pole_d` – pole diameter (mine is 31.85 mm), `pole_clear` – clearance.
- `hole_dx`, `hole_dy` – display hole spacing (the X holes are slotted).
- `frame_inner_w/h`, `frame_offset_x` – size of the printed front frame the plate
  sits inside. I used a separate printed front bezel for the Waveshare; change
  these to match yours.
- `include_pi_standoffs` – turn on if you'd rather put the Pi on the screen.
- Spacers print separately (`print_spacers`).
- Print face-down. No supports.

---

## Raspberry Pi setup

### 1. Flash the OS

Raspberry Pi Imager → **Raspberry Pi OS (64-bit), Bookworm or newer, with desktop**.
In the settings, set the hostname (e.g. `microscope`), username, Wi-Fi and
**enable SSH**.

### 2. Connect the camera

Power off. On the Pi 5, use either CAM/DISP connector; the cable's **contacts face
the Ethernet port**. On the camera end, contacts face the camera board.

Check it:

```bash
rpicam-hello --list-cameras     # should list imx477
```

### 3. Display resolution

The Waveshare 7" (C) needs its resolution forced. Add this to the **end of the
single line** in `/boot/firmware/cmdline.txt` (space-separated, no new line):

```
video=HDMI-A-1:1024x600@60D
```

> **Power tip:** power the display from the Pi's USB port only (that's also the
> touch connection). If you also plug the display into a separate supply, it can
> back-feed power and the Pi reports USB over-current.

### 4. Update and install

```bash
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y python3-picamera2 python3-pyqt5 python3-opengl ffmpeg
```

### 5. Install the app

Copy `app/microscope_cam.py` to your home folder, then:

```bash
python3 ~/microscope_cam.py               # full screen
python3 ~/microscope_cam.py --windowed     # in a window (handy over VNC)
python3 ~/microscope_cam.py --no-gl        # if the preview is black
```

Desktop shortcut and start at login:

```bash
cp app/microscope-cam.desktop ~/Desktop/
mkdir -p ~/.config/autostart
cp app/microscope-cam.desktop ~/.config/autostart/
```

Files go to `~/Videos/microscope/`. Settings are saved in
`~/.config/microscope_cam.json`.

### 6. Streaming server (for OBS)

```bash
bash app/setup_mediamtx.sh
```

This installs [MediaMTX](https://github.com/bluenviron/mediamtx) to
`/opt/mediamtx` and runs it as a service at boot. The app pushes to it when you
press **STREAM**.

### 7. Fix Wi-Fi drops while streaming (important)

Wi-Fi power saving on the Pi's onboard Wi-Fi caused the Pi to drop off the network
a few minutes into streaming (`brcmfmac ... CMD53 ... -84` in `dmesg`). Turn it off
for your connection:

```bash
nmcli connection show                                   # find your Wi-Fi connection name
sudo nmcli connection modify "<your-connection>" 802-11-wireless.powersave 2
sudo nmcli connection up "<your-connection>"
```

Keep the system updated as well; the firmware updates helped.

### 8. Power button turns everything off

By default the Pi 5 keeps its 5 V rail on after shutdown, so the screen stays lit.
To cut it (the power button still works to turn the Pi back on):

```bash
sudo rpi-eeprom-config --edit
```

Add the line:

```
POWER_OFF_ON_HALT=1
```

Save, then reboot. One press of the Pi 5 power button shuts down cleanly and the
display goes dark; another press starts it again.

### 9. Optional: share the videos folder on your network

```bash
sudo apt install -y samba
```

Add to the end of `/etc/samba/smb.conf` (replace `pi` with your username):

```ini
[microscope]
   path = /home/pi/Videos/microscope
   browseable = yes
   read only = no
   guest ok = yes
   force user = pi
```

```bash
sudo systemctl restart smbd
```

Then open `\\microscope\microscope` from Windows. This is a no-password share;
only do this on a home network you trust.

---

## OBS setup

Use a **Browser** source (much smoother than a Media/RTSP source in my testing):

- URL: `http://<pi-hostname-or-ip>:8889/microscope?controls=false&muted=true`
- Width 1920, Height 1080

Press **STREAM** on the Pi first. OBS can connect and disconnect at any time.

The raw RTSP feed is also at `rtsp://<pi>:8554/microscope` for VLC and other
players.

> Tip: give the Pi a fixed address with a DHCP reservation in your router so the
> OBS URL never changes.

---

## Using it

- **REC / STREAM** can run at the same time (they share one encoder).
- **SNAP** takes a full 12 MP photo when idle, or a 1080p frame while recording,
  streaming or running a time-lapse.
- **LAPSE** – pick an interval (10 s to 1 h) and when to stop (1 h to 48 h, or
  MANUAL). The panel shows how many photos and how much space it will use before
  you start. Photos go to `~/Videos/microscope/timelapse_<date>/`; the `.mp4` is
  built automatically at 15 fps when it ends. **Photos are kept**; delete them
  yourself when you're done.
- **CAM** – AUTO/MANUAL exposure, brightness, flicker fix (120 Hz for 60 Hz mains
  lighting, 100 Hz for 50 Hz), shutter, gain and white balance. Changes apply live
  and are remembered. **RESET** goes back to defaults.
- **EXIT** is disabled while recording, streaming or a time-lapse is running, so
  you can't lose a file by accident.
- The app refuses to start recording with under 1 GB free, and stops on its own
  if space runs out.

### Focus

Parfocal setup: zoom all the way **in**, focus with the scope's focus knob, then
zoom out – the image should stay sharp through the zoom range. If the camera and
eyepieces aren't sharp at the same time, adjust the eyepiece diopters to match
the camera (not the other way round).

With a 0.5X Barlow on the objective, the working distance gets longer; my work sits
about 165 mm below the head. If you can't reach focus, check the boom height
before anything else.

### Lighting

Fluorescent and some LED lights flicker at twice the mains frequency, which shows
up as rolling bands on video. Set **Flicker** in CAM to 120 Hz (60 Hz
countries) or 100 Hz (50 Hz countries).

---

## Repository layout

```
app/
  microscope_cam.py        the touchscreen app (Python 3, Picamera2, PyQt5)
  setup_mediamtx.sh        installs the streaming server as a service
  microscope-cam.desktop   desktop shortcut / autostart entry
hardware/
  pi_adapter_clamp.scad    Pi collar for the 0.5X adapter  -> pi_adapter_mount.stl
  bore_test_rings.scad     fit-test rings for the collar   -> bore_test_rings.stl
  microscope_screen_mount.scad  display back plate + pole socket -> .stl
images/                    renders and screenshots
```

## License

MIT – see [LICENSE](LICENSE). Use it, change it, share it.

Designed and written with help from Claude (Anthropic).
