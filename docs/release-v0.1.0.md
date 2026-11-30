# KD98 Studio v0.1.0

## Русский

Первый предварительный выпуск редактора RGB для проводной Dark Project KD98 на Windows.

- Поклавишная анимация для всех 98 клавиш, включая цифровой блок.
- 15 готовых пресетов. Пять выставляют лимит 90 FPS, десять — 60 FPS. В диагностике доступна ручная настройка от 15 до 90 FPS.
- Редактор слоёв и ключевых кадров, реакции на нажатия, звук и игровые данные, импорт и экспорт JSON и RGBPack.
- USB-вывод использует штатный потоковый режим. Studio периодически обновляет статические кадры и повторяет подключение после сбоя.

Для запуска распакуй Windows-архив и открой **Start KD98 Studio.cmd**. Нужны Windows, Python 3.10+ и Chrome или Edge. Для предпросмотра достаточно ПК. Для вывода на клавиатуру подключи KD98 кабелем и нажми **На клавиатуру**.

Исходники, тесты и справочник SDK доступны в архиве `KD98-Studio-0.1.0-source.zip`. Контрольные суммы обоих архивов приведены в `SHA256SUMS.txt`.

## English

The first preview release of the RGB editor for the wired Dark Project KD98 on Windows.

- Per-key animation for all 98 keys, including the number pad.
- 15 built-in presets. Five set a 90 FPS USB limit, and ten set a 60 FPS limit. The Diagnostics slider lets you adjust the limit from 15 to 90 FPS.
- Layer and keyframe editing, reactive effects, audio and game inputs, and JSON and RGBPack import and export.
- USB output uses the keyboard’s built-in streaming mode. Studio refreshes static frames and retries the connection after a transfer failure.

Extract the Windows ZIP and run **Start KD98 Studio.cmd**. You’ll need Windows, Python 3.10 or later, and Chrome or Edge. To send effects to the keyboard, connect the KD98 by USB and enable keyboard output in Studio.

The source code, tests, and SDK reference are in `KD98-Studio-0.1.0-source.zip`. Both archive checksums are in `SHA256SUMS.txt`.
