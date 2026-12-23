from flask import Flask, request, abort, send_from_directory, Response
import json, io, csv, threading, concurrent.futures as cf
import os, hmac
from catalog import init, groups
from storage import connect, execute, CLOUD, URL
from audit import audit
import leads as L

app = Flask(__name__, static_folder="public/static", static_url_path="/static")
app.config.update(
    TRUSTED_HOSTS=None if CLOUD else ["127.0.0.1", "localhost"],
    MAX_CONTENT_LENGTH=12000,
)
if not CLOUD:
    init()
pool = cf.ThreadPoolExecutor(4)
lock = threading.Lock()
jobs = set()


@app.before_request
def guard():
    if request.path == "/cron":
        secret = os.getenv("CRON_SECRET")
        if not secret or not hmac.compare_digest(
            request.headers.get("Authorization", "").encode(),
            ("Bearer " + secret).encode(),
        ):
            abort(403)
    elif CLOUD:
        password = os.getenv("MAYAK_PASSWORD", "")
        if not URL or not password:
            return "Настройте DATABASE_URL и MAYAK_PASSWORD в Vercel. См. README.", 503
        auth = request.authorization
        if (
            not auth
            or auth.type != "basic"
            or auth.username != "vanlav"
            or not hmac.compare_digest(
                (auth.password or "").encode(), password.encode()
            )
        ):
            return Response(
                "Требуется вход",
                401,
                {"WWW-Authenticate": 'Basic realm="Mayak", charset="UTF-8"'},
            )
    if request.method == "POST" and request.headers.get("X-Mayak") != "1":
        abort(403)
    L.setup()


@app.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.get("/")
def home():
    return send_from_directory("templates", "index.html")


@app.get("/meta")
def meta():
    with connect() as db:
        return dict(
            groups=list(groups),
            cities=L.CITIES,
            total=db.execute(
                "select count(*) as total from leads where city in (select city from urban)"
            ).fetchone()["total"],
            cloud=CLOUD,
            sources=[dict(r) for r in db.execute("select * from info")],
            stages=L.STAGES,
            labels=L.LABELS,
            today=L.today(),
            connected=services.available(),
        )


@app.post("/save")
def save():
    return L.save(request.json)


def finish(site):
    try:
        audit(site)
    finally:
        with lock:
            jobs.discard(site)


@app.post("/audit")
def run():
    ids = request.json["ids"][:20]
    if not ids:
        return dict(active=0)
    with connect() as db:
        sites = [
            r["site"]
            for r in execute(
                db,
                "select distinct site from leads where site!='' and id in ("
                + ",".join("?" * len(ids))
                + ")",
                ids,
            )
        ]
    if CLOUD:
        list(pool.map(audit, sites))
        return dict(active=0)
    for site in sites:
        with lock:
            if site not in jobs and len(jobs) < 80:
                jobs.add(site)
                pool.submit(finish, site)
    return dict(active=len(jobs))


@app.get("/search")
@app.get("/export")
def search():
    q = request.args
    base, args = L.query(q)
    sql = base + L.ORDER
    with connect() as db:
        if request.path == "/export":

            def stream():
                with connect() as d:
                    out = io.StringIO()
                    w = csv.writer(out, delimiter=";", quoting=csv.QUOTE_ALL)
                    yield "\ufeff"
                    w.writerow(
                        "Приоритет;Сумма;Напоминание;Название;Ниша;Город;Регион;Примерно;Адрес;Телефон;Почта;Сайт;Соцсеть;Статус;Яндекс;2ГИС;Заметка;Проверка;Признаки;CRM;ИИ;Автоматизация;Источник".split(
                            ";"
                        )
                    )
                    for row in execute(d, sql, args):
                        v = [
                            row[k]
                            for k in "score amount reminder name niche city region approx address phone email site social status ya gis note stamp result crm ai autom".split()
                        ]
                        v.append(
                            "https://www.openstreetmap.org/"
                            + ("node" if row["id"][0] == "n" else "way")
                            + "/"
                            + row["id"][1:]
                        )
                        w.writerow(
                            [
                                "'" + x
                                if isinstance(x, str)
                                and x.lstrip().startswith(("=", "+", "-", "@"))
                                else x
                                for x in v
                            ]
                        )
                        yield out.getvalue()
                        out.seek(0)
                        out.truncate()
                    yield out.getvalue()

            return Response(
                stream(),
                mimetype="text/csv",
                headers={"Content-Disposition": "attachment; filename=mayak.csv"},
            )
        # Count and page the same set of unique companies in one pass.
        page = min(10**8, max(1, int(q.get("page", 1))))
        paged = "select matches.*,count(*) over () as total from (" + base + ") matches" + L.ORDER
        records = execute(db, paged + " limit 20 offset ?", args + [(page - 1) * 20]).fetchall()
        count = records[0]["total"] if records else 0
        if not records and page > 1:
            # Saving the final row on the last page can remove that page.
            count = execute(db, "select count(*) as total from (" + base + ") matches", args).fetchone()["total"]
            page = max(1, (count + 19) // 20)
            records = execute(db, sql + " limit 20 offset ?", args + [(page - 1) * 20]).fetchall()
        rows = [L.item(r) for r in records]
        for r in rows:
            r.pop("total", None)
            r["busy"] = r["site"] in jobs
        return dict(
            rows=rows,
            count=count,
            page=page,
            jobs=len(jobs),
            counts={
                r["status"]: r["n"]
                for r in db.execute(
                    f"select {L.STATUS} as status,count(*) n from notes n group by 1"
                )
            },
        )


import daily, services


@app.errorhandler(ValueError)
def invalid(e):
    return dict(error=str(e)[:180]), 400


@app.get("/board")
def board():
    with connect() as db:
        sql, args = L.query({"board": True})
        rows = [
            L.item(r)
            for r in execute(
                db, sql + " order by (reminder=''),reminder,score desc,name", args
            )
        ]
        return dict(rows=rows, today=L.today(), stages=L.STAGES, labels=L.LABELS)


@app.get("/history/<key>")
def history(key):
    with connect() as db:
        return dict(
            events=[
                dict(r)
                for r in execute(
                    db,
                    "select stamp,body from events where id=? order by stamp desc",
                    (key,),
                )
            ]
        )


@app.post("/inspect")
def inspect():
    j = request.json
    with connect() as db:
        r = L.getlead(db, j["id"])
    kind = j["kind"]
    try:
        if kind in ("ya", "gis"):
            return dict(matches=services.maps(r, kind))
        if kind not in ("visual", "ai", "vision"):
            abort(400)
        shots = services.visual(r["site"]) if kind in ("visual", "vision") else []
        result = {"shots": shots}
        if kind != "visual":
            out = services.intelligence(r, shots)
            with connect() as db:
                execute(
                    db,
                    "insert into reviews values(?,?,?,?) on conflict(id) do update set score=excluded.score,summary=excluded.summary,stamp=excluded.stamp",
                    (
                        r["id"],
                        out["score"],
                        json.dumps(out, ensure_ascii=False),
                        L.today(),
                    ),
                )
            result.update(out)
        for shot in shots:
            shot.pop("_headings", None)
        return result
    except ValueError as e:
        if str(e).startswith(
            ("Сервис", "Нужен", "Добавьте", "Для облачной", "По ссылке", "2ГИС")
        ):
            raise
        return dict(
            error="Не удалось разобрать ответ. Проверьте сайт или настройки сервиса."
        ), 502
    except Exception as exc:
        app.logger.warning("Inspection %s: %s", kind, type(exc).__name__)
        import traceback, shutil

        app.logger.warning(
            "errno=%s remaining=%s location=%s",
            getattr(exc, "errno", None),
            shutil.disk_usage("/tmp").free,
            [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)[-6:]],
        )
        if kind in ("visual", "vision"):
            for line in str(exc).splitlines():
                if "shared libraries" in line or "executable doesn" in line:
                    app.logger.warning("%s", line[:230])
        return dict(
            error="Не удалось завершить проверку. Повторите попытку или проверьте доступность сайта."
        ), 502


@app.route("/daily", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        return daily.configure(request.json)
    with connect() as db:
        return dict(
            config=L.config(db),
            reports=[
                dict(r)
                for r in db.execute("select * from batches order by day desc limit 30")
            ],
        )


@app.post("/collect")
def collect():
    return daily.run(manual=True)


@app.get("/cron")
def cron():
    return daily.run()


if __name__ == "__main__":
    if not CLOUD:
        threading.Thread(target=daily.loop, daemon=True).start()
    app.run("127.0.0.1", port=5178)
