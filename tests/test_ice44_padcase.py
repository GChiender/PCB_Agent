import unittest
from ice44 import padcase


class NativeJoint(unittest.TestCase):
    def test_losing_a_drc_is_not_sufficient(self):
        clear = "I: \n--- netlist check ---\nI: Congratulations!!\nThe layout is complete and has no shorted nets.\nDRC: 12/12 invalid_text_chars -1/-1\n"
        gap = clear.replace(
            "I: Congratulations!!\nThe layout is complete and has no shorted nets.",
            "I: 2 rat lines remaining",
        )
        self.assertEqual(padcase.check("inside", clear, 0), (0, 0))
        self.assertEqual(padcase.check("open", gap, 2), (2, 0))
        for case, text, count in [
            ("inside", clear, 1),
            ("open", clear, 0),
            ("inside", gap, 2),
            ("unmodified", clear, 0),
            ("inside", clear + "W: warning\n", 0),
            ("inside", clear + "1: polygon: error\n", 0),
            ("inside", clear[:-18], 0),
        ]:
            with self.assertRaises(ValueError):
                padcase.check(case, text, count)
