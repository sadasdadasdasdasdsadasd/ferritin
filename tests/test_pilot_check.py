"""Verify the six pilot locations without using a live model or a holdout PDF."""
from copy import deepcopy
import json
import unittest

from models import ROOT
from pilot_check import audit, extract_sources


class PilotAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project, cls.pages = extract_sources()
        cls.labels = json.loads((ROOT / "docs" / "pilot.json").read_text(encoding="utf-8"))

    def test_development_pdfs(self):
        report = audit(self.project, self.pages, self.labels)
        self.assertEqual(report["processing"]["processed_pages"], 30)
        self.assertEqual(report["processing"]["requests"], 0)
        self.assertEqual(report["processing"]["errors"], [])
        self.assertEqual(report["windows"], 6)
        self.assertEqual(report["windows_in_source"], 6)
        self.assertEqual(report["unique_location_matches"], 6)
        self.assertEqual(report["metadata_matches"], 6)
        self.assertIsNone(report["clinical_correctness"])
        self.assertIn([{"filename": "BSG_2021.pdf", "pages": [1]},
                       {"filename": "BSG_2021.pdf", "pages": [5]}],
                      [g["sources"] for g in report["grouped_sources"]])

    def sample(self):
        # This BSG quote also occurs on a later page, outside the pilot window.
        label = self.labels[0]
        project = deepcopy(self.project)
        cards = [c for c in project["evidence_cards"] if c["quote"] == label["quote"]]
        self.assertGreater(len(cards), 1)
        card = next(c for c in cards if c["page"] == label["page"])
        return project, label, card

    def test_missed_window_cannot_be_rescued_by_another_page(self):
        project, label, card = self.sample()
        project["evidence_cards"].remove(card)
        for thesis in project["recommendations"]:
            if card["id"] in thesis["evidence_ids"]:
                thesis["evidence_ids"].remove(card["id"])
        report = audit(project, self.pages, [label])
        self.assertEqual(report["windows_in_source"], 1)
        self.assertEqual(report["unique_location_matches"], 0)
        self.assertIsNone(report["details"][0]["metadata_match"])

    def test_quote_flag_does_not_replace_source_text(self):
        project, label, card = self.sample()
        self.assertTrue(card["quote_found"])
        report = audit(project, {}, [label])
        self.assertEqual(report["windows_in_source"], 0)
        self.assertEqual(report["unique_location_matches"], 0)

    def test_duplicate_and_longer_citations_need_review(self):
        project, label, card = self.sample()
        project["evidence_cards"].append(dict(card, id="copy"))
        report = audit(project, self.pages, [label])
        self.assertEqual(report["unique_location_matches"], 0)
        self.assertEqual(len(report["details"][0]["exact_candidates"]), 2)
        project["evidence_cards"].pop()
        card["quote"] += " longer"
        report = audit(project, self.pages, [label])
        self.assertEqual(report["unique_location_matches"], 0)
        self.assertEqual(report["details"][0]["overlap_candidates"], [card["id"]])

    def test_repeated_label_is_invalid(self):
        with self.assertRaises(ValueError):
            audit(self.project, self.pages, [*self.labels, self.labels[0]])

    def test_metadata_is_not_semantic_confirmation(self):
        project, label, card = self.sample()
        card["text"] = "Посторонняя фраза."
        report = audit(project, self.pages, [label])
        self.assertEqual(report["metadata_matches"], 1)
        self.assertIsNone(report["clinical_correctness"])
        card["direction"] = "negative"
        report = audit(project, self.pages, [label])
        self.assertEqual(report["unique_location_matches"], 1)
        self.assertEqual(report["metadata_matches"], 0)
        candidates = report["details"][0]["exact_candidates"]
        self.assertEqual(candidates[0]["metadata_mismatches"], ["direction"])
