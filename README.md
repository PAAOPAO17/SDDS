# DECK

DECK turns an old Android phone into a button deck for your Windows PC. Plug the phone in over USB and it shows your buttons, music and lyrics, PC controls and an idle screen. You set everything up in the DECK window on the PC.

## Install

You need a PC with 64-bit Windows 10 or 11, an Android phone and a USB cable that carries data.

**On the PC**

1. Download **[DECK-Setup.exe](https://github.com/PAAOPAO17/SDDS/raw/main/PC-Setup/DECK-Setup.exe)** and open it. You don't need Python, adb or administrator rights.
2. DECK opens and shows you how to connect your phone. Leave it open.

**On the phone**

3. Open Settings > About phone and tap **Build number** 7 times. This turns on Developer options.
4. Open Developer options and turn on **USB debugging**.
5. Plug the phone into the PC and accept the "Allow USB debugging" question.
6. DECK puts its app (named PhoneDeck) on the phone and opens it. You're done.

### If the app doesn't appear on the phone

DECK-Setup.exe already includes the phone app, so you only need this if step 6 didn't work.

1. On the phone, download **[DECK.apk](https://github.com/PAAOPAO17/SDDS/raw/main/Phone-Setup/DECK.apk)** and open it.
2. If Android asks, allow your browser to install apps, then tap **Install**.
3. Plug the phone into the PC again with USB debugging on.

If Android says the app wasn't installed or conflicts with another package, uninstall the old PhoneDeck app from the phone and open DECK.apk again.

### Good to know

The installer isn't signed by a registered publisher, so Windows may say "Windows protected your PC". Choose **More info**, then **Run anyway**.

**Update:** open **Updates** in DECK (or click the version number at the bottom left) and press **Update**. Your buttons and settings stay. If a new version doesn't start, DECK goes back to the one you had. If your DECK has no Updates page, download DECK-Setup.exe once more and open it.

**Remove:** open Windows Settings > Apps and uninstall DECK.

## Use

- Open **DECK** from the desktop or the Start menu to change buttons, the idle screen, logos, theme and features.
- Changes made on the PC or the phone show up on the other one by themselves.
- To make DECK the phone's home screen, press Home on the phone and choose PhoneDeck > **Always**.
- To add a feature, open **Features** in DECK and choose **Add file…**, or drag the file into the window. Only add files you trust, because they run on your PC.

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
| 🔊 | Volume control | package | On |
| 🎛️ | Gesture volume | package | On |
| 👁️ | Eye + hand control | package | On |
| 🧩 | Music | page | On |
| 🛡️ | Guard | package | On |
<!-- FEATURES:END -->

## If something doesn't work

- **The phone shows nothing:** check that the cable carries data, that USB debugging is on, and that DECK is running (its icon is near the clock).
- **You can't tell what is wrong:** open **Diagnose** in DECK. It checks the connection and the PC.
- **The Wi-Fi or Bluetooth lists are empty:** these need Windows to be in English.
- **Voicemod does nothing:** it needs Voicemod on the PC and your own Voicemod client key.

## What is in this repository

| Item | What it is |
|---|---|
| `PC-Setup/` | `DECK-Setup.exe`, the installer for the PC. It includes the phone app. `version.json` and `updates/` are what the Updates page in DECK uses. |
| `Phone-Setup/` | `DECK.apk`, the phone app, for installing it by hand |
| `PhoneDeck-PC/` | Source of the Windows program |
| `PhoneDeck-Phone/` | Source of the Android app |

## For developers

<details>
<summary>Run DECK from the source files</summary>

1. Install Python 3.12 (tick **Add python.exe to PATH**) and adb (Android platform-tools). If adb isn't on PATH, set the `ADB` environment variable to the full path of `adb.exe`.
2. Open `PhoneDeck-PC\PhoneDeck.bat` and press **4**. It installs the packages and starts DECK with Windows.
3. Plug the phone in.

The same menu opens DECK, checks for problems, and turns administrator mode on or off. Only connecting or disconnecting a single Bluetooth device needs administrator mode.

</details>

<details>
<summary>Build the Android app</summary>

Most changes don't need a new app, because the phone gets its pages from the PC. When you do change `PhoneDeck-Phone/`, open that folder in Android Studio, wait for the Gradle sync, and choose Build > Build APK(s). Name the result `PhoneDeckapp.apk` and put it in `PhoneDeck-PC/`.

Android only updates an app that has the same signature. Uninstall the old app from the phone before you install one you built yourself.

</details>

<details>
<summary>Make your own feature</summary>

Add one of these in DECK > Features. There are samples in `PhoneDeck-PC/examples/`.

- **`.py` plugin:** needs `def run(args):`. `LABEL`, `ICON`, `COLOR`, `PAGE` and `ARGS` are optional. It becomes a button on the phone.
- **`.html` page:** gets the theme and a back button by itself. `<meta name="pd:label">`, `pd:icon` and `pd:color` are optional.
- **`.zip` package:** contains a `feature.json` with `name`, `label`, `icon`, `color`, `deck_page`, `page`, `plugin`, `api` and `assets`. The `api` file defines `handle(h, method)` and answers at `/api/x/<name>`.

</details>
