# Start Menu Repair 4.5.1

Windows x64 test build. Use Python 3.12 with Tcl/Tk and run Build_EXE.bat. Press F1 for the bundled notices. See [third-party notices](THIRD_PARTY_NOTICES.md).

Windows utility to scan selected drives and folders, identify likely application executables, create personal Start Menu shortcuts, and optionally add user-level Installed Apps entries.

## v4.5 — Change History & Undo/Redo
- Records successful shortcut creations and Installed Apps registrations.
- Stores history persistently in `%LOCALAPPDATA%\StartMenuRepair\history.json`.
- Undo removes only the shortcut or registry entry created by this tool.
- Redo recreates the recorded change.
- Existing shortcuts and existing uninstall registry entries are not intentionally overwritten.

## Run
Install Python 3 on Windows, then double-click `Run-StartMenuManager.bat`.

## Important
Installed Apps registration is metadata only. It does not install an application or provide a real uninstaller. Its generated uninstall action removes only the registration entry created by Start Menu Repair. Review selected executables before applying actions.
