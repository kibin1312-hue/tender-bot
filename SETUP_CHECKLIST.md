# SETUP_CHECKLIST.md — Что нужно сделать вручную перед запуском

## 1. Получить EIS_API_TOKEN (официальный доступ к открытым данным ЕИС)

1. У компании уже есть квалифицированная ЭЦП (КЭП) на юрлицо.
2. Перейдите на портал: https://zakupki.gov.ru
3. Раздел: **integration/opendata** или **"Интеграция" → "Открытые данные"**.
4. Зарегистрируйте организацию / получите токен доступа для сервисов (individualPerson_token / сервис отдачи).
5. Скопируйте токен в `.env` → `EIS_API_TOKEN=...`

**Примечание:** Если токен ещё не получен — оставьте пустым. Бот будет работать в режиме `TENDER_SOURCE_MODE=scraper` (публичный поиск).

## 2. Telegram бот и chat_id

1. Создайте бота у [@BotFather](https://t.me/BotFather). Получите `TG_BOT_TOKEN`.
2. Узнайте свой chat_id:
   - Напишите `/start` боту [@userinfobot](https://t.me/userinfobot) или [@getmyid_bot](https://t.me/getmyid_bot)
   - Для группового чата: добавьте бота в группу и используйте бота-утилиту для получения ID группы.
3. Вставьте в `.env`:
   ```
   TG_BOT_TOKEN=123456:ABC-DEF...
   TG_CHAT_ID=987654321   # или -1001234567890 для супергруппы
   ```

## 3. SMTP (email-уведомления, опционально)

Если не нужны — оставьте пустыми. Бот просто пропустит канал.

Пример:
```
SMTP_HOST=smtp.yandex.ru
SMTP_PORT=587
SMTP_USER=bot@company.ru
SMTP_PASSWORD=...
SMTP_FROM=bot@company.ru
SMTP_TO=team@company.ru
```

## 4. LLM (для генерации текста предложения в КП)

1. Получите ключ OpenAI или любого совместимого провайдера (Groq, Together, локальный LiteLLM и т.д.).
2. Заполните:
   ```
   LLM_API_KEY=sk-...
   LLM_API_BASE_URL=https://api.openai.com/v1   # или ваш endpoint
   LLM_MODEL=gpt-4o-mini
   ```

Без ключа будет использоваться заглушка (см. код).

## 5. Первый запуск на VPS (после заполнения .env)

```bash
cd tender-bot
cp .env.example .env
# отредактируйте .env

docker compose up -d --build

# Применить миграции (на всякий случай)
docker compose exec bot alembic upgrade head

# Логи
docker compose logs -f bot
```

## 6. Замена шаблона КП на реальный

1. Подготовьте файл `.docx` от компании с плейсхолдерами **точно** в таком виде:
   - `{{tender_name}}`
   - `{{customer}}`
   - `{{price}}`
   - `{{deadline}}`
   - `{{our_proposal_text}}`
   - `{{url}}`
   - `{{external_id}}`
   - `{{company_name}}`
   - `{{generated_at}}`

2. Скопируйте:
   ```bash
   cp /path/to/real-kp-template.docx templates/kp_template.docx
   docker compose restart bot
   ```

## 7. Редактирование списка ключевых слов

Файл: `app/config.py` → `DEFAULT_KEYWORDS`

Или добавьте в БД:
```sql
INSERT INTO filters (keyword_list, is_active) VALUES ('["VR", "виртуальная реальность", "интерактивн"]', true);
```

## 8. Проверка работы

- После старта через 10-20 секунд бот должен прислать тестовый фетч (initial job).
- Нажмите "Подготовить КП" → получите файл.
- "Отправить" — отправит email (если в тендере есть контактный email).
- Если email не найден — бот честно скажет "Не нашёл... отправь вручную".

## 9. Дополнительно

- Логи: `docker compose logs --tail 200 bot`
- База: `docker compose exec db psql -U tender -d tenders`
- Обновление кода: `git pull && docker compose up -d --build`

Готово. После заполнения всех секретов бот полностью работоспособен.
