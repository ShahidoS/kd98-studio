# KD98 Studio

A per-key RGB editor for the wired Dark Project KD98 on Windows. Studio uses the keyboard's stock RGB streaming protocol and supports all 98 keys, including the number pad.

The Windows x64 MSI built with `tools/build_msi.py` is unsigned, bundles Python and installs per user. Profiles are kept in `%LOCALAPPDATA%\KD98 Studio\Profiles`. The portable version stores settings next to the application. Fn and Base writes are experimental and replace an entire layer. The previous layer cannot be read back. Fn + J and Fn + P were verified on a KD98. Base writes were not tested on hardware.

Run **Start KD98 Studio.cmd** from the Windows ZIP or the [studio](studio) directory. Use Windows, Python 3.10 or later, and Chrome or Edge. Close the vendor RGB software, select a scene, and enable USB output in the editor. Preview also works with the keyboard disconnected.

The editor uses 127.0.0.1:29398 and stores scenes on the PC in profile-kd98.json. Studio streams animation at up to 90 FPS and refreshes static scenes periodically. The keyboard returns to its built-in effect after USB output stops.

The library includes five presets with a 90 FPS USB limit and 26 with a 60 FPS limit. Selecting a preset sets its USB limit. The diagnostics slider lets you adjust it manually.

[KD98 USB protocol](docs/kd98-usb.md) · [Scene SDK](docs/rgbpack-sdk.md) · [MIT license](LICENSE)
