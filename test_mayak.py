"""Offline regression tests. Run using python -m unittest test_mayak."""

import os, sqlite3, tempfile, unittest, json
from unittest.mock import patch
import catalog, storage, leads, daily, services


class Mayak(unittest.TestCase):
    def setUp(self):
        if storage.CLOUD:
            self.skipTest("Run tests without database credentials")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        def conn():
            db = sqlite3.connect(tmp.name + "/data.db")
            db.row_factory = sqlite3.Row
            return db

        dbpatch = patch.object(catalog, "connect", conn)
        dbpatch.start()
        self.addCleanup(dbpatch.stop)
        catalog.init()
        leads.setup.cache_clear()
        self.addCleanup(leads.setup.cache_clear)
        leads.setup()
        with conn() as db:
            for i, city in enumerate(
                ["Москва", "Ярославль", "деревня", "", "Казань", "Томск"]
            ):
                db.execute(
                    "insert into leads values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        str(i),
                        "Пример",
                        "Отели",
                        city,
                        "",
                        0,
                        "",
                        "7000000000" + str(i),
                        "",
                        "https://same.example" if i in (0, 1) else "",
                        "",
                        0,
                        0,
                        "hotel",
                    ),
                )

    def test_cities(self):
        self.assertIn("Яхрома", leads.CITIES)
        self.assertIn("Москва", leads.CITIES)
        sql, args = leads.query({})
        with storage.connect() as db:
            self.assertEqual(
                {r["city"] for r in db.execute(sql, args)},
                {"Москва", "Казань", "Томск", "Ярославль"},
            )

    def test_deals(self):
        leads.save(
            dict(
                id="1",
                status="Сохранён",
                amount=35590,
                reminder="2030-01-02",
                contactLog="звонок",
            )
        )
        leads.save(dict(id="1", status="Ответили"))
        with storage.connect() as db:
            r = leads.getlead(db, "1")
            self.assertEqual(
                (r["status"], r["amount"], r["reminder"]),
                ("Ответили", 35590, "2030-01-02"),
            )
            self.assertEqual(len(db.execute("select * from events").fetchall()), 2)

    def test_daily(self):
        daily.configure(
            dict(
                enabled=True,
                telegram=False,
                city="",
                niche="Отели",
                limit=10,
                filter="",
            )
        )
        with patch.object(services, "telegram") as send:
            daily.run()
            daily.run()
            send.assert_not_called()
        with storage.connect() as db:
            self.assertEqual(len(db.execute("select * from picks").fetchall()), 3)

    def test_providers(self):
        with storage.connect() as db:
            r = leads.getlead(db, "0")
        with (
            patch.dict(
                os.environ,
                dict(
                    OPENAI_API_KEY="mock",
                    YANDEX_MAPS_KEY="mock",
                    DGIS_KEY="mock",
                    TELEGRAM_CHAT_ID="mock",
                    TELEGRAM_BOT_TOKEN="mock",
                ),
            ),
            patch.object(services, "remote") as call,
        ):
            call.return_value = {"features": [{"properties": {"name": "Пример"}}]}
            self.assertEqual(services.maps(r, "ya")[0]["name"], "Пример")
            call.return_value = {"meta": {"code": 200}, "result": {"items": []}}
            self.assertEqual(services.maps(r, "gis"), [])
            call.return_value = {
                "output": [
                    {
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(
                                    dict(score=87, summary="Тест", pitch="Тест")
                                ),
                            }
                        ]
                    }
                ]
            }
            self.assertEqual(services.intelligence(r, [])["score"], 87)
            call.return_value = {"ok": True}
            services.telegram("Тест")
            self.assertEqual(call.call_count, 4)
