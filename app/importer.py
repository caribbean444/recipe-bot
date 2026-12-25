"""Site-specific and JSON-LD imports. All connections use the checked DNS results."""

import asyncio
import base64
import io
import ipaddress
import json
import re
from urllib.parse import urljoin

import aiohttp
from aiohttp.resolver import ThreadedResolver
from bs4 import BeautifulSoup
from PIL import Image, ImageOps
from recipe_scrapers import SCRAPERS, scrape_html
from yarl import URL


def public(host):
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (
        ip.is_global
        and not ip.is_multicast
        and not ip.is_reserved
        and not getattr(ip, "ipv4_mapped", None)
    )


def valid_url(value):
    u = URL(value)
    h = u.raw_host or ""
    if (
        u.scheme not in ("http", "https")
        or u.port not in (80, 443)
        or u.user is not None
        or not h
        or "%" in h
        or len(value) > 2048
        or any(c.isspace() for c in value)
    ):
        raise ValueError("Нужна публичная ссылка HTTP или HTTPS")
    if (
        ":" in h or re.fullmatch(r"[\d.]+", h) or "." not in h or h.endswith(".")
    ) and not public(h):
        raise ValueError("Локальные адреса недоступны")
    return u


class Resolver(ThreadedResolver):
    async def resolve(self, *args, **kwargs):
        rows = await super().resolve(*args, **kwargs)
        if not rows or not all(public(r["host"]) for r in rows):
            raise OSError("Non-public address")
        return rows


async def fetch(client, url, limit):
    for _ in range(4):
        async with client.get(valid_url(url), allow_redirects=False) as resp:
            if resp.status in (301, 302, 303, 307, 308):
                url = urljoin(url, resp.headers.get("Location", ""))
                continue
            resp.raise_for_status()
            buf = bytearray()
            async for chunk in resp.content.iter_chunked(32768):
                if len(buf) + len(chunk) > limit:
                    raise ValueError("Слишком большой файл")
                buf.extend(chunk)
            return bytes(buf), str(resp.url), resp.charset
    raise ValueError("Слишком много перенаправлений")


def array(x):
    return x if isinstance(x, list) else [x] if x else []


def clean(s):
    if not isinstance(s, str):
        return ""
    return " ".join(BeautifulSoup(s, "html.parser").get_text(" ", strip=True).split())


def picture(value):
    for item in array(value):
        if isinstance(item, dict):
            item = item.get("url") or item.get("contentUrl")
        if isinstance(item, str) and item:
            return item
    return ""


def nodes(obj):
    for n in array(obj):
        if isinstance(n, dict):
            yield n
            for key in ("@graph", "mainEntity", "itemListElement"):
                yield from nodes(n.get(key))


def instructions(data):
    for s in array(data):
        if isinstance(s, dict) and s.get("itemListElement"):
            yield from instructions(s["itemListElement"])
        elif isinstance(s, dict):
            yield clean(s.get("text") or s.get("name")), picture(s.get("image"))
        elif isinstance(s, str):
            for line in s.splitlines():
                yield clean(line), ""


def decode_page(raw, charset=None):
    """Prefer a declared meta encoding when a proxy omitted the charset."""
    match = re.search(rb'charset\s*=\s*["\x27]?([\w.-]+)', raw[:8192], re.I)
    for codec in [
        match[1].decode("ascii") if match else None,
        charset,
        "utf-8-sig",
        "cp1251",
    ]:
        if codec:
            try:
                return raw.decode(codec)
            except (UnicodeError, LookupError):
                pass
    return raw.decode("utf-8", "replace")


def read_field(scraper, method, default=None):
    # Not every supported site exposes yields, time and cover.
    try:
        return getattr(scraper, method)() or default
    except Exception:
        return default


def parse(html, url):
    host = URL(url).host.lower().removeprefix("www.")
    if host in SCRAPERS:
        try:
            scraper = scrape_html(html=html, org_url=url, online=False)
        except Exception:
            scraper = None
        if scraper is not None:
            ingredients = read_field(scraper, "ingredients", [])
            steps = read_field(scraper, "instructions_list", [])
            cover = picture(read_field(scraper, "image"))
            photos = {"cover": urljoin(url, cover)} if cover else {}
            if host == "russianfood.com":
                # Keep paragraph breaks readable and pair images with their own step.
                detailed = []
                for block in scraper.soup.select("div.step_n"):
                    p = block.find("p")
                    if not p or not (text := p.get_text(" ", strip=True)):
                        continue
                    zoom = block.select_one("a.tozoom[href]")
                    img = block.select_one(".img_c img")
                    src = (
                        zoom["href"]
                        if zoom
                        else (img.get("data-src") or img.get("src"))
                        if img
                        else None
                    )
                    if src:
                        photos[str(len(detailed))] = urljoin(url, src)
                    detailed.append(text)
                steps = detailed or steps
            else:
                try:
                    return parse_jsonld(html, url)
                except (ValueError, TypeError):
                    pass
            if ingredients and steps:

                def number(value, limit, default):
                    match = re.search(r"\d{1,5}", str(value))
                    return max(default, min(limit, int(match[0]))) if match else default

                return dict(
                    title=str(read_field(scraper, "title", "Новый рецепт"))[:150],
                    source=url,
                    collection="Из интернета",
                    minutes=number(read_field(scraper, "total_time"), 10080, 0),
                    portions=number(read_field(scraper, "yields"), 99, 1),
                    ingredients=ingredients,
                    steps=steps,
                ), photos
    return parse_jsonld(html, url)


def iamcook_body(soup):
    ingredients = [
        text
        for p in soup.select(".ingredients .ilist p")
        if (text := " ".join(p.get_text(" ", strip=True).split()))
    ]
    steps = []
    # Photos follow the corresponding paragraph, often inside a separate <p>.
    for node in soup.select(".instructions p, .instructions .primg img"):
        if node.name == "img":
            if steps and not steps[-1][1]:
                steps[-1] = (steps[-1][0], node.get("data-src") or node.get("src"))
            continue
        text = " ".join(node.get_text(" ", strip=True).split())
        if text and text.casefold().rstrip("!. ") not in {
            "приятного вам",
            "приятного аппетита",
            "приятного вам аппетита",
        }:
            steps.append((text, None))
    return ingredients, steps


def parse_jsonld(html, url):
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.select('script[type="application/ld+json"]'):
        try:
            obj = json.loads(tag.get_text())
        except (ValueError, RecursionError):
            continue
        for n in nodes(obj):
            if not any(
                str(t).split("/")[-1] == "Recipe" for t in array(n.get("@type"))
            ):
                continue
            ingredients = [
                clean(i)
                for i in array(n.get("recipeIngredient") or n.get("ingredients"))
            ]
            steps = [
                (s, img) for s, img in instructions(n.get("recipeInstructions")) if s
            ]
            if URL(url).host in {"iamcook.ru", "www.iamcook.ru", "m.iamcook.ru"}:
                items, detailed = iamcook_body(soup)
                if items and detailed:
                    ingredients, steps = items, detailed
            if not any(ingredients) or not steps:
                continue
            photos = {"cover": picture(n.get("image"))}
            photos.update({str(i): img for i, (_, img) in enumerate(steps)})
            duration = str(n.get("totalTime") or n.get("cookTime") or "")

            def unit(letter, duration=duration):
                m = re.search(r"(\d+)" + letter, duration)
                return int(m[1]) if m else 0

            portions = re.search(r"\d+", str(n.get("recipeYield", "")))
            return dict(
                title=clean(n.get("name"))[:150] or "Новый рецепт",
                collection="Из интернета",
                minutes=min(10080, unit("D") * 1440 + unit("H") * 60 + unit("M")),
                portions=min(99, max(1, int(portions[0]))) if portions else 1,
                ingredients=list(filter(None, ingredients)),
                steps=[s for s, _ in steps],
                source=url,
            ), {k: urljoin(url, v) for k, v in photos.items() if v}
    raise ValueError(
        "Не удалось извлечь состав и шаги с этой страницы. Проверьте ссылку или введите рецепт вручную."
    )


def thumbnail(raw):
    with Image.open(io.BytesIO(raw), formats=["JPEG", "WEBP", "PNG"]) as img:
        if img.width * img.height > 12000000:
            return None
        img.thumbnail((800, 800))
        out = io.BytesIO()
        ImageOps.exif_transpose(img).convert("RGB").save(out, "JPEG", quality=78)
        return base64.b64encode(out.getvalue()).decode()


slots = asyncio.Semaphore(3)


async def extract(url):
    valid_url(url)
    async with (
        asyncio.timeout(55),
        slots,
        aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(resolver=Resolver(), limit=3),
            cookie_jar=aiohttp.DummyCookieJar(),
            timeout=aiohttp.ClientTimeout(total=10),
            headers={"User-Agent": "RecipeBot/1.1", "Accept-Encoding": "identity"},
        ) as client,
    ):
        try:
            raw, actual, charset = await fetch(client, url, 3000000)
            html = decode_page(raw, charset)
            data, urls = await asyncio.to_thread(parse, html, actual)
        except (aiohttp.ClientError, TimeoutError) as e:
            raise ValueError(
                "Сайт недоступен или ограничил загрузку. Попробуйте другую ссылку."
            ) from e

        workers = asyncio.Semaphore(3)

        async def image(link):
            try:
                async with workers, asyncio.timeout(6):
                    content, _, _ = await fetch(client, link, 5000000)
                    return await asyncio.to_thread(thumbnail, content)
            except (
                ValueError,
                OSError,
                aiohttp.ClientError,
                TimeoutError,
                Image.DecompressionBombError,
                SyntaxError,
            ):
                return None

        links = list(dict.fromkeys(urls.values()))[:21]
        pics = dict(zip(links, await asyncio.gather(*(image(link) for link in links))))
        return data, {k: pics[v] for k, v in urls.items() if pics.get(v)}
