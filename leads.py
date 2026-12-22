"""Queries shared by the search, CRM and daily selection."""

import csv, json, threading, datetime as dt
from storage import connect, execute, CLOUD
from pathlib import Path
from zoneinfo import ZoneInfo
from functools import lru_cache

STAGES = [
    "Сохранён",
    "Написали",
    "Ответили",
    "Переговоры",
    "Предоплата",
    "В работе",
    "Клиент",
]
LABELS = [
    "Новые",
    "Написали",
    "Ответили",
    "Переговоры",
    "Предоплата",
    "В работе",
    "Завершено",
]
MAPS = ["Не проверено", "Есть карточка", "Не найдено"]


def today():
    return dt.datetime.now(ZoneInfo("Europe/Moscow")).date().isoformat()


with open(Path(__file__).with_name("city.csv")) as f:
    CITIES = sorted(
        {r["city"] or r["address"].split("г ")[-1] for r in csv.DictReader(f)}
    )

LOCK = threading.Lock()


@lru_cache(maxsize=1)
def setup():
    with LOCK, connect() as db:
        for definition in [
            "urban(city text primary key)",
            "deals(id text primary key,amount bigint,reminder text)",
            "events(id text,stamp text,body text)",
            "preferences(key text primary key,value text)",
            "batches(day text primary key,summary text)",
            "picks(id text primary key,day text)",
            "reviews(id text primary key,score int,summary text,stamp text)",
        ]:
            db.execute("create table if not exists " + definition)
        db.execute("create index if not exists ev_id on events(id)")
        db.execute("create index if not exists pick_day on picks(day)")
        if db.execute("select count(*) n from urban").fetchone()["n"] != len(CITIES):
            for i in range(0, len(CITIES), 400):
                chunk = CITIES[i : i + 400]
                execute(
                    db,
                    "insert into urban(city) values "
                    + ",".join(["(?)"] * len(chunk))
                    + " on conflict do nothing",
                    chunk,
                )


def config(db):
    row = db.execute("select value from preferences where key='daily'").fetchone()
    defaults = dict(enabled=True, city="", niche="", limit=20, filter="")
    saved = json.loads(row["value"]) if row else {}
    return {k: saved.get(k, v) for k, v in defaults.items()}


def query(q, fresh=False):
    where = ["1=1"]
    args = []
    if not (q.get("status") or q.get("id") or q.get("board")):
        where.append("city in (select city from urban)")
    for k in ("niche", "city", "status", "id", "day"):
        if q.get(k):
            where.append(k + "=?")
            args.append(q[k])
    if fresh:
        where.extend(["status='Новый'", "day is null"])
    if q.get("board"):
        where.append("status not in ('Новый','Архив')")
    if q.get("text"):
        where.append(
            "strpos(searchable,?)>0"
            if CLOUD
            else "instr(fold(name||' '||city||' '||phone||' '||address),?)>0"
        )
        args.append(q["text"].casefold())
    if q.get("contact"):
        where.append("phone!='' or email!='' or social!=''")
    mode = q.get("filter")
    filters = {
        "none": "site=''",
        "bad": "bad>0",
        "crm": "crm",
        "ai": "ai",
        "auto": "autom",
        "maps": "ya='Не найдено' or gis='Не найдено'",
        "fresh": "site!='' and result is null",
        "error": "result::jsonb->>'error' is not null"
        if CLOUD
        else "json_extract(result,'$.error') is not null",
        "hot": "score>=70",
        "review": "model_score is not null",
    }
    if mode in filters:
        where.append(filters[mode])
    if not q.get("status") and not q.get("id"):
        where.append("status!='Архив'")
    flag = (
        "jsonb_array_length(result::jsonb->'flags')"
        if CLOUD
        else "json_array_length(result,'$.flags')"
    )

    def has(k):
        return (
            f"result::jsonb->>'{k}'='true'"
            if CLOUD
            else f"json_extract(result,'$.{k}')=1"
        )

    sql = (
        f"""with base as (select l.id,l.name,l.niche,l.city,l.region,l.approx,l.address,l.phone,l.email,l.site,
 case when substr(lower(l.social),1,5)='t.me/' or substr(lower(l.social),1,13)='https://t.me/' or substr(lower(l.social),1,12)='http://t.me/' then '' else l.social end social,
 l.lat,l.lon,l.kind,{"l.searchable," if CLOUD else ""}coalesce(n.status,'Новый') status,coalesce(n.ya,'Не проверено') ya,coalesce(n.gis,'Не проверено') gis,coalesce(note,'') note,t.result,t.stamp,
 coalesce({flag},0) bad, ({has("form")} or {has("book")}) crm,
 ({has("faq")}) ai, ({has("cart")} or {has("book")}) autom,
 coalesce(d.amount,0) amount,coalesce(d.reminder,'') reminder,p.day,
 v.score model_score,v.summary,v.stamp reviewed
 from leads l left join notes n using(id) left join tests t using(site)
 left join deals d using(id) left join picks p using(id) left join reviews v using(id)),
 ranked as (select base.*,coalesce(model_score,
 (case when phone!='' then 20 when email!='' then 15 when social!='' then 10 else 0 end)+
 (case when site='' then 30 when bad>=2 then 40 when bad=1 then 25 else 0 end)+
 (case when crm then 10 else 0 end)+(case when ai then 10 else 0 end)+
 (case when autom then 10 else 0 end)+(case when ya='Не найдено' or gis='Не найдено' then 10 else 0 end)
 ) score from base)
 select * from ranked where ("""
        + ") and (".join(where)
        + ")"
    )
    return sql, args


ORDER = " order by score desc, (phone!='') desc, (email!='') desc, (address!='') desc,name,id"


def item(row):
    r = dict(row)
    r.pop("searchable", None)
    r["result"] = json.loads(r["result"] or "{}")
    return r


def getlead(db, key):
    sql, args = query({"id": key})
    r = execute(db, sql, args).fetchone()
    if not r:
        raise ValueError("Компания не найдена")
    return item(r)


def save(j):
    with connect() as db:
        prev = getlead(db, j["id"])
        r = {
            k: j.get(k, prev[k])
            for k in ("id", "status", "ya", "gis", "note", "amount", "reminder")
        }
        if (
            r["status"] not in ["Новый", "Архив"] + STAGES
            or r["ya"] not in MAPS
            or r["gis"] not in MAPS
        ):
            raise ValueError("Недопустимый статус")
        amount = int(r["amount"] or 0)
        if not 0 <= amount <= 10**10 or len(r["note"]) > 1600:
            raise ValueError("Проверьте сумму и заметку")
        if r["reminder"]:
            dt.date.fromisoformat(r["reminder"])
        execute(
            db,
            "insert into notes values(?,?,?,?,?) on conflict(id) do update set status=excluded.status,ya=excluded.ya,gis=excluded.gis,note=excluded.note",
            tuple(r[k] for k in ["id", "status", "ya", "gis", "note"]),
        )
        execute(
            db,
            "insert into deals values(?,?,?) on conflict(id) do update set amount=excluded.amount,reminder=excluded.reminder",
            (r["id"], amount, r["reminder"]),
        )
        changes = []
        for k, label in [
            ("status", "Этап"),
            ("amount", "Сумма"),
            ("reminder", "Напоминание"),
            ("ya", "Яндекс"),
            ("gis", "2ГИС"),
            ("note", "Заметка"),
        ]:
            if str(prev[k]) != str(r[k]):
                changes.append(label + " · " + str(r[k] or "очищено"))
        if j.get("contactLog"):
            changes.append(j["contactLog"][:1000])
        if changes:
            execute(
                db,
                "insert into events values(?,?,?)",
                (
                    r["id"],
                    dt.datetime.now(ZoneInfo("Europe/Moscow")).isoformat(
                        timespec="microseconds"
                    ),
                    "\n".join(changes),
                ),
            )
    return {}
