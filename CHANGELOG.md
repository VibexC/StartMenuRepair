# Start-Menu-Repair-4.5.1

Windows x64 test build. Use Python 3.12 with Tcl/Tk and run Build_EXE.bat. Press F1 for the bundled notices. See [third-party notices](THIRD_PARTY_NOTICES.md).

# Changelog

## v4.5 — 2026-12-26
- Added persistent Change History.
- Added Undo for shortcuts and Installed Apps entries created by this tool.
- Added Redo for previously undone tool-created changes.
- Stores history in `%LOCALAPPDATA%\StartMenuRepair\history.json`.
- Retained folder scanning, manual EXE selection, Auto-check, selection highlighting, and personal Start Menu shortcut creation.

## v4.4
- Uses the current user's Start Menu folder to avoid requiring administrator permissions for shortcut creation.
- Keeps Installed Apps metadata in the current user's registry hive (HKCU).
