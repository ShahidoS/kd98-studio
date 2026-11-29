# Публикация v0.1.1

1. Открой корень исходников как Git-репозиторий. Сделай первый коммит от своего имени и отправь ветку `main` в пустой репозиторий на GitHub. [Импорт существующего кода](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github)
2. Дождись проверок **Checks** в Actions. Они выполняют тесты Studio и собирают публичные архивы без заводского образа. Для проверки прошивки используй локальный v502 и [команды EDG1](../firmware/README.md).
3. Создай черновик релиза с тегом `v0.1.1`. Возьми описание из [заметок к релизу](release-v0.1.1.md) и выбери **This is a pre-release**. [Релизы GitHub](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository)
4. Прикрепи три ZIP и `SHA256SUMS.txt` из готовой папки релиза. Для повторной сборки из корня репозитория запусти `python tools/package.py`. Файлы появятся в `dist`.
