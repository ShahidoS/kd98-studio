# KD98 Studio

Редактор поклавишной RGB-подсветки Dark Project KD98 для Windows. Studio использует штатный потоковый режим клавиатуры. В редакторе доступны все 98 клавиш, включая цифровой блок.

## Запуск

1. Закрой фирменную программу Dark Project и другие приложения, которые управляют подсветкой клавиатуры.
2. Запусти **Start KD98 Studio.cmd** из распакованного Windows-архива или каталога [studio](studio). Понадобятся Windows, Python 3.10+ и Chrome или Edge.
3. Выбери сцену и нажми **На клавиатуру**. Предпросмотр доступен без подключённой клавиатуры.

Редактор работает на 127.0.0.1:29398. Сцены сохраняются на ПК в profile-kd98.json. Studio передаёт анимацию до 90 кадров/с и регулярно обновляет статичные сцены. После остановки USB-вывода клавиатура возвращается к штатной подсветке через паузу.

В библиотеке 15 пресетов, пять с лимитом 90 FPS и десять с лимитом 60 FPS. Лимит выставляется при выборе пресета и регулируется вручную в диагностике.

[Руководство Studio](studio/README.md) · [Форматы сцен и RGBPack SDK](docs/rgbpack-sdk.md) · [Протокол KD98](docs/kd98-usb.md)

## Сборка и проверка

    python tests/effects_smoke.py
    python tests/timing.py
    python tests/rgbpack_sdk.py
    python tests/kd98_protocol.py
    node tests/browser.cjs
    python tools/package.py

[Подготовка релиза](docs/publish.md)

Исходный проект — [Akko Studio](https://github.com/ShahidoS/akko-studio). Лицензия — [MIT](LICENSE).
