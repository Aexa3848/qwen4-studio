# Qwen4 Studio

Нативное десктопное приложение Windows (**PySide6 / Qt 6**, 100% без браузера) — локальная IDE и автономный ИИ-агент на базе **Qwen4-35B-A3B Abliterated (UD-Q4_K_XL)** и движка **PolyStrata**.

## Возможности

- **Нативная IDE на Qt 6:** тёмная тема Workly + тёмная шапка Windows 11, проводник с фильтром (`Ctrl+K`) и контекстным меню ПКМ, вкладки с подсветкой синтаксиса, номерами строк, масштабированием (`Ctrl+колесо`), поиском и заменой (`Ctrl+F` / `Ctrl+H`) с откатом `Ctrl+Z`, глобальным поиском (`Ctrl+Shift+F`) и встроенным мини-терминалом PowerShell (`Ctrl+\``).
- **Cursor / Antigravity-интеграция (`Ctrl+L`):** выделяешь код и нажимаешь `Ctrl+L` (или ПКМ → «Спросить / Исправить / Объяснить с Qwen4») — фрагмент прикрепляется с точным файлом и номерами строк.
- **Автономный ИИ-агент:** 10 инструментов (`get_system_info`, `list_processes`, `list_files`, `find_files`, `search_files`, `read_file`, `write_file`, `edit_file`, `delete_file`, `run_command`), 4 профиля (**Кодинг-агент**, **Системный ПК**, **Kali Linux**, **Обычный чат**) и 3 уровня мышления (включая **Глубокое 16K**).
- **Безопасность и откат:** авто-правки внутри рабочей папки + подтверждение для PowerShell/удаления/правок вне проекта, цветной **Diff** и кнопка **`[↩ Откатить правку]`** в 1 клик.
- **Vision и оффлайн-голос:** анализ скриншотов экрана (`📸 Экран`) и картинок (`📎 Файл`) через `mmproj-BF16.gguf` на CPU (0 МБ VRAM), а также оффлайн-диктовка микрофоном (`🎤 Голос`) через `faster-whisper` (`base` int8).
- **Мульти-чаты и трей:** сохранение диалогов, сворачивание в системный трей без выгрузки модели и защита от повторного запуска (`QLocalServer`).

## Тюнинг движка PolyStrata

Сохранённый конфиг лежит в `config/strata-qwen4-ud-q4_k_xl.json`:
- Контекст `32768`, 8-битный KV-кэш (`--kv q8_0`), температура `1.0`
- Все **8/8 MoE-экспертов** с побитовой точностью (`--defer-rank -1`, без `--tail-skip`)
- `--draft-head-q4` (MTP-драфтинг без потерь качества), `--ple-direct`, `--stage-ring 1 --stage-next 1`
- `--conversation-cache-mib 2048` для быстрого переключения между мульти-чатами
- Vision (`strata-vision.exe` + `mmproj-BF16.gguf`) на CPU

## Структура проекта

- `qt_app.py` — графический интерфейс Qt 6 (`Qwen4StudioWindow`, редактор, трей, чаты)
- `agent_core.py` — ядро агента, инструменты, `ModelManager`, `UndoStore`, `ChatStore`, `VoiceRecorder`
- `Launcher.cs` — исходник лаунчера (`Qwen4Studio.exe`) с пиксельной иконкой `qwen4_pixel.ico`
- `assets/` — фон (`hands-bg.png`) и пиксельный аватар (`pixel-coder.png`)
- `config/strata-qwen4-ud-q4_k_xl.json` — оптимальный конфиг PolyStrata

## Сборка лаунчера (Windows)

```powershell
C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe /target:winexe /win32icon:qwen4_pixel.ico /out:..\Qwen4Studio.exe Launcher.cs
```
