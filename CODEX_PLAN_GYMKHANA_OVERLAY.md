# Gymkhana Overlay — план реализации для Codex

## 1. Цель проекта

Сделать локальное **кроссплатформенное desktop-приложение для macOS и Windows**, которое позволяет быстро синхронизировать POV-видео мотоджимханы со схемой трассы и автоматически отрисовывать поверх видео HUD:

**Порядок разработки:** разработка начинается на **macOS Apple Silicon (arm64)**, затем продолжается на **Windows x86_64** в том же Git-репозитории. macOS и Windows являются равноправными first-class target platforms; Windows не должен быть «портом после Mac», а Mac — «портом после Windows».

- схему трассы;
- движущуюся по заранее заданному маршруту точку текущего положения;
- прогресс прохождения трассы в процентах;
- таймер заезда.

Приложение реализует **Level 1** автоматизации: геометрия маршрута задаётся один раз вручную на схеме, а для каждого нового видео пользователь вручную ставит небольшое число временных контрольных точек. Между ними приложение само интерполирует положение мотоцикла на маршруте и рендерит анимацию.

В v1 **не использовать** GPS, optical flow, YOLO, SLAM или другое CV/ML. Главный критерий — предсказуемый и быстрый рабочий инструмент для монтажа.

---

## 1.1. Целевые платформы и принцип разработки

### Primary development flow

1. Первый этап разработки выполняется на **macOS arm64 (Apple Silicon)**.
2. Затем разработка продолжается на **Windows x86_64**.
3. Используется один Git-репозиторий, одна кодовая база, один `pyproject.toml` и один `uv.lock`.
4. Не создавать ветвь/форк «для Windows» или «для Mac».
5. Любые различия ОС должны быть маленькими, локализованными и иметь общий interface.

### Definition of cross-platform

Для MVP «кроссплатформенный» означает:

- source checkout запускается через `uv sync` + `uv run ...` на обеих ОС;
- project files переносимы между ОС;
- route geometry и sync data дают одинаковый результат;
- HUD renderer даёт одинаковую геометрию/тайминги (допустимы небольшие различия raster/font antialiasing);
- FFmpeg export работает на обеих ОС;
- UI не использует OS-specific workflow без необходимости.

---

## 2. Главный пользовательский сценарий

### Один раз для конкретной трассы

1. Пользователь создаёт проект трассы.
2. Загружает PNG/JPG со схемой.
3. При необходимости кадрирует изображение.
4. В редакторе маршрута проводит мышью единую траекторию от START до GOAL по фактическому порядку прохождения.
5. Приложение сохраняет эту траекторию в нормализованных координатах карты.
6. Опционально пользователь создаёт именованные checkpoint'ы: START, 1, 2, 3, ..., GOAL.

### Для каждого нового POV-видео

1. Пользователь открывает видео.
2. Видит видео и карту рядом.
3. Воспроизводит видео.
4. В характерных местах заезда ставит sync point:
   - ставит видео на нужный кадр;
   - кликает по текущей позиции на маршруте карты либо выбирает заранее созданный checkpoint;
   - приложение сохраняет пару `(video_time, route_progress)`.
5. Обычно достаточно 10–20 точек на минутный заезд.
6. Приложение автоматически строит непрерывную функцию положения между sync point'ами.
7. Пользователь включает Preview и проверяет движение точки, Progress и Timer.
8. Нажимает Render.
9. Получает готовый MP4 с наложенным HUD. Дополнительно можно экспортировать overlay-only видео с alpha.

---

## 3. Scope v1

### Обязательно

- Кроссплатформенный desktop GUI: **macOS arm64 + Windows x86_64**.
- Импорт видео MP4/MOV.
- Импорт карты PNG/JPG/WebP.
- Редактор маршрута поверх карты.
- Свободное рисование маршрута мышью от START до GOAL.
- Редактирование/очистка маршрута.
- Нормализация маршрута по длине от `s=0.0` до `s=1.0`.
- Video player с seek и покадровым шагом.
- Создание sync point'ов `(time_ms, s)`.
- Snap клика на ближайшую точку маршрута.
- Поддержка самопересекающейся трассы.
- Линейная интерполяция прогресса между sync point'ами.
- Marker на карте.
- Progress `%`.
- Timer `MM:SS.mmm`.
- Настройки внешнего вида HUD.
- Preview непосредственно в приложении.
- Экспорт готового видео с HUD.
- Сохранение/загрузка проекта.
- Autosave.
- Unit и integration tests.

### Не делать в v1

- Автоматическое распознавание конусов.
- GPS/IMU синхронизацию.
- Optical flow.
- Auto-detection START/GOAL.
- Несколько участников одновременно.
- Онлайн/облачный backend.
- Мобильное приложение.
- Сложный keyframe/easing editor.
- Полноценный NLE/video editor.

---

## 4. Рекомендуемый стек

Использовать Python 3.12.

### GUI

- `PySide6`
  - `QMainWindow`
  - `QGraphicsView/QGraphicsScene` для карты и маршрута
  - `QMediaPlayer + QVideoWidget/QVideoSink` для preview видео
  - стандартные Qt widgets для списков sync point'ов и настроек

### Управление окружением и зависимостями

- Использовать `pyproject.toml` как единственный декларативный источник Python-зависимостей.
- Для локальной разработки использовать **`uv`**.
- Коммитить `uv.lock`, чтобы Mac и Windows получали максимально одинаковый набор версий.
- `.venv/` никогда не коммитить.
- Не полагаться на глобально установленные Python-пакеты.

Ожидаемый запуск на обеих ОС:

```bash
uv sync
uv run python -m gymkhana_overlay
```

### Медиа

- `ffmpeg` + `ffprobe` для:
  - получения metadata;
  - финального encoding;
  - mux аудио;
  - создания готового MP4.

FFmpeg считать внешней runtime-зависимостью в MVP, но **не предполагать конкретное место установки**. Алгоритм поиска:

1. Проверить путь, явно сохранённый пользователем в настройках.
2. Проверить `shutil.which("ffmpeg")` и `shutil.which("ffprobe")`.
3. Проверить bundled binary, если он будет добавлен на этапе packaging.
4. Если не найден — показать понятный диалог выбора файла и сохранить выбранный путь.

Не зашивать пути вроде `/opt/homebrew/bin/ffmpeg`, `/usr/local/bin/ffmpeg` или `C:\\ffmpeg\\bin\\ffmpeg.exe`. Homebrew допустим только как инструкция разработчику на Mac, но приложение не должно зависеть от Homebrew.

### Rendering

- `Pillow` для raster drawing HUD.
- `numpy` для работы с RGBA frame buffers.
- собственная небольшая геометрия маршрута; SciPy не обязателен.

### Serialization

- `pydantic` для project/config models.
- JSON для файлов проекта.

### Tests

- `pytest`.
- `pytest-qt` для базовых GUI tests, где это оправдано.

### Packaging

После стабильного MVP использовать `PyInstaller` (либо эквивалент, если в ходе реализации будет доказано, что он создаёт проблему с Qt/FFmpeg):

- на macOS собирать `.app` **нативно на Mac**;
- на Windows собирать `.exe` **нативно на Windows**;
- не пытаться cross-compile Windows build с Mac или наоборот;
- первая целевая архитектура Mac — **Apple Silicon arm64**;
- первая целевая архитектура Windows — **x86_64**;
- Universal 2 и Intel Mac не входят в MVP.

Для личного запуска на Mac code signing/notarization не являются блокером MVP. Для публичного распространения позже предусмотреть Developer ID signing + notarization.

---

## 5. Архитектура проекта

Использовать стандартный `src` layout и не смешивать platform-specific код с domain-логикой.

Предлагаемая структура:

```text
gymkhana-overlay/
├── pyproject.toml
├── uv.lock
├── README.md
├── .gitignore
│
├── src/
│   └── gymkhana_overlay/
│       ├── __init__.py
│       ├── __main__.py
│       ├── app.py
│       ├── config.py
│       │
│       ├── domain/
│       │   ├── models.py
│       │   └── validation.py
│       │
│       ├── route/
│       │   ├── geometry.py
│       │   ├── resample.py
│       │   ├── projection.py
│       │   └── interpolation.py
│       │
│       ├── media/
│       │   ├── ffprobe.py
│       │   ├── ffmpeg.py
│       │   └── video_info.py
│       │
│       ├── render/
│       │   ├── hud_renderer.py
│       │   ├── overlay_stream.py
│       │   ├── compositing.py
│       │   └── styles.py
│       │
│       ├── ui/
│       │   ├── main_window.py
│       │   ├── project_page.py
│       │   ├── track_editor.py
│       │   ├── sync_editor.py
│       │   ├── preview_widget.py
│       │   ├── render_dialog.py
│       │   └── settings_panel.py
│       │
│       ├── services/
│       │   ├── project_service.py
│       │   ├── autosave_service.py
│       │   └── render_service.py
│       │
│       └── platform/
│           ├── __init__.py
│           ├── paths.py
│           └── ffmpeg_locator.py
│
├── tests/
│   ├── test_geometry.py
│   ├── test_projection.py
│   ├── test_interpolation.py
│   ├── test_project_io.py
│   ├── test_hud_renderer.py
│   ├── test_ffmpeg_locator.py
│   └── test_render_integration.py
│
└── examples/
    └── example_project/
```

UI не должен содержать domain-логику. Геометрия, интерполяция и rendering должны быть тестируемыми отдельно от Qt.

Каталог `platform/` должен оставаться **минимальным**. В него выносить только реальные различия ОС (например, поиск executable или application-data directories). Не создавать отдельные реализации всей программы для Mac и Windows.

### Кроссплатформенные ограничения — обязательные

1. Все filesystem paths — через `pathlib.Path`.
2. Не конкатенировать пути через `/`, `\` или строки.
3. Не использовать Windows-only API (`win32api`, registry и т.п.) в общей логике.
4. Не использовать macOS-only API в общей логике.
5. Не использовать `os.system(...)`.
6. Все subprocess запускать через `subprocess`/`QProcess` с **list of args**, `shell=False`.
7. Не писать shell-specific команды (`grep`, `sed`, `where`, `which`, `cmd /c`, `powershell`, `bash -c`) в runtime-коде приложения.
8. Для поиска executable использовать Python API (`shutil.which`) и явные пользовательские настройки.
9. Не считать файловую систему case-insensitive: имена модулей/ресурсов должны совпадать по регистру.
10. Не зависеть от конкретных path separators или drive letters.
11. Qt shortcuts задавать через `QKeySequence.StandardKey`, где возможно. Тогда Save/Undo автоматически соответствуют `Cmd` на macOS и `Ctrl` на Windows.
12. Финальный video render не должен зависеть от Qt Multimedia backend — только от FFmpeg. Qt Multimedia используется для интерактивного preview/player.

### Development workflow Mac → Windows

Проект должен поддерживать следующий сценарий без ручной пересборки структуры:

На Mac:

```bash
git clone <repo>
cd gymkhana-overlay
uv sync
uv run python -m gymkhana_overlay
```

После коммита/push тот же репозиторий открывается на Windows:

```powershell
git clone <repo>
cd gymkhana-overlay
uv sync
uv run python -m gymkhana_overlay
```

После `uv sync` пользователь продолжает разработку с того же commit без изменения исходников под ОС.

---

## 6. Модель данных

### Track map

Все координаты маршрута хранить **нормализованными относительно карты**:

```text
x ∈ [0, 1]
y ∈ [0, 1]
```

Это позволит менять физическое разрешение изображения карты без нарушения маршрута.

### Route

Маршрут — упорядоченный список точек от START к GOAL.

```json
{
  "points": [
    {"x": 0.62, "y": 0.94},
    {"x": 0.61, "y": 0.91},
    {"x": 0.64, "y": 0.88}
  ]
}
```

При сохранении вычислить:

- cumulative arc length;
- normalized route progress `s`;
- resampled dense polyline.

### Checkpoint

```json
{
  "id": "cp_03",
  "name": "3",
  "s": 0.274
}
```

Checkpoint привязан не к `(x,y)`, а к положению `s` вдоль маршрута.

### SyncPoint

```json
{
  "id": "sync_01",
  "time_ms": 12450,
  "s": 0.274,
  "label": "3"
}
```

Ограничения:

- `time_ms` строго возрастает;
- `s` не убывает;
- первый sync обычно `s=0`;
- последний sync обычно `s=1`.

### OverlaySettings

Пример:

```json
{
  "map_position": "top_right",
  "margin_x": 40,
  "margin_y": 40,
  "map_width_ratio": 0.25,
  "map_opacity": 0.92,
  "panel_enabled": true,
  "panel_opacity": 0.68,
  "marker_radius": 9,
  "marker_fill": "#00E5FF",
  "marker_outline": "#FFFFFF",
  "marker_glow": true,
  "progress_enabled": true,
  "timer_enabled": true,
  "time_precision_ms": 10
}
```

### Project file

Расширение можно использовать `.gko.json`.

```json
{
  "version": 1,
  "track": {
    "map_path": "assets/track.png",
    "route": {...},
    "checkpoints": [...]
  },
  "video": {
    "path": "ride.mp4"
  },
  "sync_points": [...],
  "overlay": {...}
}
```

**Обязательно использовать относительные пути относительно файла проекта для project-owned assets.** Проект, созданный на Mac, должен открываться на Windows после копирования каталога без правки JSON.

Не сохранять в project file абсолютные пути вида:

```text
/Users/name/Videos/ride.mp4
C:\Users\name\Videos\ride.mp4
```

Предпочтительный переносимый layout:

```text
my_run/
├── project.gko.json
├── assets/
│   └── track.png
├── route.json          # если route вынесен отдельно
├── sync_points.json    # если sync points вынесены отдельно
└── ride.mp4
```

В MVP допустимо хранить route/sync points внутри `project.gko.json`; главное — относительные file references. Если пользователь выбирает внешний файл, предложить `Copy into project` и сделать это default-поведением.

---

## 7. Редактор маршрута

Это одна из ключевых частей приложения.

### UI

Показывать карту во весь доступный viewport.

Toolbar:

- Draw route
- Edit route
- Erase/Clear
- Undo
- Redo
- Smooth
- Add checkpoint
- Delete checkpoint
- Save track

### Draw route

Основной режим — freehand.

Пользователь:

1. нажимает мышь у START;
2. ведёт курсор по маршруту;
3. отпускает у GOAL.

Во время движения sampling делать не на каждый mouse event, а только если расстояние от предыдущей точки больше заданного порога, например 2–4 screen px.

После окончания:

1. преобразовать screen coordinates → normalized map coordinates;
2. удалить слишком близкие точки;
3. выполнить мягкое smoothing без сильного изменения геометрии;
4. resample маршрут с равномерным шагом по arc length.

### Важное требование

Трасса может:

- пересекать сама себя;
- несколько раз проходить рядом с одной и той же областью;
- содержать петли.

Нельзя представлять маршрут просто как `y=f(x)` или граф без порядка. Это именно **ordered 1D path embedded in 2D**.

### Smoothing

В v1 не использовать spline, который может давать overshoot на тесных петлях.

Предпочтительно:

- Ramer–Douglas–Peucker для упрощения;
- 1–2 итерации Chaikin smoothing с малым коэффициентом;
- затем resample.

Должна быть кнопка `Reset smoothing`.

### Редактирование

После freehand пользователь должен иметь возможность:

- увидеть control points;
- перетащить отдельную точку;
- вставить точку между соседними;
- удалить точку;
- Undo/Redo.

Не нужно превращать это в полноценный vector editor.

---

## 8. Геометрия маршрута

После route editing построить dense polyline `P[0..N-1]`.

Для каждой точки вычислить cumulative distance:

```text
L[0] = 0
L[i] = L[i-1] + distance(P[i-1], P[i])
```

Общая длина:

```text
L_total = L[N-1]
```

Normalized progress:

```text
S[i] = L[i] / L_total
```

Функция `position_at_s(s)`:

1. найти сегмент, для которого `S[i] <= s <= S[i+1]`;
2. локально линейно интерполировать `P[i] → P[i+1]`.

Таким образом marker всегда находится строго на маршруте.

---

## 9. Projection click → route progress

При синхронизации пользователь кликает приблизительно по карте. Нужно snap'ить к маршруту.

Для каждого сегмента маршрута вычислить ортогональную проекцию клика на segment и расстояние до неё.

Каждый кандидат имеет:

```text
(distance_px, s, x, y, segment_index)
```

### Проблема самопересечений

В одной и той же `(x,y)` области может быть несколько разных `s`.

Поэтому нельзя просто брать глобально ближайший segment.

Использовать temporal constraints:

- если уже есть предыдущий sync point `prev_s`, отбрасывать кандидатов существенно меньше `prev_s`;
- если есть следующий sync point `next_s`, отбрасывать кандидатов больше `next_s`;
- из оставшихся брать ближайший.

Если остаются 2–3 почти одинаковых кандидата:

- показать их маленькими marker'ами;
- позволить переключать выбор клавишей `Tab`;
- отображать `progress %` каждого кандидата.

Это важно для трасс с петлями и перекрёстными траекториями.

---

## 10. Video sync editor

### Layout

Рекомендуемый экран:

```text
┌──────────────────────────┬──────────────────┐
│                          │                  │
│        VIDEO             │       MAP        │
│                          │       ●           │
│                          │                  │
├──────────────────────────┴──────────────────┤
│ timeline / position / playback controls     │
├─────────────────────────────────────────────┤
│ sync point table                             │
└─────────────────────────────────────────────┘
```

### Video controls

Обязательно:

- Play/Pause
- Seek slider
- current timestamp
- duration
- previous frame
- next frame
- jump -1 sec / +1 sec
- playback speed 0.25x / 0.5x / 1x

Shortcuts:

```text
Space       Play/Pause
Left        Previous frame
Right       Next frame
Shift+Left  -10 frames
Shift+Right +10 frames
A           Add sync point
Delete      Delete selected sync point
Cmd/Ctrl+S  Save (через `QKeySequence.StandardKey.Save`)
Cmd/Ctrl+Z  Undo (через `QKeySequence.StandardKey.Undo`)
```

### Добавление sync point

Workflow A — произвольная точка:

1. поставить видео на кадр;
2. нажать `A`;
3. кликнуть по маршруту;
4. snap → `s`;
5. сохранить `(time_ms, s)`.

Workflow B — checkpoint:

1. поставить видео на кадр;
2. выбрать checkpoint `3`;
3. `Add at current time`;
4. sync point получает `s` из checkpoint.

Оба режима должны сосуществовать.

### Таблица sync point'ов

Колонки:

- #
- Label
- Video time
- Progress
- Actions

Двойной клик по строке должен seek'ать видео на timestamp точки.

---

## 11. Интерполяция положения во времени

Основной алгоритм v1 — линейный.

Для соседних sync point'ов:

```text
(t0, s0)
(t1, s1)
```

для времени `t`:

```text
u = (t - t0) / (t1 - t0)
s(t) = s0 + u * (s1 - s0)
```

Затем:

```text
(x, y) = route.position_at_s(s(t))
```

### Поведение вне диапазона

- до START marker можно скрывать либо держать в `s=0`; настройка;
- Timer = 0 до START;
- после FINISH marker фиксируется в `s=1`;
- Timer после FINISH фиксируется на finish time;
- Progress после FINISH = 100%.

### Optional v1.1

Позже добавить monotonic cubic interpolation (PCHIP) как `Smooth speed`, но **не делать это обязательным для MVP**.

---

## 12. Timer

Timer не равен absolute timestamp видео.

Определить:

```text
start_time = timestamp sync point START
finish_time = timestamp sync point GOAL
```

Во время заезда:

```text
elapsed = current_video_time - start_time
```

Формат по умолчанию:

```text
00:31.428
```

Если видео ещё до start:

```text
00:00.000
```

После finish timer замораживается.

---

## 13. Progress

Основная формула:

```text
progress_percent = 100 * s(t)
```

Отображение по умолчанию:

```text
PROGRESS  42%
```

Настройка:

- integer;
- one decimal.

Важно: Progress отражает долю **длины заданной route polyline**, а не количество пройденных checkpoints.

---

## 14. HUD renderer

### Default layout

Размещать HUD справа сверху.

Пример логики:

```text
┌──────────── COURSE MAP ────────────┐
│                                    │
│          track map                 │
│                  ●                 │
│                                    │
├────────────────────────────────────┤
│ PROGRESS  42%      TIME  00:31.428 │
└────────────────────────────────────┘
```

### Map panel

Настройки:

- Position: top-right / top-left / bottom-right / bottom-left / custom.
- Width as `%` of video width.
- Margins.
- Map opacity.
- Dark panel on/off.
- Panel alpha.
- Rounded corners.
- Padding.

### Marker

Default:

- cyan/green fill;
- white outline;
- radius масштабируется от размера map panel;
- optional glow.

Marker должен быть заметен и на белой, и на тёмной части карты.

### Map background

Поддержать:

1. `Original image`.
2. `Near-white -> transparent` toggle.

Для режима white removal:

- вычислять alpha по luminance;
- threshold настраиваемый;
- не менять RGB цветных объектов.

Эта функция нужна, если схема имеет белый фон.

### Text

Минимально использовать один bundled/system font без экзотики.

Default labels:

```text
PROGRESS
TIME
```

Font size масштабируется от panel width.

---

## 15. Preview

Preview должен использовать тот же `HudRenderer`, что и финальный render, чтобы не было расхождений.

На каждом обновлении позиции видео:

1. получить current `t`;
2. вычислить `s(t)`;
3. вычислить marker position;
4. собрать HUD frame;
5. наложить HUD поверх preview кадра/viewport.

Не обязательно рендерить Preview в полном разрешении — можно использовать proxy resolution.

---

## 16. Финальный render

### Основной режим v1: baked-in MP4

Это приоритетный export, потому что он максимально совместим с CapCut.

Pipeline:

1. Получить source metadata через ffprobe:
   - width;
   - height;
   - fps;
   - duration;
   - audio presence.
2. Создавать RGBA HUD frames для каждого output frame.
3. Передавать их в ffmpeg через pipe либо временный encoded overlay stream.
4. ffmpeg overlay'ит HUD поверх исходного видео.
5. Сохранить MP4.
6. Audio сохранить/перекодировать в AAC.

Default video encoding:

```text
H.264 (libx264, если доступен в выбранной сборке FFmpeg)
CRF 18
preset medium
pixel format yuv420p
```

FFmpeg command строить одинаково через список аргументов. Не использовать platform shell quoting. Перед render проверять encoder availability; если `libx264` отсутствует в конкретной сборке FFmpeg, показать понятную ошибку/предложить совместимый fallback, но не менять silently качество/codec.

Пользовательские presets:

- Fast preview
- High quality

### Дополнительный export: overlay-only

Опционально после MVP:

- ProRes 4444 MOV with alpha;
- VP9 WebM alpha.

Но основной пользовательский путь должен работать даже без поддержки alpha в CapCut.

### Output naming

Например:

```text
ride_001_overlay.mp4
```

Не перезаписывать исходный файл.

---

## 17. Работа с FPS

Для MVP явно поддержать CFR video.

Через ffprobe определить:

- `avg_frame_rate`;
- `r_frame_rate`.

Если поток выглядит VFR:

- показать warning;
- позволить продолжить с `avg_frame_rate`;
- записать это ограничение в README.

Frame stepping должен вычислять frame duration из FPS.

Например для 60 fps:

```text
frame_duration ≈ 16.667 ms
```

Sync point желательно хранить в `time_ms`, но UI может также показывать frame index.

---

## 18. Project lifecycle

### New Project wizard

Шаги:

1. Project name/location.
2. Select track map.
3. Select video (optional на этом этапе).
4. Track editor.
5. Sync editor.
6. Render settings.

### Autosave

Autosave:

- после изменения route;
- после добавления/удаления sync point;
- после изменения overlay settings;
- дополнительно каждые 30 секунд при dirty state.

Хранить backup:

```text
project.gko.json.bak
```

---

## 19. Validation и ошибки

Перед render проверить:

- map file существует;
- video file существует;
- route содержит минимум 2 точки;
- route length > 0;
- минимум 2 sync point;
- timestamps строго возрастают;
- `s` не убывает;
- START/FINISH находятся внутри video duration;
- ffmpeg доступен;
- output path writable;
- все project-owned file paths корректно resolve относительно project directory независимо от ОС.

Показывать ошибки человеческим языком, а не traceback.

Пример:

```text
Sync point #7 находится раньше sync point #6 по времени.
Исправьте timestamp или удалите точку.
```

Traceback писать в log file.

---

## 20. Logging

Использовать стандартный Python `logging`.

Файл лога хранить в platform-appropriate application data directory через `QStandardPaths.AppLocalDataLocation` (или эквивалентный Qt API), а не в current working directory. Имя файла:

```text
gymkhana-overlay.log
```

Логировать:

- startup;
- ffmpeg path/version;
- loaded project;
- video metadata;
- render command;
- render progress;
- exceptions.

Не логировать каждый frame.

---

## 21. Render progress

Render dialog:

```text
Rendering...
████████████████░░░░  76%
00:42 / 00:55

[Cancel]
```

Использовать `ffmpeg -progress pipe:...` либо отслеживать generated frames.

Cancel должен корректно завершать subprocess и удалять incomplete temporary files.

---

## 22. Производительность

Не нужно генерировать полный 4K RGBA кадр в Pillow для каждого frame, если HUD занимает только правый верхний угол.

Оптимизация:

1. Рендерить только небольшой HUD canvas, например 500–900 px по ширине.
2. ffmpeg накладывает этот canvas в нужную позицию.
3. Map image заранее resize/cache.
4. Статические части HUD кэшировать:
   - panel;
   - map;
   - labels;
   - dividers.
5. На каждом кадре перерисовывать только:
   - marker;
   - progress value;
   - timer value.

Это позволит держать rendering overlay дешёвым; скорость итогового render в основном будет ограничена video encoder.

---

## 23. Тесты

### Unit tests: geometry

Проверить:

- cumulative length;
- normalization;
- `position_at_s(0)`;
- `position_at_s(1)`;
- midpoint;
- zero-length segment handling;
- self-intersection не ломает порядок маршрута.

### Unit tests: projection

- click рядом с прямым segment;
- click на vertex;
- self-crossing с constraints `prev_s`/`next_s`;
- выбор правильного candidate.

### Unit tests: interpolation

- anchor exactness;
- midpoint interpolation;
- clamp до start;
- clamp после finish;
- progress monotonicity.

### Unit tests: timer

- start;
- middle;
- finish freeze;
- formatting.

### Project IO

- roundtrip JSON;
- relative paths;
- roundtrip проекта, сохранённого с POSIX-style path semantics и открытого на Windows;
- roundtrip проекта, сохранённого на Windows и открытого на macOS;
- отсутствие абсолютных OS-specific paths в portable project fixture;
- invalid version;
- missing file warnings.

### HUD golden test

Сгенерировать несколько фиксированных HUD frames:

- 0%;
- 50%;
- 100%.

Сравнивать изображения с небольшим tolerance.

### Integration render test

1. Сгенерировать ffmpeg synthetic 3-second video.
2. Создать test map и route.
3. Добавить 3 sync points.
4. Render MP4.
5. Проверить:
   - файл существует;
   - duration близка к 3 s;
   - resolution совпадает;
   - fps совпадает;
   - frame в середине содержит HUD.

### Cross-platform smoke tests

На **macOS arm64** и **Windows x86_64** вручную или в CI проверить один и тот же sample project:

1. `uv sync`.
2. Запуск приложения.
3. Открытие одной и той же `.gko.json`.
4. Загрузка карты и видео по относительным путям.
5. Preview.
6. Render 3–10 секунд тестового ролика.
7. Проверка, что output корректно открывается.

Любая новая platform-specific зависимость считается blocker до проверки на обеих target platforms.

---

## 24. UX acceptance criteria

MVP считается готовым, если пользователь может выполнить следующий сценарий без редактирования JSON вручную:

1. Запустить приложение.
2. Создать проект.
3. Загрузить карту.
4. Провести маршрут от START до GOAL мышью.
5. Загрузить 1080p/60 fps video.
6. Поставить 10 sync point'ов.
7. Нажать Preview.
8. Увидеть точку, движущуюся строго по route.
9. Увидеть Progress и Timer.
10. Исправить любую sync point.
11. Render готового MP4.
12. Открыть его в CapCut.
13. Скопировать каталог проекта с Mac на Windows (или наоборот) и открыть его без редактирования путей/JSON.

Технические критерии:

- marker совпадает с sync point position с точностью до одного video frame;
- progress не идёт назад;
- timer не идёт до START и не продолжает после GOAL;
- output duration совпадает с input;
- output resolution совпадает с input;
- audio присутствует, если оно было во входном видео;
- исходный video никогда не изменяется;
- один и тот же portable project открывается на macOS arm64 и Windows x86_64;
- feature считается завершённой только если она не вносит необоснованную OS-specific зависимость.

---

## 25. Этапы реализации для Codex

### Этап 1 — skeleton + domain

Сделать:

- `pyproject.toml`;
- `uv.lock`;
- `src/` layout;
- application entrypoint;
- Pydantic models;
- project read/write;
- geometry module;
- interpolation;
- unit tests.

Не переходить дальше, пока unit tests геометрии не проходят.

### Этап 2 — Track editor

Сделать:

- load map;
- zoom/pan;
- freehand route drawing;
- route visualization;
- undo/clear;
- basic point editing;
- save route.

Добавить debug отображение `s=0`, `s=.25`, `.5`, `.75`, `1`.

### Этап 2.5 — ранний cross-platform smoke test

До начала большого video/UI слоя:

1. Закоммитить рабочий skeleton на Mac.
2. На Windows выполнить `git pull`/clone + `uv sync`.
3. Запустить минимальное приложение.
4. Открыть/сохранить project file.
5. Проверить FFmpeg discovery.
6. Исправить platform-проблемы **сейчас**, а не после завершения UI.

Этот этап обязателен, потому что разработка фактически будет продолжаться на Windows.

### Этап 3 — Video + sync editor

Сделать:

- video player;
- seek;
- current time;
- frame step;
- map рядом;
- click projection to route;
- Add/Delete sync point;
- sync point table;
- monotonic validation.

### Этап 4 — HUD preview

Сделать единый `HudRenderer`.

Preview должен показывать:

- map;
- marker;
- progress;
- timer.

На этом этапе не делать final encoding.

### Этап 5 — ffmpeg render

Сделать:

- ffprobe metadata;
- render overlay frames;
- ffmpeg composition;
- audio mux;
- render progress;
- cancel;
- integration test.

### Этап 6 — settings + polish

Сделать:

- marker style;
- panel opacity;
- map size;
- corner positioning;
- white-background removal;
- autosave;
- recent projects;
- logging;
- user-friendly errors.

### Этап 7 — packaging

Сделать:

- общий packaging config/script без hardcoded OS paths;
- PyInstaller `.app` build на macOS arm64;
- PyInstaller `.exe` build на Windows x86_64;
- macOS smoke test;
- Windows smoke test;
- README с установкой `uv` и FFmpeg для обеих ОС;
- sample portable project;
- документировать, что builds создаются нативно на соответствующей ОС.

Не делать signing/notarization обязательным для локального MVP.

---

## 26. Приоритеты реализации

Порядок важности:

1. Точность route geometry.
2. Удобная установка sync point'ов.
3. Предсказуемая интерполяция.
4. Совпадение Preview и Render.
5. Надёжный MP4 export.
6. Красивый HUD.
7. Дополнительные эффекты.

Если возникает выбор между красивым интерфейсом и корректной синхронизацией — выбирать синхронизацию.

---

## 27. Что оставить для v2

После рабочего v1 можно добавить:

- smooth/PCHIP interpolation;
- отображение уже пройденной части route другим цветом;
- вращающуюся стрелку вместо точки;
- split times по checkpoints;
- несколько layout presets;
- overlay-only alpha export;
- импорт телеметрии GoPro/Garmin;
- optical-flow speed estimation между anchors;
- автоматическую помощь по конусам;
- auto-sync на основе CV;
- сравнение двух заездов;
- ghost marker второго заезда;
- delta time к лучшему кругу.

Но эти функции не должны усложнять MVP.

---

## 28. Дополнительное требование к Codex

При реализации:

- сначала написать domain/geometry tests, затем UI;
- не смешивать Qt и rendering logic;
- не хранить route coordinates в screen pixels;
- не рассчитывать position marker непосредственно из пары `(x,y)` sync points — marker всегда должен двигаться по заранее заданному route;
- не использовать внешние web services;
- не добавлять ML/CV в первую версию;
- все subprocess вызовы ffmpeg делать безопасно через список аргументов, без shell string concatenation;
- не блокировать UI thread во время render;
- render выполнять в worker thread/process;
- все временные файлы удалять после успешного render или Cancel;
- проект должен быть пригоден для дальнейшего расширения, но без преждевременной микросервисной архитектуры;
- macOS arm64 и Windows x86_64 — равноправные target platforms;
- **не принимать PR/изменение, которое «временно работает только на текущем Mac», если нет объективной причины**;
- не сохранять OS-specific absolute paths в project files;
- использовать `pathlib.Path`, `shutil.which`, `QStandardPaths`, `QKeySequence.StandardKey`;
- не делать runtime-зависимость от Homebrew, PowerShell, bash, registry;
- при добавлении зависимости проверить наличие wheel/support для Python 3.12 на macOS arm64 и Windows x86_64;
- если Qt Multimedia ведёт себя по-разному на ОС, изолировать различия в preview; domain/render/export не должны от этого зависеть.

---

## 28.1. Инструкция Codex по первой сессии разработки на Mac

В первой coding-сессии на macOS Codex должен:

1. Создать Git-friendly skeleton с `src/` layout.
2. Настроить `pyproject.toml` и `uv.lock`.
3. Создать `.gitignore` минимум для `.venv/`, `__pycache__/`, `.pytest_cache/`, build/dist, IDE metadata и локальных render outputs.
4. Убедиться, что `uv sync` работает на macOS arm64.
5. Запустить `pytest`.
6. Запустить минимальный PySide6 window.
7. Реализовать FFmpeg locator без hardcoded Homebrew path.
8. Добавить portable project fixture с relative paths.
9. Зафиксировать команды для будущего Windows continuation в README.
10. Не начинать оптимизацию/красивый HUD до рабочего vertical slice.

После появления первой рабочей вертикали `map -> route -> 3 sync points -> preview marker -> short MP4 render` выполнить Windows smoke test как можно раньше.

---

## 29. Definition of Done для первой рабочей версии

Первая версия готова, когда на реальном видео мотоджимханы можно:

- загрузить нашу подготовленную схему трассы;
- один раз нарисовать последовательный маршрут;
- синхронизировать его с POV-видео примерно 10–20 кликами;
- получить плавно движущуюся точку без схода с маршрута;
- видеть текущие `%` и elapsed time;
- экспортировать обычный MP4, который без дополнительных действий импортируется в CapCut;
- сохранить проект на macOS, скопировать/`git pull` его на Windows и продолжить работу без исправления абсолютных путей;
- выполнить тот же сценарий в обратную сторону для sample project.

Главная метрика успеха: новый заезд после уже созданной схемы трассы должен размечаться пользователем за несколько минут, а не требовать ручной установки десятков/сотен keyframes в видеоредакторе.
