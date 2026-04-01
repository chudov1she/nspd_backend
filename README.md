# NSPD Backend (FastAPI)

Базовый backend с API для пользователей, JWT-авторизацией и health-check.

## Запуск

1. Установите зависимости:
   - `pip install -e .`
2. Скопируйте `.env.example` в `.env` и при необходимости поменяйте значения.
3. Запустите сервер:
   - `uvicorn app.main:app --reload`

При первом запуске, если пользователей в БД нет, backend автоматически создаст базового пользователя.
Если `ADMIN_PASSWORD` не задан, пароль будет сгенерирован и выведен в логах сервера.

## Режим выполнения задач

- `TASK_EXECUTION_MODE=emulated` — текущая эмуляция этапов.
- `TASK_EXECUTION_MODE=real` — боевой pipeline: parsing -> api_lookup -> map_generation -> excel_build.
- `API_SIMULATION_MODE=true` позволяет запускать боевой pipeline без внешних API ключей (с тестовыми данными).
- Карты строятся только для земельных участков (`USE_MAP_GENERATION=true`).

## Документация

- Swagger UI: `http://127.0.0.1:8000/docs`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

## API (v1)

- `GET /api/v1/health/ping`
- `POST /api/v1/auth/login`
- `POST /api/v1/auth/refresh`
- `GET /api/v1/users`
- `POST /api/v1/users`
- `GET /api/v1/users/{user_id}`
- `PATCH /api/v1/users/{user_id}`
- `PATCH /api/v1/users/{user_id}/password`
- `DELETE /api/v1/users/{user_id}`

## JWT flow

- `login` возвращает `access_token` и `refresh_token`.
- `access_token` используется для доступа к защищенным `users` endpoint.
- Когда `access_token` истекает, вызывайте `POST /api/v1/auth/refresh` с `refresh_token`,
  чтобы получить новую пару токенов.
- `refresh_token` хранится в таблице `refresh_tokens` и ротируется при каждом обновлении.
