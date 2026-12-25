# ruff: noqa: E402
import asyncio
import hashlib
import hmac
import json
import os
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

work = tempfile.TemporaryDirectory()
os.environ.update(
    DATABASE_URL="sqlite+aiosqlite:///" + str(Path(work.name) / "test.db"),
    BOT_TOKEN="",
    WEBAPP_URL="",
)
from app import importer, main
from app.db import Base, engine
from app.seed import samples


async def init():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()


@pytest.fixture(scope="module")
def client():
    asyncio.run(init())
    with TestClient(main.app) as c:
        yield c


def test_full_flow(client):
    assert len(client.get("/api/book").json()["recipes"]) == 6
    rid = client.post("/api/recipes", json=samples[1]).json()
    path = f"/api/recipes/{rid}"
    assert client.post(path + "/favorite").is_success
    assert client.get(path).json()["favorite"]
    assert client.put(path, json=samples[2]).is_success
    assert client.get(path).json()["title"] == samples[2]["title"]
    assert client.delete(path).is_success
    assert client.get(path).status_code == 404


def test_shopping(client):
    client.post("/api/shopping", json=["Лук", "Лук"])
    items = client.get("/api/book").json()["items"]
    assert len(items) == 1
    assert client.post("/api/shopping/" + str(items[0]["id"])).is_success
    client.delete("/api/shopping")
    assert client.get("/api/book").json()["items"] == []


@pytest.mark.parametrize(
    "bad",
    [
        "file:///tmp/recipe",
        "http://localhost",
        "http://127.0.0.1",
        "http://[::1]",
        "http://example.org:8080",
        "https://192.168.0.1",
    ],
)
def test_address(bad):
    with pytest.raises(ValueError):
        importer.valid_url(bad)


def test_markup():
    html = (
        '<script type="application/ld+json">'
        + json.dumps(
            {
                "@graph": [
                    {
                        "@type": "Recipe",
                        "name": "Салат",
                        "recipeIngredient": ["Лук"],
                        "totalTime": "PT1H5M",
                        "recipeYield": "2 порции",
                        "recipeInstructions": [
                            {
                                "@type": "HowToSection",
                                "itemListElement": [
                                    {"text": "Нарезать", "image": {"url": "/step.jpg"}}
                                ],
                            }
                        ],
                    }
                ]
            }
        )
        + "</script>"
    )
    draft, images = importer.parse(html, "https://example.org/a")
    assert draft["minutes"] == 65 and draft["steps"] == ["Нарезать"]
    assert images["0"] == "https://example.org/step.jpg"
    with pytest.raises(ValueError):
        importer.parse("<html></html>", "https://example.org")


def test_duplicate(client, monkeypatch):
    async def fake(url):
        return samples[0] | {"source": url}, {"cover": "YWJj"}

    monkeypatch.setattr(importer, "extract", fake)
    data = {"url": "https://example.org/recipe"}
    assert client.post("/api/import", json=data).status_code == 201
    assert client.post("/api/import", json=data).status_code == 400
    assert client.get("/api/book").json()["recipes"][0]["photos"]["cover"] == "YWJj"


def signed(uid, stamp):
    fields = {
        "user": json.dumps({"id": uid, "first_name": "Demo"}),
        "auth_date": str(stamp),
    }
    message = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    key = hmac.digest(b"WebAppData", main.TOKEN.encode(), "sha256")
    fields["hash"] = hmac.new(key, message.encode(), hashlib.sha256).hexdigest()
    return {"Authorization": "tma " + urlencode(fields)}


def test_isolation(client, monkeypatch):
    monkeypatch.setattr(main, "DEMO", False)
    monkeypatch.setattr(main, "TOKEN", "test-only")
    now = int(time.time())
    assert client.get("/api/book").status_code == 401
    assert client.get("/api/book", headers=signed(42, now - 90000)).status_code == 401
    a = signed(42, now)
    b = signed(43, now)
    rid = client.get("/api/book", headers=a).json()["recipes"][0]["id"]
    assert client.delete(f"/api/recipes/{rid}", headers=b).status_code == 404
    assert client.get(f"/api/recipes/{rid}", headers=a).is_success


def test_bot_import_to_web(client, monkeypatch):
    from aiogram import Bot
    from aiogram.types import Update

    from app.bot import dispatcher

    calls = []

    async def send(self, method, **kwargs):
        calls.append(method.__api_method__)
        from aiogram.types import Message

        return Message.model_validate(
            {
                "message_id": 1,
                "date": 100,
                "chat": {"type": "private", "id": 123},
                "text": "ok",
            },
            context={"bot": self},
        )

    async def fake(url):
        return samples[0] | {"source": url}, {}

    monkeypatch.setattr(importer, "extract", fake)
    monkeypatch.setattr(Bot, "__call__", send)

    async def chat():
        async with Bot("123:local_test") as bot:
            dp = dispatcher("https://example.org")
            u = Update.model_validate(
                {
                    "update_id": 1,
                    "message": {
                        "message_id": 1,
                        "date": 100,
                        "from": {"id": 123, "first_name": "Test", "is_bot": False},
                        "chat": {"id": 123, "type": "private"},
                        "text": "https://example.org/dish",
                    },
                },
                context={"bot": bot},
            )
            await dp.feed_update(bot, u)

    client.portal.call(chat)
    assert calls == ["sendMessage", "editMessageText", "sendMessage"]
    monkeypatch.setattr(main, "DEMO", False)
    monkeypatch.setattr(main, "TOKEN", "test-only")
    assert (
        client.get("/api/book", headers=signed(123, int(time.time()))).json()[
            "recipes"
        ][0]["source"]
        == "https://example.org/dish"
    )


def test_page_and_step_photos(client, monkeypatch):
    import io

    from PIL import Image

    image = io.BytesIO()
    Image.new("RGB", (20, 20), "orange").save(image, format="PNG")
    uri = "https://example.org/cake"

    async def fixture(_session, url, _limit):
        if url == uri:
            html = (
                '<script type="application/ld+json">'
                + json.dumps(
                    {
                        "@type": "Recipe",
                        "name": "Кекс",
                        "image": "/cover.png",
                        "recipeIngredient": ["Мука"],
                        "recipeInstructions": [
                            {"text": "Просеять", "image": "/step.png"}
                        ],
                    }
                )
                + "</script>"
            )
            return html.encode(), url, "utf8"
        assert url in ("https://example.org/cover.png", "https://example.org/step.png")
        return image.getvalue(), url, "utf8"

    monkeypatch.setattr(importer, "fetch", fixture)
    rid = client.post("/api/import", json={"url": uri}).json()
    result = client.get(f"/api/recipes/{rid}").json()
    assert result["steps"] == ["Просеять"]
    assert set(result["photos"]) == {"cover", "0"}


def test_russianfood_without_jsonld():
    html = """<html><head><meta charset="windows-1251">
    <meta property="og:image" content="//www.russianfood.com/cover.jpg"></head>
    <body><h1>Суп с лапшой</h1><table class="ingr">
    <tr class="ingr_tr_1"><td>Лапша - 100 г</td></tr></table>
    <div class="step_n"><p>Первый шаг.<br>Вторая фраза.</p></div>
    <div class="step_n"><div class="img_c"><a class="tozoom" href="/big.jpg">
    <img src="/small.jpg"></a></div><p>Добавить лапшу.</p></div></body></html>"""
    url = "https://www.russianfood.com/recipes/recipe.php?rid=150684"
    data, photos = importer.parse(importer.decode_page(html.encode("cp1251")), url)
    assert data["title"] == "Суп с лапшой"
    assert data["ingredients"] == ["Лапша - 100 г"]
    assert data["steps"] == ["Первый шаг. Вторая фраза.", "Добавить лапшу."]
    assert photos == {
        "cover": "https://www.russianfood.com/cover.jpg",
        "1": "https://www.russianfood.com/big.jpg",
    }


@pytest.mark.parametrize("host", ["www.iamcook.ru", "m.iamcook.ru"])
def test_iamcook_html_body(host):
    html = """
    <script type="application/ld+json">
    {"@type":"Recipe","name":"Тост","recipeYield":"4","totalTime":"PT15M",
     "image":"/cover.jpg"}
    </script>
    <div class="ingredients"><div class="ilist"><p><a>Сыр</a> - 10 г</p></div></div>
    <div class="instructions"><p>Начало</p><p>Середина</p>
    <p><div class="primg"><img src="//img.iamcook.ru/test.jpg"></div></p>
    <p><br></p><p>Подать</p><p>Приятного вам!</p></div>
    """
    data, photos = importer.parse(html, f"https://{host}/showrecipe/1")
    assert data["ingredients"] == ["Сыр - 10 г"]
    assert data["steps"] == ["Начало", "Середина", "Подать"]
    assert data["minutes"] == 15 and data["portions"] == 4
    assert photos == {
        "cover": f"https://{host}/cover.jpg",
        "1": "https://img.iamcook.ru/test.jpg",
    }
