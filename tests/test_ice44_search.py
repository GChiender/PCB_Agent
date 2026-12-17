import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from ice44 import search
from ice44 import reference as ref


class PublicLookup(unittest.TestCase):
    def test_fts5_reopen_cites_evidence(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp) / "cards.sqlite"
            info = search.build(db)
            self.assertEqual(info["cards"], len(json.loads((ref.HERE / "questions.json").read_bytes())))
            with self.assertRaises(FileExistsError):
                search.build(db)
            self.assertEqual(search.query("U1.EG113", db)[0]["id"], "ICE07")
            self.assertEqual(search.query("地环越界", db)[0]["id"], "ICE20")
            self.assertEqual(search.query("ICE12", db)[0]["title"], "哪一层是背钻不能切到的层")
            self.assertEqual(search.query("noSuchComponent123", db), [])
            with self.assertRaises(ValueError):
                search.query("unknown", db.with_name("absent"))
            self.assertFalse(db.with_name("absent").exists())

    def test_duplicate_id_and_bad_scope_refused(self):
        notes = search.notes()
        for bad in [notes + [notes[0]], [dict(notes[0], scope="blind")], [dict(notes[0], refs=[])]]:
            with self.assertRaises(ValueError):
                search.validate(bad)

    def test_reference_only(self):
        n = search.query("L26 背钻残桩")[0]
        self.assertEqual(n["id"], "ICE12")
        self.assertTrue(n["refs"])
        self.assertEqual(n["scope"], "reference-study")
        self.assertEqual(search.query("：?+"), [])

    def test_foreign_overlap_and_revision_are_different_questions(self):
        for q, goal in [
            ("SH173X069_NSM 轮廓", "ICE28"),
            ("21675 块孤岛", "ICE31"),
            ("XP0R8V_PT_VDDC_2 孔心压线", "ICE30"),
            ("TSC46_RD3N", "ICE32"),
        ]:
            with self.subTest(question=q):
                self.assertIn(goal, [n["id"] for n in search.query(q)])

    def test_net_identifier_outweighs_general_words(self):
        result = search.query("TSC46_RD3N 投影待查的原因", limit=1)
        self.assertEqual(result[0]["id"], "ICE32")
        self.assertEqual(search.query("线路重布线 TSC60_TD7P 位置", limit=1)[0]["id"], "ICE32")
        self.assertEqual(search.query("ICE23 原因", limit=1)[0]["id"], "ICE23")

    def test_editor_name_disambiguates_count_from_build_up(self):
        self.assertEqual(search.query("pcb-rnd 只看到 26 层如何检查叠层")[0]["id"], "ICE06")

    def test_later_repairs_and_open_issues_are_distinguishable(self):
        for q, key in [
            ("ME99.3", "ICE35"),
            ("621 对投影相交", "ICE36"),
            ("PCIe 弦高收敛", "ICE37"),
            ("TSC05_TD1N 过近", "ICE35"),
            ("层号 钻孔 4096 引脚 接触见证", "ICE38"),
        ]:
            self.assertIn(key, [c["id"] for c in search.query(q)], q)

    def test_check_fts_content_even_when_registry_survives(self):
        import sqlite3

        with TemporaryDirectory() as d:
            path = Path(d) / "card.db"
            search.build(path)
            db = sqlite3.connect(path)
            with db:
                db.execute("UPDATE ice SET title='export' WHERE id='ICE26'")
            db.close()
            with self.assertRaises(ValueError):
                search.query("ICE26", path)

    def test_exact_ids_or_release_questions_must_not_return_unrelated_results(self):
        self.assertEqual(search.query("ICE99"), [])
        self.assertEqual(search.query("ICE31")[0]["id"], "ICE31")
        self.assertIn("ICE26", [x["id"] for x in search.query("现在是否有条件直接交厂打板")])
        self.assertIn("ICE31", [x["id"] for x in search.query("哪些没接引脚的孤立铜片可以删")])

    def test_session_clip_links_need_confirmed_timestamps(self):
        c = {
            "id": "ICE90",
            "scope": "reference-study",
            "refs": [
                {
                    "url": "https://www.youtube.com/watch?v=39tvEfs9LuA&t=595s#t=595",
                    "kind": "video",
                    "label": "Zhou、Niazmand 09:55 主板",
                }
            ],
        }
        self.assertEqual(search.validate([c]), [c])
        for diff in (
            {"url": "https://www.youtube.com/watch?v=39tvEfs9LuA&t=777s#t=777"},
            {"url": "https://www.youtube.com/watch?v=39tvEfs9LuA&t=595s#t=598"},
            {"label": "Zhou 09:52"},
        ):
            with self.assertRaises(ValueError):
                search.validate([dict(c, refs=[dict(c["refs"][0], **diff)])])

    def test_time_lookup_distinguishes_cable_length_and_material(self):
        self.assertEqual(search.query("IceCube 9:55")[0]["id"], "ICE02")
        self.assertEqual(search.query("IceCube 7:18")[0]["id"], "ICE03")
        self.assertEqual(search.query("IceCube 05:16")[0]["id"], "ICE01")
        self.assertEqual(search.query("IceCube 08:48")[0]["id"], "ICE25")
        self.assertEqual(search.query("IceCube 15:23"), [])

    def test_dimensions_and_rail_names_precede_generic_editor_terms(self):
        self.assertEqual(list(search.terms("接触 1,308,144 层"))[1], "1308144")
        self.assertEqual(list(search.terms("A,1,2")), ["a", "1", "2"])
        self.assertIn("0.123456", search.terms("0.123456 mm"))
        for count in ("836,345", "836345"):
            self.assertEqual(search.query("在编辑器里包括板框吗 " + count)[0]["id"], "ICE39")
        for name in ("3V3", "XP3R3V_SMB", "XP2R2V_SMB"):
            self.assertEqual(search.query("R4 短路 SG 和 " + name)[0]["id"], "ICE30")

    def test_power_counts_bind_by_whole_number_in_both_grouping_conventions(self):
        for q in ["1356 个核心电源端子怎样分组", "1,356 个核心电源端子怎样分组"]:
            self.assertEqual(search.query(q)[0]["id"], "ICE78")
