"""Offline regression tests. Run using python -m unittest test_mayak."""

import os, sqlite3, tempfile, unittest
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
                city="",
                niche="Отели",
                limit=10,
                filter="",
            )
        )
        daily.run()
        daily.run()
        with storage.connect() as db:
            self.assertEqual(len(db.execute("select * from picks").fetchall()), 3)

    def test_providers(self):
        with storage.connect() as db:
            r = leads.getlead(db, "0")
        with (
            patch.dict(
                os.environ,
                dict(
                    YANDEX_MAPS_KEY="mock",
                    DGIS_KEY="mock",
                ),
            ),
            patch.object(services, "remote") as call,
        ):
            call.return_value = {"features": [{"properties": {"name": "Пример"}}]}
            self.assertEqual(services.maps(r, "ya")[0]["name"], "Пример")
            call.return_value = {"meta": {"code": 200}, "result": {"items": []}}
            self.assertEqual(services.maps(r, "gis"), [])
            self.assertEqual(call.call_count, 2)

    def test_analysis(self):
        import numpy as np

        with storage.connect() as db:
            r = leads.getlead(db, "0")
        with patch(
            "advisor.model",
            return_value=(lambda lines: np.array([[1.0, 0, 0, 0, 0]]), np.eye(5)),
        ):
            shots = [
                dict(
                    width=390,
                    length=230,
                    cta=True,
                    overflow=False,
                    broken=0,
                    _headings="Запись на приём",
                )
            ]
            result = services.intelligence(r, shots)
            self.assertIn("«Ванлав»", result["pitch"])
            self.assertNotIn("Vanlav", result["pitch"])
            self.assertIn("запись", result["summary"])
            self.assertNotIn("_headings", shots[0])
            self.assertGreater(result["score"], 20)
