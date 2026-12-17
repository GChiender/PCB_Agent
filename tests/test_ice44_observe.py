import unittest
from ice44 import observe


class EditorTelemetry(unittest.TestCase):
    def test_separate_observer_modes_repeat_rejected(self):
        d = '\t\t\tprintf("%ld: %s: %s\\n", v->uid, v->type, v->title);'
        n = "\t\tdrawn += pcb_net_map_subnets(&sctx, acc, &subnets);"
        self.assertIn("S44_OBJECTS", observe.insert(d, "objects"))
        self.assertEqual(observe.insert(d, "objects").count(d), 1)
        self.assertIn("S44_END", observe.insert(n, "progress"))
        for bad in [d + d, "", observe.insert(d, "objects")]:
            with self.assertRaises(ValueError):
                observe.insert(bad, "objects")

    def test_report_uid_and_group_distinct(self):
        text = """S44_OBJECTS 1 0:289/37 1:963
1: broken net: insufficient overlap
within (1.0, 2.0, 3.0, 4.0) mil
description

S44_OBJECTS 2 0:843
2: thin copper: too thin
within (0, 0, 5, 6) mil
description

"""
        self.assertEqual(
            observe.groups(text), [(1, "broken net", ((37,), (963,))), (2, "thin copper", ((843,), ()))]
        )
        for bad in [
            text.replace(" 1:963", " 2:963"),
            text.replace("OBJECTS 2", "OBJECTS 3"),
            text.replace(" 0:843", ""),
            text.replace("0:289/37", "0:0"),
            text.replace("S44_OBJECTS 1", "S44_OTHER 1"),
        ]:
            with self.assertRaises(ValueError):
                observe.groups(bad)
