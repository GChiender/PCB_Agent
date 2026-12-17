import unittest
from ice44 import observe


class RuntimeMasks(unittest.TestCase):
    def test_logging_is_additive_only(self):
        source = "static void stat_do_export(rnd_hid_t *hid, rnd_hid_attr_val_t *options)\n{\n\tPCB_SUBC_LOOP(PCB->Data) {\n"
        after = observe.insert(source, "masks")
        self.assertIn("pcb_pstk_shape_at(", after)
        self.assertIn("pcb_pstk_shape_gid(", after)
        self.assertIn("pcb_pstk_bb_drills(", after)
        self.assertIn("S44_RUNTIME", after)
        self.assertEqual(after.count("static void stat_do_export("), 1)
        self.assertEqual(after.count("PCB_SUBC_LOOP(PCB->Data)"), 2)
        with self.assertRaises(ValueError):
            observe.insert(after, "masks")
        with self.assertRaises(ValueError):
            observe.insert(source.split("{")[0], "masks")


class OriginalCoverage(unittest.TestCase):
    def test_only_omitted_internal_rings_editable_one_based(self):
        from ice44 import masks

        self.assertEqual(masks.bits(1, 3), 7)
        self.assertEqual(masks.bits(42, 44), 7 << 41)
        self.assertEqual(masks.mask(1, 6, (3, 5)), 0b101011)
        for a, b, omitted in [(1, 45, ()), (0, 1, ()), (1, 2, (1,)), (1, 26, (26,)), (27, 44, (42, 42))]:
            with self.assertRaises(ValueError):
                masks.mask(a, b, omitted)
        self.assertEqual(
            masks.annotate("li:thermal { } foo", (3, 5)),
            "li:thermal { li:2 { on; noshape; } li:4 { on; noshape; } } foo",
        )
        with self.assertRaises(ValueError):
            masks.annotate("li:thermal { on }", (3, 5))

    def test_layer_and_group_and_slot_must_all_agree(self):
        from ice44 import masks

        expected = {"V1": (7, 5, 1, 0), "P2": (0, 1 << 43, 1, 0), "P3": (2**44 - 1, 2**44 - 1, 1, 1)}
        output = [
            "S44_RUNTIME V1 4 00000000007 00000000005 00000000005 1 0",
            "S44_RUNTIME P2 5 00000000000 80000000000 80000000000 1 0",
            "S44_RUNTIME P3 7 fffffffffff fffffffffff fffffffffff 1 1",
        ]
        self.assertEqual(masks.compare(output, expected)["objects"], 3)
        for variant in (
            output[1:],
            output + [output[0]],
            [output[0].replace("005", "007", 1), *output[1:]],
            [*output[:-1], output[-1][:-1] + "0"],
            [*output, "S44_ERROR unknown key"],
            [output[0].replace(" 4 ", " 5 "), *output[1:]],
        ):
            with self.assertRaises(ValueError):
                masks.compare(variant, expected)

    def test_masked_plated_through_holes_keep_all_hole_faces(self):
        from ice44 import masks

        record = {"V123": (7, 5, 1, 0)}
        report = masks.compare(["S44_RUNTIME V123 111 00000000007 00000000005 00000000005 1 0"], record)
        self.assertEqual(report["drill_faces"], 3)
        self.assertEqual(report["copper_faces"], 2)
        with self.assertRaises(ValueError):
            masks.compare(["S44_RUNTIME V123 111 00000000005 00000000005 00000000005 1 0"], record)


class LayerRetention(unittest.TestCase):
    def test_only_the_registered_profile_may_be_checked_by_native_editor(self):
        import tempfile
        from pathlib import Path
        from ice44 import stitch, whole

        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            (p / "S44-R12.lht").write_text("modified")
            with self.assertRaisesRegex(ValueError, "wrong experiment draft"):
                stitch.editor(p, p, "invalid", 12)
            with self.assertRaises((ValueError, FileNotFoundError)) as message:
                whole.verify(p, 12)
            self.assertNotIn("choose R", str(message.exception))

    def test_id_order_and_missing_via_are_failures(self):
        from ice44 import masks
        import io

        title = "ha:meta { title={S44-R11 | local practice changes | DO NOT FAB}; }\n"
        body = [
            "ha:padstack_ref.38 { li:thermal { } s44_id=V78; }\n",
            "ha:padstack_ref.39 { li:thermal { } s44_id=V41; }\n",
        ]
        layers = [f"ha:Cu{i + 1:02d}_test {{ lid={i}; }}\n" for i in range(44)]
        out = io.StringIO()
        masks.transform([title, *body, *layers], out, {"V41": (24,)})
        self.assertIn(body[0], out.getvalue())
        self.assertIn("li:23 { on; noshape; }", out.getvalue())
        self.assertIn("S44-R12", out.getvalue())
        for variant in (
            [title, *body, *layers[1:]],
            [title, *body, *layers[::-1]],
            [title, body[0], *layers],
            [title, *body, *body, *layers],
        ):
            with self.assertRaises(ValueError):
                masks.transform(variant, io.StringIO(), {"V41": (24,)})


class PessimisticConnectivity(unittest.TestCase):
    def test_absent_ring_excludes_only_its_own_layer_and_keeps_contacts_on_other_planes(self):
        from ice44 import ringcheck

        members = {
            "V1": ("7", 1, 26, None),
            "A2": ("7", 2, 2, None),
            "A3": ("7", 3, 3, None),
            "V4": ("7", 1, 26, None),
        }
        joins = [("A2", "V1", 2), ("A3", "V1", 3), ("A3", "V4", 3), ("V1", "V4", 4)]
        mesh, omitted = ringcheck.rebuild({"7": "SG"}, members, joins, {"V1": (3,)})
        self.assertEqual(mesh.bridges, [joins[0], *joins[2:]])
        self.assertEqual(omitted, [joins[1]])
        self.assertEqual(mesh.find("A2"), mesh.find("A3"))
        for wrong in [("A3", "V1", 2), ("A3", "V1", 7), ("V1", "V4", 3)]:
            with self.assertRaises(ValueError):
                ringcheck.rebuild({"7": "SG"}, members, [wrong], {"V1": (3,)})
        with self.assertRaises(ValueError):
            ringcheck.rebuild({"7": "CLK"}, members, joins, {"V1": (3,)})

    def test_no_unchecked_claims_from_a_mixed_model(self):
        from ice44 import ringcheck

        refdata = {
            "source": "a",
            "model": "S44-R11",
            "profile": "x",
            "objects": 90054,
            "drill_faces": 1372286,
            "group_and_layer": True,
            "checked_twice": True,
            "slot_references": 2,
            "copper_faces": 1402504,
            "omissions": 0,
            "release": "BLOCKED",
        }
        current = dict(refdata, source="b", model="S44-R12", omissions=94360, copper_faces=1308144)
        self.assertEqual(ringcheck.difference(refdata, current), 94360)
        for k, v in {
            "drill_faces": 1372285,
            "copper_faces": 1402504,
            "checked_twice": False,
            "group_and_layer": False,
            "slot_references": 0,
            "profile": "y",
            "source": "a",
            "release": "PASS",
        }.items():
            with self.assertRaises(ValueError):
                ringcheck.difference(refdata, dict(current, **{k: v}))


class RingStrategy(unittest.TestCase):
    def test_sweep_retains_the_larger_envelope_as_a_control(self):
        from ice44 import sweep

        before = {"V1": [[3, "A1", 0.12], [5, "V2", 0.125]], "V2": [[8, "W1", 0.11]]}
        after = {"V1": [[3, "A1", 0.12], [5, "W2", 0.14]]}
        self.assertEqual(sweep.reduced(before, after), {"unchanged": 1, "changed": 1, "outside_band": 1})
        for bad in (
            {"V1": [[3, "V1", 0.10]]},
            {"V1": [[7, "W2", 0.24]]},
            {"V3": []},
            {"V2": [[8, "W1", 0.11], [8, "V1", 0.12]]},
        ):
            with self.assertRaises(ValueError):
                sweep.reduced(before, bad)

    def test_r12_has_its_own_conservative_connectivity_witness(self):
        from ice44 import trace

        self.assertEqual(trace.report_file(12).name, "ringcheck.json")
        self.assertEqual(trace.style(12, False), "no lateral tap on ringless layers")
        self.assertEqual(trace.style(11, True), "layer profile")
        self.assertEqual(trace.style(11, False), "uniform")


class CatalogFaces(unittest.TestCase):
    def test_revision_and_exceptions_bound_to_one_board_only(self):
        from ice44 import catalog

        self.assertEqual(catalog.edition(True, 12, True), 12)
        for bad in ((True, 12, False), (True, 13, True), (False, 12, True)):
            with self.assertRaises(ValueError):
                catalog.edition(*bad)

    def test_profile_suppression_belongs_to_its_via_and_not_the_entire_net(self):
        import sqlite3
        from ice44 import catalog

        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        catalog.schema(db)
        db.execute("INSERT INTO meta VALUES ('R12','demo')")
        db.execute("INSERT INTO network VALUES (7,'SG',2,1,0)")
        db.executemany("INSERT INTO body VALUES (?,7,1,26,'V8')", [("V8",), ("V9",)])
        catalog.rings(db, {"V8": (3, 5, 22)})
        self.assertEqual(catalog.resolve(db, "V8")["omitted_rings"], [3, 5, 22])
        self.assertEqual(catalog.resolve(db, "V9")["omitted_rings"], [])
        self.assertNotIn("omitted_rings", catalog.resolve(db, "SG"))

    def test_an_omission_cannot_cross_a_drilled_interval(self):
        import sqlite3
        from ice44 import catalog

        for case in [{"V8": (27,)}, {"V8": (1,)}, {"V8": (3, 3)}, {"P1": (2,)}]:
            db = sqlite3.connect(":memory:")
            self.addCleanup(db.close)
            catalog.schema(db)
            db.execute("INSERT INTO network VALUES (7,'SG',2,1,0)")
            db.execute("INSERT INTO body VALUES ('V8',7,1,26,'V8')")
            with self.assertRaises(ValueError):
                catalog.rings(db, case)


class ModelBinding(unittest.TestCase):
    def test_masked_recess_uses_registered_profile_and_an_explicit_r11_link(self):
        from ice44 import recess, masks

        child = {
            "predecessor": masks.facts("model11")["source"],
            "revision": "S44-R12",
            "omitted_rings": 94360,
            "source": masks.facts("omissions")["source"],
        }
        self.assertEqual(recess.study(11), "sweep")
        self.assertEqual(recess.study(12, child), "sweep-profile")
        for key, val in (
            ("predecessor", "wrong"),
            ("omitted_rings", 1),
            ("revision", "S44-R11"),
            ("source", "unverified"),
        ):
            with self.assertRaises(ValueError):
                recess.study(12, dict(child, **{key: val}))
        with self.assertRaises(ValueError):
            recess.study(13)


class RegisteredViewer(unittest.TestCase):
    def test_profiled_board_retains_r11_feeds(self):
        from ice44 import later, islands

        wires = {item[2] for item in islands.FEEDS.values()}
        self.assertTrue(later.cover({"SG"}, wires | {"SG"}, 12))
        with self.assertRaises(ValueError):
            later.cover({"SG"}, {"SG"}, 12)

    def test_changed_ring_coordinates_refuse_overlay(self):
        from ice44 import later

        self.assertEqual(
            later.compare_masks([["V1", "SG", "x", [3, 5]], ["V2", "net", "y", []]], {"V1": (3, 5)}), 2
        )
        for missing in ({"V2": (3, 5)}, {"V1": (3,)}, {"V1": (5, 3)}):
            with self.assertRaises(ValueError):
                later.compare_masks([["V1", "SG", "x", [3, 5]]], missing)


class AttachedLayout(unittest.TestCase):
    def test_reference_attachment_is_resolved_as_a_readonly_uri(self):
        import tempfile
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        from unittest.mock import patch
        from ice44 import ringcheck

        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "new.sqlite"
            ref = Path(d) / "layout.sqlite"
            with closing(sqlite3.connect(ref)) as db:
                db.execute("CREATE TABLE sample(k INTEGER)")
                db.execute("INSERT INTO sample VALUES (7)")
                db.commit()

            def require_data(db):
                self.assertEqual(db.execute("SELECT k FROM layout.sample").fetchall(), [(7,)])
                with self.assertRaises(sqlite3.OperationalError):
                    db.execute("INSERT INTO layout.sample VALUES (8)")
                return [], list(range(4096)), list(range(2048))

            with (
                patch.object(ringcheck.closure, "signal_paths", require_data),
                patch.object(ringcheck.return_paths, "verify", return_value=True),
            ):
                uri = ref.resolve().as_uri() + "?mode=ro&immutable=1"
                with closing(sqlite3.connect(target)):
                    pass
                self.assertTrue(ringcheck.paths(target, uri))
