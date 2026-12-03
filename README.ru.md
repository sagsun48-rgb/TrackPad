<p align="center"><a href="README.md">English</a> · Русский</p>

<p align="center"><img src="docs/banner_ru.png" alt="TrackPad"></p>

# TrackPad

Плеер-оверлей для Windows: переключает треки в Spotify и YouTube Music горячими клавишами, работает поверх игр.

- Большое окно в стиле glassmorphism и матовый вид
- Оверлей: Mini Bar, Glass Card, Neon Dot
- Свои горячие клавиши
- Языки: русский, English, Deutsch, українська
- Локальный профиль (имя и аватар), приветствия по времени суток

## Скриншоты

<p align="center"><img src="docs/home_ru.png" width="49%"> <img src="docs/design_ru.png" width="49%"></p>
<p align="center"><img src="docs/overlays_ru.png" width="98%"></p>

## Скачать без Python

Скачай `TrackPad-windows.zip` на странице **Releases**, распакуй и запусти `TrackPad.exe`.

Windows может показать предупреждение SmartScreen, потому что приложение не подписано. Нажми **Подробнее → Выполнить в любом случае**.

## Запуск из исходников

Нужен Python 3.10+ на Windows 10/11.

```
start.bat
```

Он сам поставит зависимости из `requirements.txt` и запустит приложение.

## Данные и логи

`%APPDATA%\TrackPad`: `config.json`, `log.txt`, `overlay.log`, `webview.log`.

## Сборка TrackPad.exe

На GitHub: **Actions → Build TrackPad.exe → Run workflow** соберёт exe на Windows, архив появится в *Artifacts*. Если отправить тег вида `v3.1`, сборка опубликуется как Release.

Локально на Windows: дважды щёлкни `build_exe.bat`. Готовое приложение будет в `dist\TrackPad\TrackPad.exe`.

## Сборка интерфейса

`python build_ui.py` собирает `ui.html` из `ui_src/`. Нужна папка иконок Lucide (`npm i lucide-static`).
