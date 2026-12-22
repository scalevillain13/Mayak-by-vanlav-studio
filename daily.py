import datetime as dt, json, time, logging
import leads as L
from catalog import groups
from storage import connect, execute
import services
from urllib.parse import urlsplit
import re


def configure(j):
    cfg = {k: j[k] for k in ("enabled", "telegram", "city", "niche", "limit", "filter")}
    if cfg["city"] and cfg["city"] not in L.CITIES:
        raise ValueError("Выберите город из списка")
    if cfg["niche"] and cfg["niche"] not in groups:
        raise ValueError("Проверьте нишу")
    if cfg["telegram"] and not services.available()["telegram"]:
        raise ValueError("Сначала настройте Telegram")
    cfg["limit"] = max(1, min(100, int(cfg["limit"])))
    with connect() as db:
        execute(
            db,
            "insert into preferences values('daily',?) on conflict(key) do update set value=excluded.value",
            (json.dumps(cfg),),
        )
    return cfg


def identifiers(row):
    keys = []
    if row["site"]:
        try:
            host = urlsplit(
                row["site"] if "://" in row["site"] else "//" + row["site"]
            ).hostname
            if host and host not in (
                "vk.com",
                "vk.ru",
                "t.me",
                "ok.ru",
                "taplink.cc",
                "instagram.com",
                "www.instagram.com",
                "2gis.ru",
                "yandex.ru",
            ):
                keys.append("site:" + host.removeprefix("www."))
        except ValueError:
            pass
    phone = re.sub(r"\D", "", row["phone"].split(";")[0])
    if len(phone) >= 10:
        keys.append("phone:" + phone[-10:])
    return keys


def run(manual=False):
    L.setup()
    day = L.today()
    with connect() as db:
        cfg = L.config(db)
        if not manual and not cfg["enabled"]:
            return dict(message="Расписание выключено")
        if not execute(
            db,
            "insert into batches values(?,?) on conflict do nothing",
            (day, "Подготовка"),
        ).rowcount:
            return dict(message="Подборка за сегодня уже готова")
        sql, args = L.query({**cfg, "contact": True}, fresh=True)
        seen = set()
        for old in db.execute("select site,phone from leads join picks using(id)"):
            seen.update(identifiers(old))
        rows = []
        for r in execute(
            db, sql + L.ORDER + " limit ?", args + [max(500, cfg["limit"] * 20)]
        ):
            keys = identifiers(r)
            if seen.intersection(keys):
                continue
            seen.update(keys)
            rows.append(r)
            if len(rows) >= cfg["limit"]:
                break
        for r in rows:
            execute(db, "insert into picks values(?,?)", (r["id"], day))
        due = db.execute(
            "select l.name,d.reminder from deals d join notes n using(id) join leads l using(id) where reminder!='' and status not in ('Архив','Клиент','Новый') order by reminder"
        ).fetchall()
        due = [r["name"] for r in due if r["reminder"] <= day]
        msg = f"Маяк · {day}\n{cfg['niche'] or 'Все ниши'} · {cfg['city'] or 'Все города'}\nНовые в подборке — {len(rows)}\nСайт не указан — {sum(not r['site'] for r in rows)}\nС замечаниями — {sum(bool(r['bad']) for r in rows)}\nCRM — {sum(bool(r['crm']) for r in rows)} · ИИ — {sum(bool(r['ai']) for r in rows)}\nПриоритет 70+ — {sum(r['score'] >= 70 for r in rows)}\nНапоминания — {len(due)}"
        if due:
            msg += "\n" + ", ".join(due[:8])
        msg += "\n" + "\n".join(
            f"{r['score']} · {r['name']} · {r['city']}" for r in rows[:5]
        )
        execute(db, "update batches set summary=? where day=?", (msg, day))
    if cfg["telegram"] and not manual:
        try:
            services.telegram(msg)
        except Exception:
            msg += "\nОшибка доставки в Telegram"
            with connect() as db:
                execute(db, "update batches set summary=? where day=?", (msg, day))
    return dict(message=msg)


def loop():
    while True:
        try:
            if dt.datetime.now(L.ZoneInfo("Europe/Moscow")).hour >= 9:
                run()
        except Exception:
            logging.warning("Не удалось собрать подборку")
        time.sleep(300)


if __name__ == "__main__":
    print(run()["message"])
