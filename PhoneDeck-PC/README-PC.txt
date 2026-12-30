PhoneDeck (PC side)
===================

This folder is for running DECK from its source files. The easy way is DECK-Setup.exe in the PC-Setup folder.

Everything starts from PhoneDeck.bat  (double-click; it shows a small menu)

  1  Start PhoneDeck and open DECK
  2  Open DECK only
  3  Check for problems (writes PhoneDeck-diagnosis.txt: send it if something is wrong)
  4  Install: packages + start with Windows (do this once)
  5  Run as administrator (only for Bluetooth device control)
  6  Back to normal user
  7  Build PhoneDeck.exe (optional)
  8  Clean up old files

First time:
 1. Install adb (Android platform-tools) and Python 3.12 (tick "Add python.exe to PATH").
 2. Double-click PhoneDeck.bat and press 4.
 3. Plug the phone in (USB debugging on). PhoneDeck opens on it by itself.

Updating: drag the update zip onto DECK. It installs, restarts PhoneDeck and reopens DECK. No rebuild.
