# PhoneDeck

Turn an old Android phone into a Stream Deck-style launcher for your Windows PC. Plug the phone in and the deck comes up.

## What is in this folder

| Item | What it is |
|---|---|
| `PhoneDeck-PC/` | The Windows app (tray, Studio, server). You run it from here. |
| `PhoneDeck-Phone/` | Android app source. GitHub Actions builds the APK from it. |
| `features/` | Optional add-ons (zip files), added from Studio. |
| `Push to git.bat` | One-click upload of this folder to GitHub. |
| `PhoneDeckapp.apk` | Your phone app. Put it here yourself (not included). |

## 1. First-time setup (PC)

1. Install **Python 3.12** from python.org. Tick **Add Python to PATH**.
2. Install **adb** (Android platform-tools). If `adb` is not on PATH, set the `ADB` environment variable to the full path of `adb.exe`.
3. On the phone: Settings > About phone, tap Build number 7 times. Then Developer options > turn on **USB debugging**.
4. Put your phone app next to `PhoneDeck-PC` files as `PhoneDeck-PC\PhoneDeckapp.apk`.
5. Double-click `PhoneDeck-PC\install.bat` once. It installs the Python packages and makes PhoneDeck start with Windows.
6. Plug the phone in by USB and accept the "Allow USB debugging" prompt. The phone app installs itself and the deck opens.

On the phone press Home and choose PhoneDeck > **Always** to use it as the launcher.

## 2. Daily use

- Open **PhoneDeck Studio** from the tray icon (or `PhoneDeck-PC\PhoneDeck Studio.bat`) to edit buttons, theme, wallpaper, lyrics and features.
- Edits are shared: change something on the PC or the phone and the other follows within 2 seconds.
- Menu on the phone (the three dots): vibration, phone speaker, Interface (Original / Minimal / Gotham / Alien Hero).

## 3. Updating

- **Page or feature file** (`.html`, `.js`, `.json`, feature `.zip`): Studio > Features > **Add file...** (or drag it onto Studio). The phone reloads itself. No restart. The old file is kept in `backup`.
- **Python file or an update zip** (`studio.py`, `server.py`, ...): add it the same way, then press **Restart** when Studio asks.
- Your layout, settings and pictures are never overwritten by an update.
- If drag-and-drop does nothing, Studio is running as administrator. Open it from `PhoneDeck Studio.bat`, or use **Add file...**, which always works.

## 4. Optional features (`features/`)

Add each in Studio > Features > Add file...

| File | Adds |
|---|---|
| `Interface-feature.zip` | Controls > Interface: Original, Minimal, Gotham, Alien Hero looks |
| `Connectivity-feature.zip` | Sound devices, Wi-Fi, Bluetooth and PC devices |
| `Volume-feature.zip` | Volume slider and knob tile on Controls |
| `Voicemod-feature.zip` | Voicemod voices and soundboard (needs your Voicemod client key) |
| `Second-monitor-feature.zip` | Show the PC screen / a second monitor on the phone |
| `Hand-control-feature.zip` | Control the PC with hand gestures in front of the phone camera (see below) |

Only add files you trust. They run on your PC with your rights.

### Hand control

Open **Hand control** on the Controls page and switch it on. The first time, the PC downloads the hand tracking files (about 27 MB); after that it works offline. Switching it on also adds one line to your own `theme.js` (the old file is kept in `backup`). The camera picture stays on the phone. Your hand controls the **PC**; Settings on that page can switch it to the phone screen instead.

- **Light in the top right corner of the PC screen and the phone:** yellow = on, blue = it sees your hand, grey ring = switched off with the off sign but still watching for the on sign, red = there is a problem (open Hand control to read it).
- **On / off:** hold the 🖖 sign for on, the 🤟 sign for off, about half a second. **Swap** exchanges them.
- **Gestures:** point = pointer, dip your finger or pinch quickly = click (twice = double click), wave an open hand = next / previous (arrow keys), two fingers up = scroll, 🤙 (thumb and little finger out) and lean right or left = volume up or down, pinch and hold on a picture = copy, close your hand and open it = paste.
- **Copy** works on pictures in a browser, files in a folder, and any program that copies with Ctrl+C. **Paste** clicks the spot you point at and presses Ctrl+V.
- The phone app needs camera access: use an app built from the current `PhoneDeck-Phone/` source.
- The phone camera can do one job at a time: hand control pauses while Phone webcam is running.

## 5. Run as administrator (optional)

Needed only to connect or disconnect a single Bluetooth device.
Double-click `PhoneDeck-PC\Run as administrator.bat` and accept the Windows prompt. To undo, run `Run as normal user.bat`.
In this mode buttons and plugins also run as administrator.

## 6. The phone app (APK)

- Deck pages come from the PC, so most updates **do not** need a new APK.
- Rebuild only when the code in `PhoneDeck-Phone/` changes:
  - **GitHub Actions** (your `.github/workflows/build.yml`): push, then download the APK from the Actions run.
  - **Android Studio**: File > Open `PhoneDeck-Phone`, wait for Gradle sync, then Build > Build APK(s).
- Name the result `PhoneDeckapp.apk` and put it in `PhoneDeck-PC`. It installs the next time the phone is plugged in. (`PhoneDeck-Phone.apk` also works.)

## 7. Upload to GitHub

1. Install Git and sign in to GitHub once.
2. Put `PhoneDeckapp.apk` next to `Push to git.bat` if you want the APK uploaded too.
3. Double-click `Push to git.bat`, type `YES`.

Files already in the repo (like `.github`) are kept. Your personal settings, pairing keys and cache are never uploaded.
To stop feature pushes from rebuilding the app, in `.github/workflows/build.yml` use:

```yaml
on:
  push:
    paths-ignore: ["PhoneDeck-PC/pages/**","PhoneDeck-PC/plugins/**","PhoneDeck-PC/ext/**","PhoneDeck-PC/features.json","PhoneDeck-PC/buttons.json","**.md"]
  workflow_dispatch:
```

Studio > GitHub can also push automatically from a local clone.

## 8. Build PhoneDeck.exe (optional)

Run `PhoneDeck-PC\build_exe.bat`. Running from source (step 1) is recommended: updates need only a restart.

## 9. Make your own add-on

Drop one of these into Studio > Features:

- `.py` plugin: needs `def run(args):`. Optional constants `LABEL`, `ICON`, `COLOR`, `PAGE`, `ARGS`. A button appears on the phone.
- `.html` page: gets the theme and back button automatically. Optional `<meta name="pd:label|pd:icon|pd:color">`.
- `.zip` package with `feature.json`: `{"name","label","icon","color","deck_page","page","plugin","api","assets"}`. An `api` file defines `handle(h, method)` and is served at `/api/x/<name>`.
- `.apk`: installed on the phone right away.
- A core file (`music.html`, `theme.js`, ...): replaces it, the old one goes to `backup`.

## Troubleshooting

- **Phone shows nothing:** check `adb devices` lists the phone as `device`, USB debugging is on, and PhoneDeck is running (tray icon).
- **Phone app does not install:** `PhoneDeckapp.apk` must be inside `PhoneDeck-PC`.
- **Wi-Fi / Bluetooth lists empty:** Windows must be in English; Bluetooth single-device control needs step 5.

<!-- FEATURES:START -->
## Features

| | Feature | Type | Status |
|---|---|---|---|
| 🎵 | Music & lyrics | Built-in | On |
| 🗂️ | Phone files | Built-in | On |
| 📺 | TV remote | Built-in | On |
| 🌙 | Idle screen | Built-in | On |
| 🔊 | Phone speaker audio | Built-in | On |
| 🌤️ | Weather | package | On |
| 🎙️ | Voicemod | package | On |
| 🖥️ | PC screen / second monitor | package | On |
| ◐ | Interface | package | On |
| 🔊 | Volume control | package | On |
| 🩺 | Diagnose | package | On |
| 🛡️ | PC health | package | On |
| ₿ | Crypto | package | On |
| 📡 | Connectivity | package | On |
| 🔔 | PC notifications | package | On |
| 🎮 | Live FPS | package | On |
| 🔒 | Lock PC | package | On |
| 🔄 | Restart | package | On |
| ⏻ | Shut down | package | On |
| 🖥️ | Wake screen | package | On |
| ⌨️ | Keyboard lights | package | On |
| 🩺 | Lyric doctor | package | On |
| 📷 | Phone webcam | package | On |
| ✋ | Hand control | package | On |
<!-- FEATURES:END -->
