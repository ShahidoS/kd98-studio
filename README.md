# KD98 Studio

Редактор поклавишной RGB-подсветки Dark Project KD98 для Windows. Форк Akko Studio использует штатный потоковый режим клавиатуры. В редакторе доступны все 98 клавиш, включая цифровой блок.

## Запуск

1. Закрой фирменную программу Dark Project и другие приложения, которые управляют подсветкой клавиатуры.
2. Запусти **Start KD98 Studio.cmd** из распакованного Windows-архива или каталога [studio](studio). Понадобятся Windows, Python 3.10+ и Chrome или Edge.
3. Выбери сцену и нажми **На клавиатуру**. Предпросмотр доступен без подключённой клавиатуры.

Редактор работает на 127.0.0.1:29398. Сцены сохраняются на ПК в profile-kd98.json. При остановке потока KD98 сохраняет вид последнего кадра до переподключения кабеля. После отключения питания штатная анимация возвращается.

[Руководство Studio](studio/README.md) · [Форматы сцен и RGBPack SDK](docs/rgbpack-sdk.md) · [Протокол KD98](docs/kd98-usb.md)

## Сборка и проверка

    python tests/effects_smoke.py
    python tests/timing.py
    python tests/rgbpack_sdk.py
    python tests/kd98_protocol.py
    node tests/browser.cjs
    python tools/package.py

Исходный проект — [Akko Studio](https://github.com/ShahidoS/akko-studio). Лицензия — [MIT](LICENSE).
