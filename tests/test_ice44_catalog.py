from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from ice44 import catalog


def wire(oid=12, source="BRD", name="CLK"):
    return dict(id=oid, net=name, origin=source, width=0.0762, span=[24, 24], ends=[[0, 1], [2, 1]])


def case(oid=12):
    return dict(uid=1, kind="thin copper", at=[1, 1], layer=24, sides=[[oid], []])


class CaseDatabase(unittest.TestCase):
    def memory(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        catalog.schema(db)
        db.execute("INSERT INTO network VALUES(101,'CLK',2,1,0)")
        db.execute("INSERT INTO parent VALUES(12,181,1,24,1,1,76200,'CLK')")
        return db

    def test_complete_64_piece_segment_and_interrupted_chain(self):
        db = self.memory()
        db.execute("UPDATE parent SET pieces=64")
        db.executemany(
            "INSERT INTO parent VALUES(?,181,1,24,?,64,76200,'CLK')", ((11 + i, i) for i in range(2, 65))
        )
        pieces = catalog.resolve(db, "SEG-181")["parent"]
        self.assertEqual([r["piece"] for r in pieces], list(range(1, 65)))
        self.assertEqual(catalog.resolve(db, "ID-75")["parent"], pieces[-1:])
        db.execute("DELETE FROM parent WHERE piece=50")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            catalog.resolve(db, "SEG-181")

    def test_preview_fields_cannot_be_confused_with_complete_reports(self):
        db = self.memory()
        db.execute("UPDATE network SET pins=9")
        db.executemany(
            "INSERT INTO legend VALUES(?,NULL,'CLK',0,0,1,1,1)", ((f"U1.{i}",) for i in range(9))
        )
        db.execute("INSERT INTO object VALUES(12,'CLK','BRD',NULL,24,24,0.0762)")
        db.executemany(
            "INSERT INTO finding VALUES(?,'thin copper',0,0,24)", ((i,) for i in range(1, 14))
        )
        db.executemany("INSERT INTO sides VALUES(?,1,1,12)", ((i,) for i in range(1, 14)))
        data = catalog.resolve(db, "CLK")
        self.assertEqual((len(data["contacts"]), data["contacts_omitted"]), (8, 1))
        self.assertEqual((len(data["examples"]), data["examples_omitted"]), (12, 1))
        self.assertEqual(catalog.resolve(db, "DRC-3")["examples_omitted"], 0)

    def test_roundtrip_via_native_and_source_identifiers(self):
        db = self.memory()
        catalog.assign(db, {"12": wire()}, [case()])
        for term in ("clk", "DRC-1", "SEG-181", "ID-12"):
            record = catalog.resolve(db, term)
            self.assertEqual(record["issues"], 1)
            self.assertEqual(record["examples"][0]["uid"], 1)
            self.assertEqual(record["release"], "BLOCKED")
        self.assertEqual(catalog.resolve(db, "drc-1")["elements"][0]["segment"], 181)
        for bad in ("CLK_", "DRC-0", "DRC-2", "' or 1=1", "?.1", "ID-13"):
            with self.assertRaises(ValueError):
                catalog.resolve(db, bad)

    def test_thin_report_ties_back_to_parent_geometry(self):
        for obj in (
            wire(13),
            wire(source="GUIDED"),
            wire(name="OTHER"),
            dict(wire(), width=0.09906),
            dict(wire(), span=[1, 1]),
        ):
            db = self.memory()
            with self.assertRaises(ValueError):
                catalog.assign(db, {str(obj["id"]): obj}, [case(obj["id"])])
        with self.assertRaises(ValueError):
            catalog.assign(self.memory(), {"12": wire()}, [dict(case(), uid=2)])
        with self.assertRaises(ValueError):
            catalog.assign(self.memory(), {"12": wire()}, [])

    def test_probe_requires_complete_pins_and_traceable_reports(self):
        from ice44 import probe

        db = self.memory()
        db.execute("UPDATE network SET pins=1")
        with self.assertRaisesRegex(ValueError, "pin count"):
            probe.run_group(db, "network", "SELECT name FROM network")
        db.execute("INSERT INTO legend VALUES('U1.A',NULL,'CLK',0,0,1,1,1)")
        self.assertEqual(probe.run_group(db, "network", "SELECT name FROM network"), 1)
        db.execute("INSERT INTO finding VALUES(1,'pair hole',0,0,24)")
        with self.assertRaisesRegex(ValueError, "report"):
            probe.run_group(db, "reports", "SELECT 'DRC-'||uid FROM finding")
        self.assertEqual(probe.run_group(db, "segments", "SELECT 'SEG-'||segment FROM parent"), 1)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            probe.run_group(db, "segments", "SELECT 'SEG-181' UNION ALL SELECT 'SEG-181'")

    def test_query_rejects_unpinned_file_before_opening(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "unrelated"
            path.write_bytes(b"private")
            with self.assertRaises(ValueError):
                catalog.lookup(path, "CLK")
            self.assertEqual(path.read_bytes(), b"private")

    def test_changed_parent_scope_uses_real_immutable_board_version(self):
        db = self.memory()
        db.execute("INSERT INTO meta VALUES ('R8','evidence')")
        db.execute("INSERT INTO edits VALUES (12,1,1,2,2,1.001,1,2,2)")
        found = catalog.resolve(db, "ID-12")
        self.assertEqual(found["revision"], "S44-R8")
        self.assertEqual(found["examples"], [])
        self.assertEqual(found["parent"][0]["segment"], 181)
        self.assertAlmostEqual(found["parent"][0]["x1"], 1.001)
        with self.assertRaises(ValueError):
            catalog.assign(db, {"12": wire()}, [case()])

    def test_width_edits_keep_original_geometry_and_exclude_old_diagnostics(self):
        db = self.memory()
        db.execute("INSERT INTO meta VALUES('R11','test')")
        catalog.resize(db, {12: (24, 76200, "CLK")})
        self.assertEqual(catalog.assign(db, {}, [])["thin_lines"], 0)
        parent = catalog.resolve(db, "ID-12")["parent"][0]
        self.assertEqual(parent["width_nm"], 76200)
        self.assertEqual(parent["active_width_nm"], 114300)
        self.assertEqual(catalog.resolve(db, "CLK")["revision"], "S44-R11")
        with self.assertRaises(ValueError):
            catalog.assign(db, {"12": wire()}, [case()])
        for change in [(24, 99060, "CLK"), (28, 76200, "CLK"), (24, 76200, "OTHER")]:
            with self.assertRaises(ValueError):
                catalog.resize(self.memory(), {12: change})

    def test_retired_plane_links_compared_against_active_copper(self):
        db = self.memory()
        db.execute("INSERT INTO meta VALUES('R11','test')")
        db.execute("INSERT INTO body VALUES('A2',101,27,27,'A2')")
        data = {
            "points": {"A1 A2": {"layer": 27, "touch": [[1.0, 1.5]]}},
            "drop": {"A1": {"layer": 27, "area_mm2": 0.06}},
        }
        self.assertEqual(catalog.markers(db, data), 1)
        dot = catalog.resolve(db, "dot-1")
        self.assertEqual(dot["removed"], ["A1"])
        self.assertEqual(dot["scope"], "R10 point")
        self.assertEqual(dot["touch"], [[1.0, 1.5]])
        with self.assertRaises(ValueError):
            catalog.resolve(db, "DOT-2")
        with self.assertRaises(ValueError):
            catalog.markers(self.memory(), data)

    def test_revision_selection_does_not_downgrade(self):
        self.assertEqual(catalog.edition(None, None, None), 7)
        self.assertEqual(catalog.edition("a", None, None), 8)
        self.assertEqual(catalog.edition("a", 11, "p"), 11)
        for args in [
            (None, 11, "p"),
            ("a", 11, None),
            ("a", 10, "p"),
            ("a", 7, None),
            (None, 9, None),
            ("a", 12, None),
        ]:
            with self.assertRaises(ValueError):
                catalog.edition(*args)

    def test_recess_crosslinks_have_independent_projection_ids(self):
        db = self.memory()
        db.execute("INSERT INTO meta VALUES('R11','model')")
        for k, a, b in (("V1", 1, 26), ("V2", 27, 44)):
            db.execute("INSERT INTO body VALUES (?,101,?,?,?)", (k, a, b, k))
        m = {
            "V1": {
                "net": "CLK",
                "span": [1, 26],
                "direction": [26, 6, 5],
                "diameter": 0.3048,
                "closest": None,
            }
        }
        catalog.backlinks(db, m, [["V1", "V2", -0.004]])
        self.assertEqual(catalog.resolve(db, "V1")["recess"]["direction"], [26, 6, 5])
        pair = catalog.resolve(db, "BD-1")
        self.assertEqual(pair["mate"], "V2")
        self.assertEqual(pair["scope"], "extra recess projection")
        self.assertEqual(catalog.resolve(db, "V2")["projected"], ["BD-1"])
        with self.assertRaises(ValueError):
            catalog.resolve(db, "BD-2")

    def test_signed_delta_accepts_pair_or_exact_conductors_only(self):
        db = self.memory()
        db.execute("INSERT INTO meta VALUES('R12','test')")
        for i, s in enumerate("PN", 111):
            db.execute("INSERT INTO network VALUES(?,?,2,1,0)", (i, "TSC00_TD0" + s))
        row = dict(peak=1, z=5, profile=[[0, 0], [1, -0.2]], end_mm=0.1)
        catalog.deltas(db, {"TSC00_TD0": row})
        for suffix in ("", "N", "P"):
            found = catalog.resolve(db, "tsc00_td0" + suffix)
            self.assertEqual(found["delta"]["peak_mm"], -0.2)
            self.assertFalse(found["delta"]["timing_verified"])
            self.assertEqual(found["delta"]["stations"], 2)
        self.assertNotIn("delta", catalog.resolve(db, "CLK"))
        for bad in ("TSC00_TD0X", "TSC00_TD1", "TSC00_TD0-"):
            with self.assertRaises(ValueError):
                catalog.resolve(db, bad)

    def test_survey_coordinates_are_one_based_from_lower_left(self):
        db = self.memory()
        db.execute("INSERT INTO meta VALUES ('R12','model')")
        data = dict(
            layers={"5": dict(layer=5, percent=31.22)},
            grid={"5": [[x + y for x in range(37)] for y in range(27)]},
        )
        catalog.strips(db, data)
        self.assertEqual(catalog.resolve(db, "CU-5")["fill"]["percent"], 31.22)
        selected = catalog.resolve(db, "CU-5.37.27")
        self.assertEqual(selected["tile_pct"], 62)
        self.assertEqual(selected["bounds_mm"], [360, 260, 370, 265])
        for key in ["CU-5.1.0", "CU-0", "CU-45", "CU-4.5.7", "CU-5.38.10", "CU-5.1.28", "CU-5.1"]:
            with self.assertRaises(ValueError):
                catalog.resolve(db, key)

    def test_core_chain_and_decoupler_keys_are_bound_to_the_model(self):
        db = self.memory()
        db.execute("INSERT INTO meta VALUES ('R12','model')")
        legs = [
            dict(
                key="16A",
                stage="PU3217",
                choke="PL3220",
                resistor="PR3213",
                source="55",
                snubber_c="PC1550",
                snubber_r="PR2404",
                input_link="a",
                output_link="b",
            ),
            dict(
                key="1B",
                stage="PU3036",
                choke="PL3053",
                resistor="PR3026",
                source="14",
                snubber_c="C3316",
                snubber_r="R3028",
                input_link="b",
                output_link="c",
            ),
        ]
        payload = dict(
            series=["16A", "1B"], branches=legs, paths={"C1762": dict(ground={"via": "V256841"})}
        )
        catalog.powerlinks(db, payload)
        a = catalog.resolve(db, "CORE-16A")
        self.assertEqual(a["next"], "1B")
        self.assertEqual(a["branch"]["choke"], "PL3220")
        self.assertIsNone(a["previous"])
        self.assertEqual(a["diagram"], 5)
        self.assertEqual(catalog.resolve(db, "core-1b")["previous"], "16A")
        self.assertEqual(catalog.resolve(db, "CAP-C1762")["path"]["ground"]["via"], "V256841")
        for key in ["CORE-1A", "CORE-1", "CORE-17A", "CAP-C9"]:
            with self.assertRaises(ValueError):
                catalog.resolve(db, key)


class WebIndex(unittest.TestCase):
    def test_exact_layer_and_distinct_net_probes(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        catalog.schema(db)
        db.execute("INSERT INTO meta VALUES ('R12','registered')")
        evidence = catalog.evidence("webs")
        with self.assertRaises(ValueError):
            catalog.webrows(db, dict(evidence, axial_gap_mm=0.15))
        with self.assertRaises(ValueError):
            catalog.webrows(db, dict(evidence, source="unrelated"))
        catalog.webrows(db, evidence)
        self.assertEqual(catalog.resolve(db, " WEB-27 ")["gap_mm"], 0.2032)
        self.assertEqual(catalog.resolve(db, "web-x-12")["ids"], ["V103359", "V211243"])
        self.assertIsNone(catalog.resolve(db, "WEB-1")["axial_gap_mm"])
        self.assertEqual(db.execute("SELECT count(*) FROM web").fetchone()[0], 88)
        with self.assertRaises(ValueError):
            catalog.resolve(db, "WEB-45")


class RealIndex(unittest.TestCase):
    def test_r12_can_resolve_recesses_after_all_linked_tables_exist(self):
        import os

        if not os.environ.get("S44_REPLAY"):
            self.skipTest("optional local post-submission data")
        root = Path(os.environ["S44_REPLAY"]).resolve()
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "catalog"
            data = catalog.build(
                root / "SMB-R6.sqlite",
                root / "strict12/contacts.sqlite",
                root / "lines7/parents.tsv",
                root / "pll/witness.json",
                root / "loc12/positions.json",
                out,
                revision=12,
                adjustments=root / "r8/adjustment.json",
                points=root / "r11/points.json",
                marks=root / "bd/marks.json",
                sweep=root / "reduced",
                profile=root / "layers/via_faces.tsv",
                tandem=root / "tandem/details.json",
                tiles=root / "fill/tiles.json",
                power=root / "core/detail.json",
            )
            self.assertEqual((data["web_queries"], data["objects"], data["findings"]), (88, 1242, 621))
            proof = catalog.evidence("catalog-replay")
            self.assertEqual(proof["registered"], catalog.evidence("catalog12")["sha256"])
            if sqlite3.sqlite_version == "3.53.4":
                self.assertEqual(data["sha256"], proof["alternative"])
                with self.assertRaisesRegex(ValueError, "unregistered"):
                    catalog.lookup(out / "SMB-R12.sqlite", "V271716")
                self.assertEqual(proof["differing_byte_offset"], [99])
                return
            self.assertEqual(data["sha256"], proof["registered"])
            result = catalog.lookup(out / "SMB-R12.sqlite", "V271716")
            self.assertEqual(result["recess"]["closest"][0], 12)
            self.assertIn("omitted_rings", result)
