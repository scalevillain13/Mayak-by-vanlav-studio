import re, socket, ipaddress, datetime, json
from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup
from storage import connect, execute
import urllib3, certifi


def fetch(url, resource=False):
    for _ in range(5):
        p = urlparse(url)
        if (
            p.scheme not in ("http", "https")
            or not p.hostname
            or p.username
            or p.port not in (None, 80, 443)
        ):
            raise ValueError()
        host = p.hostname.encode("idna").decode()
        if not re.fullmatch("[a-zA-Z0-9.-]+", host):
            raise ValueError()
        ip = socket.gethostbyname(host)
        if not ipaddress.ip_address(ip).is_global:
            raise ValueError()
        port = p.port or (443 if p.scheme == "https" else 80)
        if p.scheme == "https":
            pool = urllib3.HTTPSConnectionPool(
                ip,
                port,
                server_hostname=host,
                assert_hostname=host,
                ca_certs=certifi.where(),
            )
        else:
            pool = urllib3.HTTPConnectionPool(ip, port)
        with pool:
            path = p._replace(scheme="", netloc="", fragment="").geturl() or "/"
            res = pool.request(
                "GET",
                path,
                headers={
                    "Host": host,
                    "User-Agent": "Mayak/1.0 (website check)",
                    "Accept-Encoding": "identity",
                },
                timeout=8,
                retries=False,
                redirect=False,
                preload_content=False,
            )
            try:
                if res.status in (301, 302, 303, 307, 308) and res.headers.get(
                    "Location"
                ):
                    url = urljoin(url, res.headers["Location"])
                    continue
                if res.status != 200:
                    raise ValueError("HTTP " + str(res.status))
                body = res.read(2500001)
                if len(body) > 2500000:
                    raise ValueError()
                if resource:
                    return (
                        body,
                        res.headers.get("Content-Type", "application/octet-stream"),
                        url,
                    )
                return body, p.scheme
            finally:
                res.close()
    raise ValueError()


def analyse(body, scheme):
    soup = BeautifulSoup(body, "html.parser")
    txt = " ".join(soup.stripped_strings).lower()
    if len(txt) < 150 or re.search(
        "captcha|just a moment|проверка браузера|домен продаётся|access denied",
        txt[:500],
    ):
        return dict(error="Недостаточно текста или защитная страница")
    flags = []
    if scheme == "http":
        flags.append("Страница открылась по HTTP")
    if not soup.select_one('meta[name="viewport" i]'):
        flags.append("Нет настройки экрана для мобильных")
    if not soup.title or not soup.title.get_text(strip=True):
        flags.append("Нет заголовка страницы")
    if not soup.select_one('a[href^="tel:"]') and re.search(
        r"(?:\+7|8)[ ()\d-]{10,18}", txt
    ):
        flags.append("Телефон без ссылки для звонка")
    for line in soup.stripped_strings:
        years = re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", line)
        if (
            years
            and ("©" in line or "copyright" in line.lower())
            and int(max(years)) <= datetime.date.today().year - 4
        ):
            flags.append(
                "Год в копирайте — " + max(years) + ". Уточните, когда обновляли сайт"
            )
            break
    return dict(
        flags=flags,
        form=bool(soup.form),
        book=bool(
            re.search("записаться|запись онлайн|онлайн.запись|забронировать", txt)
        ),
        faq=bool(
            re.search("частые вопросы|часто задаваемые|вопросы и ответы|faq", txt)
        ),
        cart=bool(re.search("корзин|оформить заказ|заказать доставку", txt)),
    )


def audit(site):
    try:
        result = analyse(*fetch(site if "://" in site else "https://" + site))
    except Exception as e:
        result = {
            "error": str(e)
            if str(e).startswith("HTTP ")
            else "Не удалось прочитать страницу"
        }
    with connect() as d:
        execute(
            d,
            "insert into tests values(?,?,?) on conflict(site) do update set stamp=excluded.stamp,result=excluded.result",
            (
                site,
                datetime.date.today().isoformat(),
                json.dumps(result, ensure_ascii=False),
            ),
        )
    return result


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor

    with connect() as d:
        sites = [
            r["site"]
            for r in d.execute(
                "select distinct site from leads where niche='Стоматологии' and site!='' and phone!='' and site not in (select site from tests) limit 40"
            )
        ]
    with ThreadPoolExecutor(4) as pool:
        for r in pool.map(audit, sites):
            print(r, flush=True)
