import unittest
from importlib.util import find_spec
from ice44 import later, maplink


class Revision(unittest.TestCase):
    def test_only_recognized_ancestry(self):
        text = """ha:Cu28_L28_SIG11 { lid=27; group=54; li:objects {
ha:line.132695 { x1=102.068122mm; y1=203.918566mm; x2=102.068122mm; y2=204.54366mm; thickness=0.1143mm; ha:attributes { s44_net=TH6_IPROC_G_MDC_7; s44_source=BALANCE10; } }
"""
        self.assertEqual(
            maplink.copper(text.splitlines(), experiment=True, revision=10)[2], {"BALANCE10": 1}
        )
        for v in [7, 8, 9]:
            with self.assertRaises(ValueError):
                maplink.copper(text.splitlines(), experiment=True, revision=v)
        for bad in (
            text.replace("0.1143", "0.12"),
            text.replace("Cu28", "Cu24"),
            text.replace("MDC", "SPI"),
            text.replace("132695", "50"),
        ):
            with self.assertRaises(ValueError):
                maplink.copper(bad.splitlines(), experiment=True, revision=11)

    @unittest.skipUnless(find_spec("shapely"), "layer graphics")
    def test_lossless_filter_by_original_slot(self):
        import shapely as sh
        from ice44 import atlas

        a = sh.box(0.0, 0.0, 1.0, 1.0)
        group = dict(atlas.pack([(1, a), (0, sh.box(2, 2, 2.1, 2.1))]), owners=["P", "SG"])
        later.trim(
            group, [("A1", "P"), ("A2", "SG")], {"A2": {"vertices": 4, "bounds": [2, 2, 2.1, 2.1]}}
        )
        self.assertEqual(group["owners"], ["P"])
        self.assertEqual(group["count"], 1)
        self.assertTrue(atlas.decode(group)[0][1].equals(a))
        with self.assertRaises(ValueError):
            later.trim(group, [("A1", "SG")], {})

    def test_networks_previously_expressed_only_as_copper_fills(self):
        before = {"A"}
        after = {"A", "XP1R8V_PCIE_MUX", "XP3R3V_SMB_BST_R"}
        self.assertTrue(later.cover(before, after, 11))
        for prior, seen, version in [
            (before, after, 10),
            (before, before, 11),
            (before, after | {"C"}, 11),
            (before | {"Z"}, after, 11),
        ]:
            with self.assertRaises(ValueError):
                later.cover(prior, seen, version)
