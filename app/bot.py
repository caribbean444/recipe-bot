"""Private chat commands use the same services as the Mini App."""

import base64

from aiogram import Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    Message,
    WebAppInfo,
)
from aiogram.types import InlineKeyboardButton as Button
from aiogram.types import InlineKeyboardMarkup as Keyboard

from . import book
from .db import Recipe


def markup(*buttons):
    return Keyboard(inline_keyboard=[[b] for b in buttons])


def dispatcher(url):
    dp = Dispatcher()
    dp.message.filter(F.chat.type == "private")
    dp.callback_query.filter(F.message.chat.type == "private")

    def launch():
        return Button(text="📖 Открыть книгу", web_app=WebAppInfo(url=url))

    async def listing(msg, uid, query="", fav=False, offset=0):
        rows = [
            r
            for r in await book.catalog(uid)
            if (not fav or r["favorite"]) and query.casefold() in r["title"].casefold()
        ]
        buttons = [
            Button(
                text=("♥ " if r["favorite"] else "") + r["title"][:55],
                callback_data=f"view:{r['id']}",
            )
            for r in rows[offset : offset + 8]
        ]
        if not query and offset + 8 < len(rows):
            buttons.append(
                Button(
                    text="Дальше →",
                    callback_data=f"{'fav' if fav else 'page'}:{offset + 8}",
                )
            )
        await msg.answer(
            f"Найдено рецептов — {len(rows)}"
            if rows
            else "Здесь пока пусто. Пришлите ссылку на рецепт.",
            reply_markup=markup(*buttons, launch()),
        )

    async def display(msg, uid, rid):
        r = await book.get(uid, rid)
        cover = r["photos"].get("cover")
        if cover:
            await msg.answer_photo(
                BufferedInputFile(base64.b64decode(cover), filename="dish.jpg")
            )
        text = (
            r["title"]
            + "\nПорций — "
            + str(r["portions"])
            + "\n\n"
            + "\n".join("• " + s for s in r["ingredients"])
            + "\n\n"
            + "\n\n".join(f"{i}. {s}" for i, s in enumerate(r["steps"], 1))
        )
        if len(text) > 2000:
            text = text[:2000] + "…\nПродолжение в книге"
        await msg.answer(
            text,
            reply_markup=markup(
                Button(text="♥ Избранное · переключить", callback_data=f"star:{rid}"),
                Button(text="В список покупок", callback_data=f"buy:{rid}"),
                launch(),
            ),
        )

    @dp.message(Command("start", "help"))
    async def start(m: Message):
        await book.register(m.chat.id, m.from_user.first_name)
        await m.answer(
            "Привет! Я собираю твою книгу рецептов. Пришли ссылку на страницу блюда или напиши часть названия для поиска.\n\n/book — рецепты\n/favorites — избранное\n/list — покупки\n\nВ приложении можно изменить рецепт и пройти по шагам с фотографиями.",
            reply_markup=markup(launch()),
        )

    @dp.message(F.text)
    async def handle(m: Message):
        uid = m.chat.id
        await book.register(uid, m.from_user.first_name)
        s = m.text.strip()
        cmd = s.split("@")[0]
        if cmd == "/list":
            rows = await book.shopping(uid)
            text = "\n".join(("✓ " if i["done"] else "○ ") + i["label"] for i in rows)
            await m.answer(
                (text[:1900] + ("…" if len(text) > 1900 else ""))
                or "Список покупок пуст",
                reply_markup=markup(launch()),
            )
        elif s.lower().startswith(("https://", "http://")):
            progress = await m.answer("Читаю рецепт…")
            try:
                rid = await book.import_link(uid, s)
            except ValueError as e:
                await progress.edit_text(str(e), reply_markup=markup(launch()))
                return
            await progress.edit_text("Сохранено в книге")
            await display(m, uid, rid)
        else:
            await listing(
                m, uid, "" if cmd in ("/book", "/favorites") else s, cmd == "/favorites"
            )

    @dp.callback_query(F.data.regexp(r"^(view|star|buy|fav|page):[0-9]+$"))
    async def click(c: CallbackQuery):
        action, value = c.data.split(":")
        uid, rid = c.from_user.id, int(value)
        try:
            if action in ("page", "fav"):
                await c.answer()
                return await listing(c.message, uid, fav=action == "fav", offset=rid)
            r = await book.get(uid, rid)
            if action == "star":
                await book.change(uid, Recipe, rid)
                await c.answer(
                    "Убрано из избранного" if r["favorite"] else "В избранном"
                )
            elif action == "buy":
                await book.add_items(uid, r["ingredients"])
                await c.answer("Продукты в списке")
            else:
                await c.answer()
                await display(c.message, uid, rid)
        except LookupError:
            await c.answer("Рецепт удалён")

    return dp
