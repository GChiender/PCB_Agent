from copy import deepcopy
from unittest import TestCase

from ice44 import grading


class RecallEvidence(TestCase):
    def test_scores_keep_the_weaker_result_and_decline_engineering_approval(self):
        result = grading.audit()
        self.assertEqual(result["coverage"], {"local_e5": [11, 16, 24], "public_fts": [12, 17, 24]})
        self.assertEqual((result["references"], result["blind_overlap"]), (291, 0))
        self.assertEqual(result["status"], "LOOKUP_ONLY")

    def test_rank_recomputed_from_actual_hits(self):
        source = {
            "cases": [{"target": "ICE06", "hits": ["ICE05", "ICE06"], "rank": 2}],
            "top1": 0,
            "top3": 1,
            "total": 1,
        }
        self.assertEqual(grading.score(source, ["ICE06"]), [0, 1, 1])
        for change in ({"top1": 1}, {"top3": 0}, {"total": 2}):
            with self.assertRaises(ValueError):
                grading.score(dict(source, **change), ["ICE06"])
        for change in [
            {"hits": ["ICE06", "ICE06"]},
            {"target": "ICE07"},
            {"rank": 1},
            {"hits": ["ICE05"]},
        ]:
            data = deepcopy(source)
            data["cases"][0].update(change)
            with self.assertRaises(ValueError):
                grading.score(data, ["ICE06"])

    def test_edited_note_leak_or_substituted_quiz_is_not_current_evidence(self):
        reports = grading.load()
        for key, field, bad in [
            ("coverage", "questions", "wrong"),
            ("retrieval", "notes", "stale"),
            ("sections", "cards", "another index"),
            ("rag", "blind", dict(reports["rag"]["blind"], ice_cards=1)),
            ("phrasing", "questions", reports["coverage"]["questions"]),
        ]:
            with self.subTest(key=key, field=field):
                altered = deepcopy(reports)
                altered[key][field] = bad
                with self.assertRaises(ValueError):
                    grading.verify(altered)
        other = deepcopy(reports)
        other["sections"]["ice44"]["cases"][0]["hits"][-1] = "USB01"
        with self.assertRaises(ValueError):
            grading.verify(other)
