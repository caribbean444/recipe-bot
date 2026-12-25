<div align="center">

# На вкус · RecipeBot

**Личная книга рецептов в Telegram**

Отправьте боту ссылку на блюдо, выберите продукты для покупки<br>
и откройте на кухне пошаговый рецепт с фотографиями.

![Python](https://img.shields.io/badge/Python-3.12-315A78?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![aiogram](https://img.shields.io/badge/aiogram-3-258BBD?style=flat-square&logo=telegram&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-365B79?style=flat-square&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2078BE?style=flat-square&logo=docker&logoColor=white)

[Быстрый старт](#start) · [Telegram](#telegram) · [Docker](#docker) · [Архитектура](#architecture) · [API](#api) · [Тесты](#tests)

<a href="docs/book.png"><img src="docs/book.png" width="31%" alt="Книга рецептов с фильтрами по коллекциям"></a>
<a href="docs/dish.png"><img src="docs/dish.png" width="31%" alt="Карточка блюда с ингредиентами"></a>
<a href="docs/list.png"><img src="docs/list.png" width="31%" alt="Список покупок с отметками"></a>

</div>

## От ссылки до ужина

Допустим, вы нашли [суп с фрикадельками и лапшой на RussianFood](https://www.russianfood.com/recipes/recipe.php?rid=150684). Лапша уже есть дома, а за фаршем нужно зайти в магазин.

1. **В чате** отправьте ссылку отдельным сообщением. Бот сохранит ингредиенты, шаги, доступные фотографии и адрес источника.
2. **В Mini App** откройте блюдо, оставьте галочки только у недостающих продуктов и нажмите **«В покупки»**.
3. **В магазине** отправьте боту `/list` или откройте список в приложении. Отметьте купленное и очистите отмеченные позиции.
4. **На кухне** нажмите **«Готовить по шагам»**. Сохранённые фотографии и инструкции останутся в книге, даже если исходная страница исчезнет.

Семейный рецепт можно ввести вручную. Любое блюдо можно отредактировать, добавить в избранное или отнести к своей коллекции. Поиск работает по части названия.

<a id="start"></a>

## Быстрый старт

Для локального демо нужен **Python 3.12**. SQLite подключается автоматически. Токен бота, Docker и сборка фронтенда не требуются.

В корне проекта рядом с `alembic.ini` выполните команды в **Windows CMD**.

```cmd
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m uvicorn app.main:app
```

<details>
<summary><b>Linux и macOS</b></summary>

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m uvicorn app.main:app
```

</details>

Откройте **[книгу рецептов](http://127.0.0.1:8000)** или **[Swagger UI](http://127.0.0.1:8000/docs)**. При первом входе появятся шесть готовых рецептов. Чтобы проверить импорт, выберите **«+ Рецепт» → «По ссылке»** и вставьте ссылку из примера выше.

> [!WARNING]
> Когда `BOT_TOKEN` и `WEBAPP_URL` пусты, все посетители работают с одной гостевой книгой в `recipes.db`. Используйте этот режим только локально. После подключения Telegram гостевые записи остаются в отдельной книге.

<a id="telegram"></a>

## Подключение Telegram

1. Создайте бота командой `/newbot` в [@BotFather](https://t.me/BotFather). Для этого бота отключите webhook и остановите другие процессы polling.
2. Подготовьте публичный HTTPS-домен. Настройте обратный прокси на `127.0.0.1:8000` для всего приложения, включая `/api` и `/static`. Открывайте доступ после выхода из деморежима.
3. Создайте `.env` по образцу [`.env.example`](.env.example). В Windows CMD выполните `copy .env.example .env`, если файла ещё нет.
4. Заполните обе переменные и перезапустите сервер командой `python -m uvicorn app.main:app`. Используйте один процесс без `--reload`, поскольку FastAPI запускает polling вместе с API.

```dotenv
BOT_TOKEN=токен_из_BotFather
WEBAPP_URL=https://recipes.example.com
```

Не публикуйте `.env` в Git. При запуске приложение зарегистрирует команды и кнопку **«Книга»** в личном чате.

| Отправьте боту | Что произойдёт |
| --- | --- |
| `/start` | Откроется приветствие с кнопкой Mini App |
| `/book` | Можно будет листать рецепты |
| `/favorites` | Бот покажет избранное |
| `/list` | Бот покажет список покупок |
| `спагетти` | Бот найдёт блюда по названию |
| Ссылку на рецепт | Бот попробует импортировать блюдо |

Бот и Mini App используют одну книгу. Если приложение было открыто во время изменений в чате, переоткройте его, чтобы увидеть новые данные.

<a id="docker"></a>

## Docker Compose и PostgreSQL

Создайте `.env` из шаблона и задайте `DB_PASSWORD` из случайных латинских букв и цифр. Для локального демо оставьте обе переменные Telegram пустыми. Перед запуском остановите локальный Uvicorn, если он занимает порт 8000.

```bash
docker compose up -d --build
docker compose logs -f app
```

[Compose](compose.yaml) поднимает PostgreSQL 16 и приложение. При старте контейнер применяет миграции. Для остановки выполните `docker compose down`. Данные сохранятся в именованном томе `recipes`.

> [!NOTE]
> SQLite и PostgreSQL хранят разные книги. Автоматического переноса между ними нет. Перед обновлением сделайте резервную копию базы вместе с фотографиями.

<a id="architecture"></a>

## Архитектура

Обработчики Telegram и HTTP вызывают одни и те же функции в [book.py](app/book.py). Поэтому проверка владельца, импорт и обработка повторных записей работают одинаково в обоих интерфейсах.

```mermaid
flowchart LR
    chat["Чат Telegram"] --> bot["aiogram 3"]
    web["Mini App"] --> api["FastAPI"]
    bot --> core["Книга рецептов"]
    api --> core
    core --> db[("SQLite / PostgreSQL")]
    core --> parser["Импорт рецептов"]
    parser --> site["Сайт с рецептом"]
    style core fill:#17594a,color:#fff,stroke:#17594a
```

### Как разделены данные

- **Вход.** [FastAPI](app/main.py) проверяет подпись Telegram `initData` и срок действия в 24 часа. При ошибке сервер возвращает `401`. Для обновления данных входа достаточно заново открыть Mini App.
- **Владение.** В [моделях SQLAlchemy](app/db.py) поле `owner` хранит Telegram ID. Запрос к рецепту проверяет одновременно его ID и владельца. Чужой рецепт возвращает `404`. Каждый пользователь получает свои копии стартовых блюд.
- **Дубликаты.** Пара `(owner, source)` уникальна для рецептов со ссылкой. Один и тот же рецепт могут сохранить разные люди. В покупках уникальна пара `(owner, label)`. Одинаковые строки объединяются, количества в разных единицах не суммируются.

### Как устроен импорт

[Импортёр](app/importer.py) загружает страницу через aiohttp, проверяет адреса и перенаправления, ограничивает время и объём загрузки. Для известных сайтов используется [recipe-scrapers](https://github.com/hhursev/recipe-scrapers). Резервный вариант читает разметку `Recipe` из JSON-LD. Для RussianFood дополнительно обрабатываются кодировка Windows-1251 и фотографии отдельных шагов.

Pillow уменьшает изображения. Шаги, ингредиенты и фотографии хранятся вместе в JSON для SQLite или JSONB для PostgreSQL. Это упрощает резервное копирование небольшой книги, но увеличивает размер базы.

<details>
<summary><b>Ограничения импорта и публичного запуска</b></summary>

- Одновременно обрабатывается до трёх ссылок. Сохраняется до 21 изображения на рецепт, включая обложку. Поддерживаются JPEG, PNG и WebP.
- Если сайт не указал время или число порций, проверьте значения по умолчанию — 0 минут и 1 порция.
- Фотография шага привязана к его тексту. При изменении текста прежняя фотография отвязывается.
- Страницы за авторизацией, PDF, видео и рецепты, которые появляются только после выполнения JavaScript, могут не импортироваться. В таком случае используйте ручной ввод.
- Перед публичным запуском ограничьте частоту запросов и доступ сервера к внутренним сетям при загрузке страниц. Не записывайте заголовки авторизации в логи и не отправляйте боту ссылки с секретными токенами.

</details>

<a id="api"></a>

## REST API

Пример импорта в запущенном локальном демо из Python.

```python
import json
from urllib.request import Request, urlopen

api = "http://127.0.0.1:8000/api"
url = "https://www.russianfood.com/recipes/recipe.php?rid=150684"
request = Request(
    f"{api}/import",
    data=json.dumps({"url": url}).encode(),
    headers={"Content-Type": "application/json"},
)
with urlopen(request) as response:
    recipe_id = json.load(response)

with urlopen(f"{api}/recipes/{recipe_id}") as response:
    recipe = json.load(response)
    print(recipe["title"], len(recipe["steps"]))
```

Для примера нужна ссылка, которой ещё нет в книге. В режиме Telegram [клиент](app/static/main.js) передаёт подписанные данные в заголовке `Authorization: tma <initData>`.

<details>
<summary><b>Все маршруты</b></summary>

| Метод | Путь | Действие |
| --- | --- | --- |
| GET | `/api/book` | Получить рецепты, покупки и признак деморежима |
| POST | `/api/import` | Сохранить рецепт по ссылке |
| POST | `/api/recipes` | Создать рецепт вручную |
| GET | `/api/recipes/{rid}` | Получить карточку блюда |
| PUT | `/api/recipes/{rid}` | Обновить рецепт |
| POST | `/api/recipes/{rid}/favorite` | Переключить избранное |
| DELETE | `/api/recipes/{rid}` | Удалить рецепт |
| POST | `/api/shopping` | Добавить список продуктов |
| POST | `/api/shopping/{pid}` | Переключить отметку о покупке |
| DELETE | `/api/shopping/{pid}` | Удалить одну позицию |
| DELETE | `/api/shopping` | Удалить только купленные позиции |

</details>

<a id="tests"></a>

## Проверка проекта

В активированном окружении после применения миграций выполните команды ниже.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check app tests
python -m alembic check
```

[Тесты](tests/test_service.py) проверяют операции с рецептами и покупками, изоляцию пользователей, импорт из чата в Mini App, дубликаты ссылок и сопоставление шагов с фотографиями. Для тестов используются временная SQLite и локальные примеры ответов сайтов.

[GitHub Actions](.github/workflows/test.yml) запускает тесты, Ruff, проверку синтаксиса JavaScript и сверку миграций на SQLite и PostgreSQL.

---

Иконки — [Lucide](docs/LUCIDE-LICENSE.txt). Иллюстрации для стартовых блюд созданы с помощью генеративной модели.
