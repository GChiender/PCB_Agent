"""Exercise the public graph with independent failure cases. No board modifications."""
import unittest

from portguard.flow import decide


def split_case():
    bare = dict(pads={"J1.1":4,"J5.2":1}, joined=[],
                reached={"U5.2":["J5.2"],"U5.3":["J1.1"]},
                partial={"U5.2":[],"U5.3":[]}, tracks={"U5.2":["t1"],"U5.3":["t2"]},
                vias={"U5.2":["v1"],"U5.3":["v2"]})
    return dict(net="VBATT",role="supply",rule="star",root=["U5.2","U5.3"],
                pins=["J1.1","J5.2"],expected=["J1.1","J5.2"],
                widths=[.185,.185],ref_max=.2,min_mm=.0889,
                reach=True,complete=True,unknown=[],cuts=[],shared=[],planes=[],faults=[],
                inspection=dict(errors={}, warnings={},stroke_faults={},bored=[],drill_pairs=0,annuli=0,
                                bare=bare,plane_loss={},rail=dict(copper=.10,drill=.26,edge=.52),
                                study=dict(total=15.0,vias=2)))


class Details(unittest.TestCase):
    def test_single_outlet_depends_on_pour(self):
        c = split_case()
        c["inspection"]["bare"]["reached"]["U5.3"]=[]
        c["inspection"]["plane_loss"]={"f26.1":["J1.1"]}
        c["widths"]=[.185,.475]
        result = decide(c)
        self.assertEqual(result["decision"],"BLOCK")
        self.assertEqual(result["route_action"],"REWORK")
        self.assertTrue({"PLANE_ONLY","SINGLE_PLANE_LOSS","RAIL_WIDTH"} <= set(result["reasons"]))
        self.assertIn("no_zones",result["path"])

    def test_partial_pin_and_common_via(self):
        c = split_case()
        b = c["inspection"]["bare"]
        b["reached"]["U5.3"]=[]
        b["partial"]["U5.3"]=["J1.1"]
        b["vias"]["U5.2"]=["v2"]
        result=decide(c)
        self.assertTrue({"PARTIAL_LAND","BRANCH_CONTACT"} <= set(result["reasons"]))

    def test_fixed_drc_separate_from_branch(self):
        c = split_case()
        c["inspection"]["errors"]={"copper_edge_clearance":1}
        result = decide(c)
        self.assertEqual((result["decision"],result["route_action"]),("BLOCK","KEEP"))
        self.assertIn("DRC_ERROR",result["reasons"])
        self.assertFalse(result["production"])

    def test_cannot_relax(self):
        c = split_case()
        c["ref_max"]=.475
        self.assertEqual(decide(c)["decision"],"INVALID")
        c=split_case()
        c["inspection"]["bare"]["pads"]["J1.1"]=1
        self.assertEqual(decide(c)["decision"],"INVALID")
        c=split_case()
        c["inspection"]["rail"]["copper"]=float("nan")
        self.assertEqual(decide(c)["decision"],"INVALID")

    def test_complementary_checks(self):
        c=split_case()
        self.assertEqual(decide(c)["decision"],"REVIEW")
        c["inspection"]["drill_pairs"]=1
        self.assertIn("DRILL_PAIR",decide(c)["reasons"])
        c["inspection"]["rail"]={"copper":.054,"drill":.207,"edge":.48}
        self.assertTrue({"RAIL_HOLE","RAIL_GAP","RAIL_EDGE"} <= set(decide(c)["reasons"]))
        self.assertEqual(decide(c)["route_action"],"REWORK")

    def test_signal_faults_and_warnings(self):
        c=split_case()
        c.update(net="IO_SCK",role="controlled",rule="point",root=["U3.R17"],pins=["J2.11"],
                 expected=["J2.11"],widths=[.1],ref_max=.125)
        c["inspection"].update(bare=None,rail=None,study=dict(total=21.,vias=3,length=19.,
                    outside=.35,reference=13.,stub=1.5),warnings={"via_dangling":1})
        result=decide(c)
        self.assertTrue({"DRC_WARNING","RETURN_GAP","TIMING_DELTA","STUB"} <= set(result["reasons"]))
        self.assertEqual(result["decision"],"REVIEW")
        self.assertEqual(result["route_action"],"OBSERVE")
        c["inspection"]["errors"]={"hole_clearance":1}
        self.assertEqual(decide(c)["decision"],"BLOCK")

    def test_track_erased_by_finished_hole(self):
        c=split_case()
        c["inspection"]["bored"]=["t3"]
        c["widths"].append(.185)
        result=decide(c)
        self.assertEqual(result.get("route_action"),"REWORK")
        self.assertIn("NO_COPPER", result["reasons"])

    def test_power_zone_cannot_fake_a_track(self):
        c=split_case()
        c["inspection"]["bare"]["tracks"]["U5.3"]=[]
        result=decide(c)
        self.assertIn("MISSING_BRANCH", result["reasons"])
        self.assertEqual(result["route_action"],"REWORK")

    def test_rail_track_drc_demands_rework_without_other_clues(self):
        c = split_case()
        c["inspection"]["errors"] = {"solder_mask_bridge":1}
        c["inspection"]["stroke_faults"] = {"solder_mask_bridge":1}
        q = decide(c)
        self.assertEqual(q["route_action"],"REWORK")
        self.assertIn("STROKE_FAULT",q["reasons"])

    def test_no_claim_on_missing_width_or_probe(self):
        for area in ("rail","bare","study"):
            c = split_case()
            c["inspection"][area] = None
            with self.subTest(area=area):
                self.assertNotEqual(decide(c)["route_action"],"KEEP")

    def test_detect_unaccounted_branch(self):
        c = split_case()
        c["widths"].append(.185)
        self.assertNotEqual(decide(c)["route_action"],"KEEP")

    def test_contradictory_or_missing_inspection_cannot_keep(self):
        for key in ("bored","stroke_faults"):
            case = split_case()
            del case["inspection"][key]
            with self.subTest(missing=key):
                verdict = decide(case)
                self.assertEqual((verdict["decision"], verdict["route_action"]), ("INVALID","HOLD"))
        for planes, loss in ((["f26.1"], {}), ([], {"f26.1":["J1.1","J5.2"]})):
            case = split_case()
            case.update(planes=planes)
            case["inspection"].update(plane_loss=loss)
            with self.subTest(planes=planes):
                verdict = decide(case)
                self.assertEqual((verdict["decision"], verdict["route_action"]), ("INVALID","HOLD"))
        case = split_case()
        case["planes"] = ["f26.1"]
        case["inspection"]["plane_loss"] = {"f26.1":["J1.1","J5.2"]}
        self.assertEqual(decide(case)["route_action"], "REWORK")

    def test_duplicated_terminal_or_inventory_is_not_accepted(self):
        for field in ("pins", "expected", "root"):
            c = split_case()
            c[field].append(c[field][0])
            self.assertEqual(decide(c)["route_action"], "HOLD")
        c = split_case()
        c["inspection"]["bare"]["tracks"]["U5.2"].append("t1")
        self.assertEqual(decide(c)["route_action"], "HOLD")
