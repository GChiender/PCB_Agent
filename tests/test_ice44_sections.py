"""Two editable cross-referenced views of the same verified S44 master."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


class Projections(unittest.TestCase):
    def setUp(self):
        from ice44.tools import kicad_sections as s

        self.s = s
        self.a, self.b = s.SECTIONS

    def test_no_renumbered_internal_planes_and_no_third_board(self):
        self.assertEqual([(k.low, k.high) for k in self.s.SECTIONS], [(1, 26), (27, 44)])
        self.assertEqual(
            [self.a.copper(z) for z in (1, 2, 25, 26)], ["F.Cu", "In1.Cu", "In24.Cu", "B.Cu"]
        )
        self.assertEqual(
            [self.b.copper(z) for z in (27, 28, 43, 44)], ["F.Cu", "In1.Cu", "In16.Cu", "B.Cu"]
        )
        self.assertEqual([self.b.layer_id(z) for z in (27, 28, 43, 44)], [0, 4, 34, 2])
        for z in range(1, 45):
            self.assertEqual(sum(k.includes(z) for k in self.s.SECTIONS), 1)
        for k, z in [(self.a, 0), (self.a, 27), (self.b, 26), (self.b, 45)]:
            with self.assertRaises(ValueError):
                k.copper(z)

    def test_interface_retains_skip_on_either_side_and_real_extent(self):
        self.assertEqual(self.a.clip(1, 44), (1, 26))
        self.assertEqual(self.b.clip(1, 44), (27, 44))
        self.assertIsNone(self.b.clip(1, 26))
        self.assertIsNone(self.a.clip(27, 44))
        self.assertEqual(self.b.clip(43, 44), (43, 44))
        for a, b in [(0, 2), (26, 1), (27, 45), (20, 20), (26, 27)]:
            with self.assertRaises(ValueError):
                self.a.clip(a, b)
        skipped = {2, 24, 26, 27, 39}
        a = self.a.via_profile(1, 44, 200000, 440000, skipped)
        b = self.b.via_profile(1, 44, 200000, 440000, skipped)
        self.assertEqual([a[i] for i in (1, 2, 25, 26)], [440000, 200000, 440000, 200000])
        self.assertEqual([b[i] for i in (27, 30, 39, 44)], [200000, 440000, 200000, 440000])
        self.assertEqual(set(a) | set(b), set(range(1, 45)))
        with self.assertRaises(ValueError):
            self.a.via_profile(1, 26, 300000, 450000, {26})

    def test_zone_windows_must_remain_separate_and_at_full_precision(self):
        contours = "ta:contour { { 1mm; 0mm } { 3mm; 0mm } { 2mm; 6mm } } ta:contour { { 1.222222mm; 1mm } { 2mm; 1mm } { 2mm; 2mm } }"
        fragments = list(self.s.contours(contours))
        self.assertEqual(len(fragments), 2)
        self.assertEqual(fragments[1], [(1222222, 1000000), (2000000, 1000000), (2000000, 2000000)])
        for bad in ("", contours[:-9], contours.replace("1.222222mm", "1.2222221mm")):
            with self.assertRaises(ValueError):
                list(self.s.contours(bad))

    def test_refuse_mutated_master_and_reuse_of_destination(self):
        with TemporaryDirectory() as d:
            p = Path(d)
            master = p / "S44-R12.lht"
            master.write_text("ha:pcb-rnd-board-v8 {}", encoding="ascii")
            with self.assertRaises(ValueError):
                self.s.convert(master, p / "out")
            self.assertFalse((p / "out").exists())
            with self.assertRaises(FileExistsError):
                self.s.convert(master, p)
            self.assertEqual(master.read_text(), "ha:pcb-rnd-board-v8 {}")

    @unittest.skipUnless(os.getenv("S44_SECTIONS"), "private KiCad projections")
    def test_section_files_link_back_to_the_master(self):
        self.s.verify(Path(os.environ["S44_SECTIONS"]))

    def test_anchor_never_introduces_an_island_in_a_recess(self):
        symmetric = [(-6000, -4000), (6000, -4000), (6000, 4000), (-6000, 4000)]
        self.assertEqual(self.s.anchor(tuple(symmetric)), (0, 0))
        outside = tuple((x + 11000, y) for x, y in symmetric)
        p = self.s.anchor(outside)
        self.assertGreater(p[0], 5000 + 500)
        self.assertLess(p[0], 17000 - 500)
        self.assertEqual([(u - p[0] + p[0], v - p[1] + p[1]) for u, v in outside], list(outside))
        with self.assertRaises(ValueError):
            self.s.anchor(((0, 0), (100, 0), (25, 100)))

    def test_every_transition_is_joined_by_source_key_not_nearest_position(self):
        self.assertEqual(self.s.identifier("via", 3), self.s.identifier("via", 3))
        self.assertNotEqual(self.s.identifier("via", 3), self.s.identifier("via", 4))
        self.assertNotEqual(self.s.identifier("pin", 3), self.s.identifier("via", 3))
        with self.assertRaises(ValueError):
            self.s.identifier("via", -1)
        with self.assertRaises(ValueError):
            self.s.identifier("via", 16**12)

    def test_same_pad_after_native_rotation_but_different_recess_rejected(self):
        p = [(0, 0), (3000, 0), (4000, 4000), (0, 1000)]
        self.assertEqual(self.s.cycle(p), self.s.cycle(p[1:] + p[:1]))
        self.assertEqual(self.s.cycle(p), self.s.cycle(p[::-1]))
        self.assertNotEqual(self.s.cycle(p), self.s.cycle(p[:3] + [(0, 999)]))

    def test_fingerprint_detects_layer_number_net_hole_and_vertex_changes(self):
        def geometry(layer, net, nm):
            w = self.s.Witness()
            w.zones(11, layer, net, "R1", [[(0, 0), (9, 7), (15, 0)], [(2, 1), (4, 2), (nm, 1)]])
            return w.export()

        base = geometry(1, "SG", 5)
        for args in [(2, "SG", 5), (1, "SS", 5), (1, "SG", 6)]:
            self.assertNotEqual(base, geometry(*args))
        self.assertEqual(base["objects"], dict(zone=1, vertices=6, windows=1))
        w = self.s.Witness()
        w.add("via", 57, "SG", 9, 10)
        with self.assertRaises(ValueError):
            w.add("via", 57, "SG", 9, 10)

    def test_importer_uses_the_name_not_a_process_specific_wrapper_address(self):
        from ice44.tools import inspect_sections as check

        class Wrapper:
            def __str__(self):
                return "PANEL_123"

        class FPID:
            def GetLibItemName(self):
                return Wrapper()

        class Footprint:
            def GetFPID(self):
                return FPID()

            def GetValue(self):
                return "PANEL_123"

        self.assertEqual(check.part_name(Footprint()), "PANEL_123")

    def test_registered_sections_bind_all_layer_geometry_and_the_two_native_reads(self):
        from ice44 import reference as ref, ledger

        saved = ledger.read(ref.HERE / "evidence/ki_sections.json")
        self.assertEqual(saved["converter"], ref.digest(ref.HERE / "tools/kicad_sections.py"))
        self.assertEqual(saved["reader"], ref.digest(ref.HERE / "tools/inspect_sections.py"))
        self.assertEqual(saved["release"], "BLOCKED")
        self.assertFalse(saved["signoff"])
        manifest = saved["layout"]
        self.s.validate(manifest)
        for section in self.s.SECTIONS:
            native = saved["native"][section.label]
            self.assertTrue(native["version"].startswith("9.0.9-"))
            self.assertEqual(native["release"], "BLOCKED")
            self.assertFalse(native["signoff"])
            self.assertEqual(native["source"], manifest["sha256"][section.board])
            self.assertEqual(native["notes"], 3)
            for key in ("objects", "fingerprints", "layers", "line_count"):
                self.assertEqual(native[key], manifest["sections"][section.label][key])
        packet = saved["packet"]["entries"]
        self.assertEqual(set(packet), set(manifest["sha256"]) | {"sections.json", "README.md"})
        self.assertEqual(packet["README.md"]["sha256"], ref.digest(ref.HERE / "sections.md"))
        for name, digest in manifest["sha256"].items():
            self.assertEqual(packet[name]["sha256"], digest)
        self.assertEqual(sum(k.get("shifted", 0) for k in manifest["sections"].values()), 79)
