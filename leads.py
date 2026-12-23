"""Queries shared by the search, CRM and daily selection."""

import csv, json, threading, datetime as dt
from storage import connect, execute, CLOUD
from pathlib import Path
from zoneinfo import ZoneInfo
from functools import lru_cache

STAGES = ["Новый", "Переговоры", "В работе", "Клиент"]
LABELS = ["Новые", "Переговоры", "В работе", "Клиенты"]
LEGACY = {"Сохранён": "Новый", "Написали": "Переговоры",
          "Ответили": "Переговоры", "Предоплата": "В работе"}
# Preserve original records and history while grouping old stages in the UI.
STATUS = "case n.status " + " ".join(
    f"when '{old}' then '{new}'" for old, new in LEGACY.items()
) + " else coalesce(n.status,'Новый') end"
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
            "chain_domains(niche text,brand text,company_key text,primary key(niche,brand))",
            "deals(id text primary key,amount bigint,reminder text)",
            "events(id text,stamp text,body text)",
            "preferences(key text primary key,value text)",
            "batches(day text primary key,summary text)",
            "picks(id text primary key,day text)",
            "reviews(id text primary key,score int,summary text,stamp text)",
        ]:
            db.execute("create table if not exists " + definition)
        refresh_chains(db)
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


def brand_sql():
    # searchable starts with the casefolded name even on PostgreSQL with C locale.
    name = "substr(searchable,1,length(name))" if CLOUD else "fold(name)"
    return f"replace(trim({name}),'ё','е')"


def refresh_chains(db):
    version = json.dumps([tuple(row[k] for k in ("source", "stamp"))
                          for row in db.execute("select * from info order by source")])
    old = db.execute("select value from preferences where key='chains_v1'").fetchone()
    if old and old["value"] == version:
        return
    db.execute("delete from chain_domains")
    # Use a name only for established networks with one unambiguous website.
    db.execute(f"""insert into chain_domains(niche,brand,company_key)
        select niche,brand,min(identity_key) from (
            select niche,{brand_sql()} brand,{identity_sql(False)} identity_key,city
            from leads where site!='' and length(trim(name))>=12
        ) named group by niche,brand
        having count(distinct city)>=5 and min(identity_key)=max(identity_key)
        on conflict do nothing""")
    execute(db, """insert into preferences values('chains_v1',?)
        on conflict(key) do update set value=excluded.value""", (version,))


def identity_sql(infer=True):
    # Keep paths for shared platforms where different profiles are different businesses.
    url = "replace(replace(lower(trim(site)),'https://',''),'http://','')"
    if CLOUD:
        host = f"split_part(split_part(split_part(split_part({url},'/',1),':',1),chr(63),1),'#',1)"
        phone = "regexp_replace(split_part(phone,';',1),'[^0-9]','','g')"
    else:
        host = f"site_host({url})"
        phone = "phone_digits(phone)"
    domain = f"case when substr({host},1,4)='www.' then substr({host},5) else {host} end"
    fallback = """case when trim(address)!='' then 'address:' || lower(name||'|'||city||'|'||address)
                       else 'id:' || id end"""
    inferred = ""
    if infer:
        inferred = f"""when length(trim(name))>=12 then coalesce(
            (select c.company_key from chain_domains c
             where c.niche=source_row.niche and c.brand={brand_sql()}),
             {fallback})"""
    return f"""case
        when trim(site)!='' then 'web:' || case
            when {domain} in ('vk.com','vk.ru','ok.ru','taplink.cc','instagram.com',
                '2gis.ru','yandex.ru','yandex.com','wa.me','t.me','facebook.com')
            then rtrim(replace({url},'www.',''),'/') else {domain} end
        when length({phone})>=10 then 'tel:' || substr({phone},length({phone})-9)
        when trim(email)!='' then 'mail:' || lower(trim(email))
        {inferred}
        else {fallback} end"""


def query(q, fresh=False):
    where = ["1=1"]
    args = []
    if not (q.get("status") or q.get("id") or q.get("board")):
        where.append("city in (select city from urban)")
    for k in ("niche", "city", "status", "id", "day"):
        if q.get(k):
            where.append(k + "=?")
            args.append(q[k])
    discovery = not (q.get("board") or q.get("status") or q.get("id"))
    if fresh:
        where.append("day is null")
    if q.get("status") or q.get("board"):
        where.append("saved=1")
    if q.get("board"):
        where.append("status!='Архив'")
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
 l.lat,l.lon,l.kind,{"l.searchable," if CLOUD else ""}{STATUS} status,case when n.id is null then 0 else 1 end saved,coalesce(n.ya,'Не проверено') ya,coalesce(n.gis,'Не проверено') gis,coalesce(note,'') note,t.result,t.stamp,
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
    if discovery:
        # Filter first so a city search can show its local branch. A saved
        # branch suppresses the domain everywhere, even outside that city.
        used = "select " + identity_sql() + " from leads source_row join notes using(id)"
        if fresh:
            used += " union select " + identity_sql() + " from leads source_row join picks using(id)"
        sql = f"""select * from (
            select candidates.*, row_number() over (
                partition by company_key order by (site!='') desc, {SORT_KEYS}
            ) as position_in_company from (
                select source_row.*, {identity_sql()} as company_key from ({sql}) source_row
            ) candidates
        ) unique_leads where position_in_company=1 and company_key not in ({used})"""
    return sql, args


SORT_KEYS = "score desc, (phone!='') desc, (email!='') desc, (address!='') desc,name,id"
ORDER = " order by " + SORT_KEYS


def item(row):
    r = dict(row)
    for key in ("searchable", "company_key", "position_in_company", "saved"):
        r.pop(key, None)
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
        r["status"] = LEGACY.get(r["status"], r["status"])
        if (
            r["status"] not in ["Архив"] + STAGES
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
