# MHW NativePC Mod Manager

A simple desktop tool for installing and uninstalling **Monster Hunter: World** mods that use the `nativePC` folder structure. It works with mod folders and with `.zip`, `.7z` and `.rar` archives, keeps track of which mod owns which file, and helps you resolve conflicts when two mods change the same file.

> Unofficial fan-made tool. Not affiliated with or endorsed by Capcom. *Monster Hunter* is a trademark of Capcom Co., Ltd.

## Features

- **Folders and archives:** install mods from folders or from `.zip`, `.7z` and `.rar` archives, with no manual extraction.
- **File ownership tracking:** the manager remembers which mod installed each file, so uninstalling removes only what that mod added.
- **Conflict detection:** if a mod would overwrite files from another mod (or untracked files already in your game folder), you choose what happens, either for everything at once or file by file.
- **Safe uninstall:** files shared with other installed mods are preserved, and empty folders are cleaned up afterwards.
- **Clear status:** each mod shows as *Installed*, *Partially installed* or *Not installed*.
- **Search and filters:** find mods by name and filter by *All*, *Installed* or *Not Installed*.
- **Select All:** use the **Select All** button or press `Ctrl+A` to select every installable mod in the list.
- **Structure warnings:** mods that don't contain a `nativePC` folder stay in the list, marked with a warning, so you can see what needs fixing. They can't be selected for installation.
- **Fast and responsive:** the mods folder is scanned in the background and cached, so large libraries don't freeze the window.
- **Already-installed mods are recognized:** if files in your game folder are identical to a mod in your library, they are adopted automatically.

![Janela principal](docs/MHWModManagerMenu.png)
![Tela de conflitos](docs/MHWModManagerConflict.png)

## Requirements

- Windows 10 or 11
- Monster Hunter: World (PC)

No Python and no extra programs are needed. 7-Zip is bundled for `.rar` support.

## Installation

1. Go to the [**Releases**](https://github.com/GiordanoRazzolini/mhw-nativepc-mod-manager/releases) page and download `MHWModManager.zip` from the latest release.
2. **Extract the zip** to a folder of your choice (do not run the program from inside the zip).
3. Open `MHWModManager.exe` from the extracted folder.

### Windows SmartScreen or antivirus warnings

The executable is not digitally signed, because code-signing certificates are paid. Because of that:

- Windows may show **"Windows protected your PC"**. Click **More info → Run anyway**.
- Some antivirus programs may flag the file as suspicious. This is a known false positive with programs packaged with PyInstaller.

You don't have to take this on trust. The source code is in this repository, and the release files are built automatically by GitHub Actions from that code (see the *Actions* tab). You can also build it yourself, as described below.

## Getting started

### First launch

On the first launch, the manager asks you to select two folders:

1. **Mods Library folder:** the folder where you keep your downloaded mods. It can contain mod folders and `.zip`, `.7z` and `.rar` files.
2. **Game nativePC folder:** the `nativePC` folder inside your Monster Hunter: World installation. If you pick the game's main folder, the manager uses its `nativePC` subfolder automatically.

You can change either folder at any time with the **Browse** buttons.

### Installing mods

1. Select one or more mods in the list (hold `Ctrl` or `Shift`, or use **Select All**).
2. Click **Install Selected**.
3. If there are no conflicts, the files are copied right away and a progress window shows the status.

### Uninstalling mods

Select the installed mods and click **Uninstall Selected**. Only the files that mod installed are removed. Files shared with another installed mod are kept.

### Resolving conflicts

When a mod would overwrite files that already exist, a **File Conflict Detected** window lists every conflicting file, who currently owns it and which mod is incoming. You have three choices:

- **Replace Old Mod(s) Completely:** uninstalls the conflicting old mod(s) first, then installs the new one.
- **Install Using Per-File Decisions:** mixes files from both mods. Double-click a row to switch it between *Install New* and *Keep Existing*, or use the quick buttons (**All files** / **Selected files**), then confirm.
- **Cancel:** nothing is changed.

## What counts as a valid mod

A mod is valid when it contains a `nativePC` folder:

- a folder that has a `nativePC` subfolder, or
- an archive that has `nativePC` at the top level (or inside a single wrapper folder).

Anything else is shown in the list with a **⚠ Missing nativePC structure** warning and is not installed.

## Good to know

- **No backups of game files.** When you choose *Install New* for a file that already exists, it is overwritten. To restore the original game files, use Steam's **Verify integrity of game files**.
- **Back up your saves** before modding, and use mods at your own risk. Some mods may not be compatible with the current game version or with online play.
- **Refresh List** rescans your mods folder. This is useful after adding or removing mods outside the manager.
- The first scan of a large library can take a moment (especially with many `.rar` files). Results are cached, so later launches are much faster.

## Where your data is stored

Settings, the file-ownership record and the scan cache are saved in:

```
%LOCALAPPDATA%\MHWModManager\modmanager_data.json
```

Updating the program does not touch this file. Deleting it resets the manager to its first-launch state, though files already installed in your game folder stay where they are.

## Building from source

Requirements: Python 3.10 or newer and (for `.rar` support) [7-Zip](https://7-zip.org).

Run directly from the code:

```bash
pip install -r requirements.txt
python modmanager.py
```

Build the packaged release (Windows, requires 7-Zip installed in `C:\Program Files\7-Zip`):

```bat
build.bat
```

The result is `dist\MHWModManager.zip`.

### Releases

Releases are built automatically by GitHub Actions. Pushing a version tag creates a release with the zip attached:

```bash
git tag v1.0.0
git push origin v1.0.0
```

## Built with

- Python and Tkinter for the interface
- [py7zr](https://github.com/miurahr/py7zr) for `.7z` archives
- [rarfile](https://github.com/markokr/rarfile) for reading `.rar` archives
- [7-Zip](https://7-zip.org) (bundled) for extracting `.rar` archives. 7-Zip is licensed under the GNU LGPL, with an additional unRAR restriction. Its license is included in the release.
- [PyInstaller](https://pyinstaller.org) for packaging

## Reporting problems

Found a bug or have an idea? Open an [issue](https://github.com/GiordanoRazzolini/mhw-nativepc-mod-manager/issues) and include:

- what you were doing and what you expected to happen,
- the mod's name and format (folder, zip, 7z or rar),
- the exact error message, if there was one.
