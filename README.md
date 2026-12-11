# Kittygram API — жалобы и модерация

Репозиторий проекта — https://github.com/vvademecum/kittygram.

```sh
git clone git@github.com:vvademecum/kittygram.git
cd kittygram
cp -n .env.example .env
```

## Демонстрация жалоб и модерации

Для контейнерного запуска из корня проекта заполните `.env` и выполните:

```sh
docker compose up --build -d
docker compose ps
docker compose exec app python manage.py createsuperuser --username moderator
```

Для нового тома PostgreSQL задайте одинаковые значения `DB_PASSWORD` и
`POSTGRES_PASSWORD`. При использовании существующего тома сохраните действующие
учётные данные базы. Сервис применяет миграции при запуске. API доступен по
`http://127.0.0.1:8000`. Для учебного запуска на удалённом сервере используйте
`ssh -N -L 8000:127.0.0.1:8000 user@server` с рабочей станции.

Импортируйте `moderation.postman_collection.json` в Postman. Укажите пароль
модератора в `moderator_password` и пароль для трёх новых демонстрационных
пользователей в `demo_password`. 

| Метод и путь | Действие |
| --- | --- |
| `GET /api/report-reasons/` | Список кодов и наименований причин для авторизованного пользователя. |
| `POST /api/reports/` | Жалоба на видимую чужую карточку по полям `cat`, `reason`, `description`. |
| `GET /api/reports/` | Автор видит свои жалобы, сотрудник видит все. Фильтры `status`, `reason` и параметр страницы `page`. |
| `GET /api/reports/{id}/` | Жалоба и решение по ней. |
| `POST /api/reports/{id}/review/` | Сотрудник с флагом `is_staff` передаёт `outcome` (`dismissed` или `hidden`) и пояснение `note`. |

Для всех маршрутов жалоб передайте `Authorization: Bearer <access_token>`.
Повторная жалоба того же автора на карточку возвращает 400,
попытка повторного решения возвращает 409. Скрытая карточка доступна на чтение
сотрудникам и исключается из выдачи котов обычным пользователям и из состава подборок.

Swagger UI доступен по `/api/docs/`, схема OpenAPI находится по `/api/schema/`.

