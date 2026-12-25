import asyncio
import os
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import book
from .db import Purchase, Recipe, engine

TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBAPP = os.getenv("WEBAPP_URL", "").strip()
DEMO = not TOKEN and not WEBAPP
ROOT = Path(__file__).parent


@asynccontextmanager
async def lifespan(app):
    task = None
    if not DEMO:
        if not TOKEN or not WEBAPP.startswith("https://"):
            raise RuntimeError("Укажите BOT_TOKEN и HTTPS WEBAPP_URL")
        from aiogram import Bot
        from aiogram.types import BotCommand, MenuButtonWebApp, WebAppInfo

        from .bot import dispatcher

        bot = Bot(TOKEN)
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(text="Книга", web_app=WebAppInfo(url=WEBAPP))
        )
        await bot.set_my_commands(
            [
                BotCommand(command=c, description=d)
                for c, d in (
                    ("start", "Открыть книгу"),
                    ("book", "Рецепты"),
                    ("favorites", "Избранное"),
                    ("list", "Покупки"),
                )
            ]
        )
        task = asyncio.create_task(
            dispatcher(WEBAPP).start_polling(
                bot, handle_signals=False, close_bot_session=False
            )
        )
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            await bot.session.close()
        await engine.dispose()


app = FastAPI(title="RecipeBot", version="1.1", lifespan=lifespan)


if DEMO:
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
    )


async def identify(authorization: str = Header(default="")):
    if DEMO:
        uid, name = 1, "Гость"
    else:
        from aiogram.utils.web_app import safe_parse_webapp_init_data

        try:
            if not authorization.startswith("tma "):
                raise ValueError
            data = safe_parse_webapp_init_data(TOKEN, authorization[4:])
            if (
                not data.user
                or not -60 <= time.time() - data.auth_date.timestamp() <= 86400
            ):
                raise ValueError
            uid, name = data.user.id, data.user.first_name
        except (ValueError, TypeError, KeyError, OverflowError):
            raise HTTPException(
                401, "Откройте приложение заново через Telegram"
            ) from None
    await book.register(uid, name)
    return uid


UID = Annotated[int, Depends(identify)]


@app.exception_handler(LookupError)
async def missing(request, exc):
    return JSONResponse({"detail": "Запись не найдена"}, 404)


@app.exception_handler(ValueError)
async def invalid(request, exc):
    return JSONResponse({"detail": str(exc)}, 400)


@app.get("/api/book")
async def index(uid: UID):
    return dict(
        recipes=await book.catalog(uid, covers=True),
        items=await book.shopping(uid),
        demo=DEMO,
    )


@app.get("/api/recipes/{rid}")
async def detail(uid: UID, rid: int):
    return await book.get(uid, rid)


@app.post("/api/recipes", status_code=201)
async def create(uid: UID, data: book.Draft):
    return await book.save(uid, data)


@app.put("/api/recipes/{rid}")
async def edit(uid: UID, rid: int, data: book.Draft):
    return await book.save(uid, data, rid)


class Link(BaseModel):
    url: str = Field(max_length=2048)


@app.post("/api/import", status_code=201)
async def load(uid: UID, data: Link):
    return await book.import_link(uid, data.url)


@app.post("/api/recipes/{rid}/favorite")
async def star(uid: UID, rid: int):
    await book.change(uid, Recipe, rid)


@app.delete("/api/recipes/{rid}")
async def remove(uid: UID, rid: int):
    await book.change(uid, Recipe, rid, True)


@app.post("/api/shopping")
async def add(
    uid: UID, items: Annotated[list[book.Text], Field(min_length=1, max_length=80)]
):
    await book.add_items(uid, items)


@app.post("/api/shopping/{pid}")
async def toggle(uid: UID, pid: int):
    await book.change(uid, Purchase, pid)


@app.delete("/api/shopping/{pid}")
async def discard(uid: UID, pid: int):
    await book.change(uid, Purchase, pid, True)


@app.delete("/api/shopping")
async def clear(uid: UID):
    await book.clear(uid)


@app.get("/", include_in_schema=False)
async def home():
    sdk = (
        ""
        if DEMO
        else '<script src="https://telegram.org/js/telegram-web-app.js"></script>'
    )
    return HTMLResponse(
        (ROOT / "index.html")
        .read_text(encoding="utf-8")
        .replace("<!--telegram-->", sdk),
        headers={"Cache-Control": "no-store"},
    )


app.mount("/static", StaticFiles(directory=ROOT / "static"))
