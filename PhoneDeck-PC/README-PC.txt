PhoneDeck - PC software (Windows)
=================================
PhoneDeck.exe          Tray app. Starts with Windows. When the phone is plugged in it wakes it, installs the phone app
                       (PhoneDeck-Phone.apk, if it sits next to this exe) and opens the deck.
PhoneDeck Studio.bat   Opens PhoneDeck Studio: edit the deck layout and manage the phone's files from the PC.
                       (Also in the tray menu: Open Studio.)
Needs: adb (set the ADB environment variable to the full path of adb.exe if "adb" is not on PATH).

Phone side: the APK is built from the separate PhoneDeck-Phone folder (see README-ANDROID-STUDIO.txt there).
Phone speaker: in the phone app press the "..." button > Phone speaker, or add a key of type "audio". Needs: pip install pyaudiowpatch
RECOMMENDED - run from source (updates need only a restart, no rebuild): install Python 3.12 (tick Add to PATH), close the old PhoneDeck.exe, run install.bat once.
To update later: drag the new PhoneDeck-PC.zip (or a single .py file) onto PhoneDeck Studio, press Restart when it asks. Your layout, settings and pictures are kept.
Open PC: a button action (Studio > Deck layout > action 'pc') that shows your PC screen on the phone, touch = mouse.

SYNC: the PC folder is the single source of truth. buttons.json (layout), settings.json (theme, lyric style, per-song lyric sync),
widgets.json and the web pages are shared by the phone, PhoneDeck Studio and the tray app. Edit on either side and the other updates within 2 seconds.
Replace a .html/.js file here and the phone reloads it by itself - no phone update needed.

ADD FEATURES BY DRAGGING FILES (PhoneDeck Studio > Features, or just drop onto the Studio window):
  .py   plugin. Needs  def run(args):   Optional constants at the top: LABEL, ICON, COLOR, PAGE, ARGS.  -> a button appears on the phone.
  .html a new page (gets the theme + back-navigation automatically). Optional  <meta name="pd:label" content="..."> / pd:icon / pd:color.
  .zip  a package with feature.json:  {"name","label","icon","color","deck_page","page":"x.html","plugin":"x.py","api":"x.py","assets":[...]}
        "api" = Python file with  handle(h, method)  answering /api/x/<name>  (see examples/counter-feature.zip).
  .apk  phone app update: installed on the phone right away.
  music.html / theme.js / ...  a core file: replaces it (old version kept in /backup) and the phone reloads.
On the "Phone files" tab, dropped files are uploaded to the phone instead.
Every feature can be switched On/Off in Studio (or the menu on the phone). Vibration: menu on the phone > Vibration, or Studio > Appearance.
Examples to try: examples/hello_plugin.py, examples/stopwatch.html, examples/counter-feature.zip

GITHUB AUTO-UPDATE: Studio > GitHub tab. Pick your local clone (the folder with .git), tick "Push automatically". New features, your layout and the README feature list are pushed by themselves. Needs Git installed and already signed in to GitHub.

RUN AS ADMINISTRATOR (optional)
Double-click "Run as administrator.bat" once and accept the Windows prompt. PhoneDeck then starts as administrator with Windows, with no prompt later.
Needed only for single Bluetooth device connect/disconnect. Everything PhoneDeck runs (buttons, dropped plugins) then also has admin rights, so add only files you trust.
"Run as normal user.bat" undoes it.

PHONE APP FILE
Put your phone app next to this file as PhoneDeckapp.apk (PhoneDeck-Phone.apk also works). It is installed on the phone when it is plugged in.
The deck pages come from the PC, so most updates never need a new APK. Only rebuild the APK (GitHub Actions) when the phone app's own code (PhoneDeck-Phone) changes.
