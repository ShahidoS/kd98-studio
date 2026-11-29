# Akko Studio

[Русский](README.md)

Windows RGB editor and EDG1 firmware patch for the wired Akko × Dark Project 5087S V2. The editor supports stackable effects, reactive lighting, per-layer clocks, keyframes, masks, and RGBPack import and export. The current interface and full documentation are in Russian.

1. Extract the Windows ZIP to a writable directory or use the repository's `studio` folder.
2. Run `Start Akko Studio.cmd` with Python 3.10+ and Chrome or Edge installed. Preview works with no attached device.
3. For USB output, use the [EDG1 build and recovery guide](firmware/README.md). The verified target reports VID:PID `3151:4010`, internal device ID `1495`, and firmware `v502`. EDG1 provides 88 key positions and 12 addressable side-light pairs.

The [RGBPack SDK](docs/rgbpack-sdk.md) describes the scene schema and local API. See the [USB protocol reference](docs/usb-protocol.md) for hardware communication.

The project's source code is available under the [MIT license](LICENSE). Build EDG1 locally with the exact vendor image specified in the guide. The project is independently maintained.
