from argparse import Namespace
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from aliquot_node_mapper import generate_aliquot_node, main


class AliquotNodeMapperTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _write_inputs(self, event_label, case_submitter_id, specimen_type="CPT plasma"):
        catalog_path = self.root / "catalog.xlsx"
        case_path = self.root / "case.tsv"
        pd.DataFrame(
            [
                {
                    "External Subject ID": "123",
                    "Event Label": event_label,
                    "Specimen Label": "specimen-1",
                    "Visit Site": "lab_1",
                    "Type": specimen_type,
                }
            ]
        ).to_excel(catalog_path, index=False)
        pd.DataFrame({"*submitter_id": [case_submitter_id]}).to_csv(
            case_path, sep="\t", index=False
        )
        return catalog_path, case_path

    def test_observational_week_event_is_mapped_and_specimen_type_standardized(self):
        catalog_path, case_path = self._write_inputs(
            "Week 4", "123_obs", "CPT plasma"
        )

        valid, qc = generate_aliquot_node(catalog_path, case_path, "observational")

        self.assertEqual(valid.iloc[0]["*follow_ups.submitter_id"], "123_obs_28")
        self.assertEqual(valid.iloc[0]["specimen_type"], "CPT Plasma")
        self.assertTrue(qc.empty)

    def test_wrong_event_kind_goes_to_qc(self):
        catalog_path, case_path = self._write_inputs("Day 14", "123_clinical")

        valid, qc = generate_aliquot_node(catalog_path, case_path, "observational")

        self.assertTrue(valid.empty)
        self.assertEqual(qc.iloc[0]["*submitter_id"], "specimen-1")

    def test_clinical_day_event_is_mapped(self):
        catalog_path, case_path = self._write_inputs("Day 14", "123_clinical")

        valid, qc = generate_aliquot_node(catalog_path, case_path, "clinical")

        self.assertEqual(valid.iloc[0]["*follow_ups.submitter_id"], "123_clinical_14")
        self.assertTrue(qc.empty)

    def test_main_writes_cohort_specific_node_and_qc_files(self):
        catalog_path, case_path = self._write_inputs("Week 4", "123_obs")
        arguments = Namespace(
            biospecimenCatalogFile=catalog_path,
            caseFile=case_path,
            cohort="observational",
            nodeOutputPath=self.root,
        )

        self.assertEqual(main(arguments), 0)
        output_path = self.root / "aliquot_obs_DCC_data_release_v2-0-5_inventory.tsv"
        qc_path = self.root / "aliquot_qc_obs_DCC_data_release_v2-0-5_inventory.tsv"
        self.assertTrue(output_path.is_file())
        self.assertTrue(qc_path.is_file())
        self.assertEqual(
            pd.read_csv(output_path, sep="\t").iloc[0]["*follow_ups.submitter_id"],
            "123_obs_28",
        )


if __name__ == "__main__":
    unittest.main()
