"""Optional external providers. Credentials are only read by the server."""

import os, urllib3, certifi
from urllib.parse import urlencode
from audit import fetch
from storage import CLOUD
from runtime_assets import browser_options
from advisor import intelligence as intelligence


def available():
    return dict(
        ai=True,
        visual=True,
        ya=bool(os.getenv("YANDEX_MAPS_KEY")),
        gis=bool(os.getenv("DGIS_KEY")),
        cron=not CLOUD or bool(os.getenv("CRON_SECRET")),
    )


def remote(url, query=None):
    headers = {"Content-Type": "application/json"}
    if query:
        url += "?" + urlencode(query)
    with urllib3.PoolManager(ca_certs=certifi.where()) as client:
        res = client.request(
            "GET",
            url,
            headers=headers,
            timeout=12,
            retries=False,
            redirect=False,
        )
        if res.status != 200:
            raise ValueError(
                f"Сервис ответил HTTP {res.status}. Проверьте ключ и доступ."
            )
        return res.json()


def maps(r, provider):
    q = " ".join([r["city"], r["name"], r["address"]]).strip()
    pos = f"{r['lon']},{r['lat']}"
    if provider == "ya" and available()["ya"]:
        result = remote(
            "https://search-maps.yandex.ru/v1/",
            dict(
                text=q,
                type="biz",
                lang="ru_RU",
                ll=pos,
                spn="0.1,0.1",
                results=3,
                apikey=os.environ["YANDEX_MAPS_KEY"],
            ),
        )
        return [
            dict(
                name=f["properties"].get("name", ""),
                address=f["properties"].get("description", ""),
            )
            for f in result["features"]
        ]
    if provider == "gis" and available()["gis"]:
        result = remote(
            "https://catalog.api.2gis.com/3.0/items",
            dict(
                q=q,
                location=pos,
                type="branch",
                page_size=3,
                key=os.environ["DGIS_KEY"],
            ),
        )
        if result.get("meta", {}).get("code") != 200:
            raise ValueError("2ГИС не вернул результат")
        return [
            dict(name=x.get("name", ""), address=x.get("address_name", ""))
            for x in result["result"].get("items", [])
        ]
    raise ValueError("Добавьте ключ сервиса на сервере")


import asyncio


def visual(site):
    return asyncio.run(render(site))


async def render(site):
    url = site if "://" in site else "https://" + site
    # Route every subrequest through the same public IP checks as the HTML audit.
    html, mime, url = fetch(url, resource=True)
    if "html" not in mime.lower():
        raise ValueError("По ссылке нет HTML-страницы")
    cache = {url: (html, mime, url)}
    limiter = asyncio.Semaphore(6)

    async def resource(link):
        if link in cache:
            return cache[link]
        async with limiter:
            cache[link] = await asyncio.to_thread(fetch, link, resource=True)
            return cache[link]

    from capture import capture

    options = await asyncio.to_thread(browser_options) if os.getenv("VERCEL") else {}
    return await capture(url, resource, options, STATS)


STATS = r"""()=>({overflow:document.documentElement.scrollWidth>innerWidth+5,
     broken:[...document.images].filter(i=>i.complete&&!i.naturalWidth&&i.getBoundingClientRect().width>40).length,
     cta:[...document.querySelectorAll('a,button')].some(a=>/заявк|запис|заказ|позвон|консультац|брониро/i.test(a.innerText)&&a.offsetWidth&&a.getBoundingClientRect().top<innerHeight),
     small:[...document.querySelectorAll('p,li,a,button')].filter(el=>el.offsetWidth && el.getBoundingClientRect().top<innerHeight && el.innerText.trim().length>4 && parseFloat(getComputedStyle(el).fontSize)<12).length,
     tinyTargets:[...document.querySelectorAll('a,button')].filter(el=>el.offsetWidth && el.getBoundingClientRect().top<innerHeight && el.offsetHeight<24 && el.offsetWidth<24).length,
     _headings:[...document.querySelectorAll('title,h1,h2,h3,button,a')].slice(0,100).map(e=>e.innerText.slice(0,110)).join('|'),
     length:document.body.innerText.trim().length})"""
