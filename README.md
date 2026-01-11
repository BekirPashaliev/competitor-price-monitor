# competitor-price-monitor

Скрипт для мониторинга **цены** и **наличия** одного и того же товара на разных маркетплейсах (сейчас: **Ozon**, **Wildberries**).
Результаты сохраняются в **SQLite** и выгружаются в ежедневные отчёты **CSV/XLSX** (плюс опциональный XLSX-дашборд).

---

## Возможности
- **ООП и расширяемость**: общий `BaseParser` + парсеры маркетплейсов. Добавление новой площадки = новый класс.
- **Надёжность**: ретраи + backoff, таймауты, “вежливые” задержки, ротация User-Agent.
- **Нормализация цены**: `"100 000 ₽"` → `100000.0`.
- **Наличие**: `is_available=True/False` (товар недоступен → `price=None` допустимо).
- **История**: SQLite база (`data/price_monitor.sqlite3`).
- **Экспорт**:
  - отчёт: `data/report_YYYY-MM-DD.csv|xlsx`
  - дашборд: `data/dashboard_YYYY-MM-DD.xlsx`
- **Отладка**: логи + снапшоты HTML/JSON при ошибках (чтобы понять, что сломалось).

---

## Структура проекта
```text
src/competitor_price_monitor/
  parsers/        # BaseParser + ozon/wildberries
  database/       # SQLite репозиторий
  analytics/      # расчёты/дашборд
  alerts/         # уведомления (Telegram)
  utils/          # парсинг цены, антибот-детект, selenium helpers
config.py         # SETTINGS + TARGETS
main.py           # CLI
data/             # локальные артефакты (БД/отчёты/логи/снапшоты)
```

---

## Установка
```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

---

## Быстрый запуск
Сбор данных + экспорт отчёта и дашборда:
```bash
python main.py run --export xlsx --dashboard xlsx --extended --workers 1
```

Где смотреть результат:
- отчёты: `data/`
- логи: `data/logs/app.log`
- снапшоты ошибок: `data/html_snapshots/`

---

## Команды CLI

### 1) Сбор данных (run)
```bash
python main.py run --export csv|xlsx|none --dashboard xlsx|none --date YYYY-MM-DD --extended --workers N
```

Полезные флаги:
- `--extended` — добавляет тех.колонки (raw/error/UA/timings) в экспорт.
- `--workers` — параллельность (обычно лучше `1` при Selenium и для снижения антибота).

### 2) Экспорт из уже собранной БД (export)
```bash
python main.py export --date YYYY-MM-DD --export csv|xlsx --dashboard xlsx|none --extended
```

### 3) Быстрая статистика за день (stats)
```bash
python main.py stats --date YYYY-MM-DD
```

---

## Настройка

Открой `config.py`:

- `TARGETS` — список целей мониторинга:
  - `shop`: `"ozon"` / `"wildberries"`
  - `product_name`: название для отчёта
  - `url`: ссылка на карточку товара

- `SETTINGS` — параметры (режим получения, ретраи, таймауты, пути, логирование и т.д.)

---

## Уведомления (Telegram, опционально)

В `config.py` есть `AlertSettings` (условия триггера: падение цены на % или на сумму).
Для Telegram задай переменные окружения:

```bash
# Windows (cmd)
set TELEGRAM_BOT_TOKEN=xxx
set TELEGRAM_CHAT_ID=yyy

# PowerShell
$env:TELEGRAM_BOT_TOKEN="xxx"
$env:TELEGRAM_CHAT_ID="yyy"
```

Запуск с включёнными алертами:
```bash
python main.py run --alerts-enabled --alerts telegram
```

---

## Troubleshooting

### Ozon: robot-check / captcha
Ozon может показывать проверку/капчу. Проект не “обходит” защиту, но можно снизить частоту,
переиспользуя реальный профиль Chrome (cookies/session):

```bash
# Windows (cmd)
set CHROME_USER_DATA_DIR=C:\Users\<YOU>\AppData\Local\Google\Chrome\User Data
set CHROME_PROFILE_DIR=Default
```

Рекомендации:
- на первый прогон временно поставь `headless=False` в `config.py`
- для Selenium держи `--workers 1`
- смотри снапшоты в `data/html_snapshots/` — там будет страница проверки

### Wildberries: различия по региону
WB может отдавать разное наличие/цену по региональным параметрам. В проекте используется внутренний JSON-эндпоинт;
если видишь `available=False` при “живом” товаре — проверь реализацию параметров запроса в `parsers/wildberries.py`.

---

## Разработка (опционально)
```bash
pip install -r requirements-dev.txt
pre-commit run -a
pytest -q
```

---

## Добавление новой площадки
1) Создай `src/competitor_price_monitor/parsers/<shop>.py` и унаследуйся от `BaseParser`.
2) Реализуй `parse_product(html, url, product_name)`.
3) Зарегистрируй парсер в реестре парсеров (в сервисе мониторинга).

---

## Важно
Сайты могут менять разметку и применять антибот-механизмы. Используй проект ответственно и соблюдай правила площадок.
