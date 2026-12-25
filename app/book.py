from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import undefer

from .db import Purchase, Recipe, Session, User
from .importer import valid_url
from .seed import samples

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]


class Draft(BaseModel):
    title: Text = Field(max_length=150)
    collection: Text = Field(max_length=50)
    minutes: int = Field(ge=0, le=10080)
    portions: int = Field(ge=1, le=99)
    ingredients: list[Text] = Field(min_length=1, max_length=80)
    steps: list[
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
        ]
    ] = Field(min_length=1, max_length=80)
    source: str | None = Field(default=None, max_length=2048)

    @field_validator("source")
    @classmethod
    def check(cls, value):
        if value:
            valid_url(value)
        return value or None


def summary(r):
    return {
        k: getattr(r, k)
        for k in (
            "id",
            "title",
            "collection",
            "minutes",
            "portions",
            "favorite",
            "tile",
            "source",
        )
    }


def row(uid, draft, photos=None, **extras):
    data = draft.model_dump()
    body = {k: data.pop(k) for k in ("ingredients", "steps")}
    body["photos"] = photos or {}
    return Recipe(owner=uid, body=body, **data, **extras)


async def register(uid, name):
    async with Session() as db:
        if await db.scalar(select(User.id).where(User.telegram_id == uid)):
            return
        db.add(User(telegram_id=uid, name=name))
        for i, sample in enumerate(samples):
            db.add(row(uid, Draft.model_validate(sample), tile=i, favorite=i in (0, 3)))
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            if not await db.scalar(select(User.id).where(User.telegram_id == uid)):
                raise


async def catalog(uid, covers=False):
    async with Session() as db:
        if covers:
            rows = await db.execute(
                select(Recipe, Recipe.body["photos"]["cover"].as_string())
                .where(Recipe.owner == uid)
                .order_by(Recipe.id.desc())
            )
            return [summary(r) | {"photos": {"cover": cover}} for r, cover in rows]
        rows = await db.scalars(
            select(Recipe).where(Recipe.owner == uid).order_by(Recipe.id.desc())
        )
        return [summary(r) for r in rows]


async def get(uid, rid):
    async with Session() as db:
        r = await db.scalar(
            select(Recipe)
            .options(undefer(Recipe.body))
            .where(Recipe.owner == uid, Recipe.id == rid)
        )
        if not r:
            raise LookupError("Рецепт недоступен")
        return summary(r) | r.body


async def save(uid, draft, rid=None, photos=None):
    async with Session() as db:
        new = row(uid, draft, photos)
        if rid:
            r = await db.scalar(
                select(Recipe)
                .options(undefer(Recipe.body))
                .where(Recipe.owner == uid, Recipe.id == rid)
            )
            if not r:
                raise LookupError("Рецепт не найден")
            old = r.body
            for key in ("title", "collection", "minutes", "portions", "source"):
                setattr(r, key, getattr(new, key))
            # Keep step images attached to their original text when reordering.
            images = old["photos"]
            kept = {"cover": images["cover"]} if "cover" in images else {}
            for j, text in enumerate(draft.steps):
                if text in old["steps"]:
                    key = str(old["steps"].index(text))
                    if key in images:
                        kept[str(j)] = images[key]
            r.body = new.body | {"photos": kept}
        else:
            db.add(new)
            r = new
        try:
            await db.commit()
        except IntegrityError:
            raise ValueError("Этот источник уже есть в вашей книге") from None
        return r.id


async def change(uid, model, rid, remove=False):
    async with Session() as db:
        obj = await db.scalar(
            select(model).where(model.id == rid, model.owner == uid).with_for_update()
        )
        if obj is None:
            raise LookupError("Запись не найдена")
        if remove:
            await db.delete(obj)
        elif model is Recipe:
            obj.favorite = not obj.favorite
        else:
            obj.done = not obj.done
        await db.commit()


async def shopping(uid):
    async with Session() as db:
        rows = await db.scalars(
            select(Purchase).filter_by(owner=uid).order_by(Purchase.done, Purchase.id)
        )
        return [dict(id=r.id, label=r.label, done=r.done) for r in rows]


async def add_items(uid, items):
    async with Session() as db:
        for label in dict.fromkeys(items):
            stmt = select(Purchase).filter_by(owner=uid, label=label)
            item = await db.scalar(stmt)
            if item:
                item.done = False
            else:
                try:
                    async with db.begin_nested():
                        db.add(Purchase(owner=uid, label=label))
                        await db.flush()
                except IntegrityError:
                    pass
        await db.commit()


async def clear(uid):
    async with Session() as db:
        await db.execute(delete(Purchase).filter_by(owner=uid, done=True))
        await db.commit()


async def import_link(uid, url):
    from .importer import extract

    try:
        data, images = await extract(url.strip())
        draft = Draft.model_validate(data)
    except TimeoutError:
        raise ValueError("Сайт слишком долго отвечает") from None
    except (ValueError, TypeError, RecursionError) as e:
        if type(e) is ValueError and len(str(e)) < 160:
            raise
        raise ValueError("Не удалось разобрать рецепт. Добавьте его вручную.") from None
    return await save(uid, draft, photos=images)
