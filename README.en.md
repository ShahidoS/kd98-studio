# KD98 Studio

A per-key RGB editor for the wired Dark Project KD98 on Windows. This fork of [Akko Studio](https://github.com/ShahidoS/akko-studio) uses the keyboard's stock RGB streaming protocol. Its layout includes all 98 keys and the number pad.

Run **Start KD98 Studio.cmd** from the Windows ZIP or the [studio](studio) directory. Use Windows, Python 3.10 or later, and Chrome or Edge. Close the vendor RGB software, select a scene, and enable USB output in the editor. Preview also works with the keyboard disconnected.

The editor uses 127.0.0.1:29398 and stores scenes on the PC in profile-kd98.json. After USB output stops, the keyboard holds the most recent frame. Unplugging and reconnecting the cable restores the built-in effect.

[KD98 USB protocol](docs/kd98-usb.md) · [Scene SDK](docs/rgbpack-sdk.md) · [MIT license](LICENSE)
