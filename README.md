# tender-bot

Production-ready MVP бота для ежедневного мониторинга тендеров на zakupki.gov.ru (ЕИС) с фильтрацией по тематике VR/интерактив/мультимедиа, уведомлениями в Telegram + Email и генерацией черновиков коммерческих предложений (КП).

**Важно:** Полностью автоматическая отправка откликов без явного подтверждения человека **отключена**. Всё проходит через апрув в Telegram.

## Архитектура (кратко)

- **Источники данных** (Strategy + Registry): `TenderSource`
  - `EISApiSource` — официальный REST/XML (с токеном `EIS_API_TOKEN`)
  - `EISScraperSource` — публичный HTML поиск (fallback, с задержками)
- Переключение: `TENDER_SOURCE_MODE=api|scraper`
- Фильтрация: ключевые слова (OR), диапазон цены (AND), регион (AND). Настраивается в коде/БД.
- Уведомления: aiogram 3 (Telegram) + SMTP (опционально)
- Генерация КП: `docxtpl` + LLM (OpenAI-совместимый) для текста предложения
- Хранение: SQLAlchemy (Postgres/SQLite)
- Планировщик: APScheduler (ежедневный запуск внутри процесса)
- Docker + docker-compose

## Структура проекта

```
.
├── app/
│   ├── sources/          # TenderSource, EIS API + Scraper
│   ├── bot.py            # aiogram handlers + flow апрува
│   ├── kp_generator.py   # docxtpl + LLM
│   ├── notifier.py       # TG + Email
│   ├── scheduler.py      # APScheduler job
│   ├── filters.py
│   ├── models.py
│   ├── database.py
│   ├── config.py
│   └── ...
├── templates/
│   └── kp_template.docx  # Пример шаблона (заменить!)
├── alembic/
├── tests/
├── docker-compose.yml
├── Dockerfile
├── main.py
├── requirements.txt
├── .env.example
├── README.md
└── SETUP_CHECKLIST.md
```

## Установка и запуск на существующем VPS (Ubuntu + SSH)

### 1. Подготовка сервера (один раз)

```bash
# Подключитесь по SSH
ssh user@your-vps-ip

# Обновите систему
sudo apt update && sudo apt upgrade -y

# Установите Docker + Compose (официальный способ)
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh
sudo usermod -aG docker $USER

# Перелогиньтесь или:
newgrp docker

# Проверьте
docker --version
docker compose version
```

### 2. Клонирование и настройка

```bash
git clone https://github.com/<username>/tender-bot.git
cd tender-bot

cp .env.example .env
nano .env   # или vim .env — заполните по SETUP_CHECKLIST.md
```

### 3. Сборка и запуск

```bash
docker compose up -d --build

# Посмотреть логи
docker compose logs -f bot

# Применить миграции (если не применились автоматически)
docker compose exec bot alembic upgrade head
```

### 4. Проверка

- Бот должен написать в ваш `TG_CHAT_ID` тестовое уведомление (через ~15 сек после старта).
- `/status` в чате с ботом покажет конфигурацию.
- Для принудительного запуска парсинга можно перезапустить контейнер или добавить временную команду.

### 5. Обновление

```bash
git pull
docker compose up -d --build
docker compose exec bot alembic upgrade head
```

### 6. Замена шаблона КП

Скопируйте реальный шаблон компании в `templates/kp_template.docx`.

**Обязательные плейсхолдеры, которые нужно сохранить:**
- `{{tender_name}}`
- `{{customer}}`
- `{{price}}`
- `{{deadline}}`
- `{{our_proposal_text}}`
- `{{url}}`
- `{{external_id}}`
- `{{company_name}}`
- `{{generated_at}}`

### 7. Изменение ключевых слов фильтрации

Отредактируйте в `app/config.py` массив `DEFAULT_KEYWORDS` или добавьте запись в таблицу `filters` БД.

## Разработка локально

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# заполните .env (минимум TG_*)

python -m pytest tests/ -v

# Запуск
python main.py
```

## Требования к безопасности (MVP)

- Нет слепой автоотправки.
- Все внешние вызовы имеют ретраи + логирование ошибок.
- Секреты только в `.env` (никогда не коммитить).
- Скрапер уважает задержки 2-5 сек, один запрос за раз.

## Лицензия

Внутренний инструмент компании.

---

По вопросам доработки (вторая площадка, реальный API ЕИС bulk XML, интеграция с ЭЦП для полной подачи) — обращайтесь к разработчику.
