import argparse
import logging
import re
import sys
from pathlib import Path

import pandas as pd

import python.ardac.etl.fields as fields
import python.ardac.etl.utilities as utilities
import _constants

SUBJECT_ID = "External Subject ID"
UNASSIGNED_LAB_ID = "lab_0"

logger = logging.getLogger(__name__)


def _generate_follow_up_id(
    barcode: str, subject_id: str, case_submitter_id: str | None, cohort: str
) -> str | None:
    barcode_decomposition = fields.decompose_specimen_barcode(barcode)
    
    if not barcode_decomposition.valid:
        return None
    
    if not isinstance(case_submitter_id, str):
        return None

    match = re.search(fields._case_submitter_id_pattern, case_submitter_id)
    
    if match:
        case_study_type = match.group(2)
    else:
        return None
    
    if cohort == fields.STUDY_TYPE_OBSERVATIONAL and case_study_type == fields.STUDY_TYPE_OBSERVATIONAL and barcode_decomposition.study_identifier == fields.STUDY_IDENTIFIER_OBSERVATIONAL:
        # Strip off the 'W' and return the string containing the total number of study days
        return f"{subject_id}_{fields.STUDY_TYPE_OBSERVATIONAL}_{int(barcode_decomposition.study_day_or_week[1:]) * 7}"
    elif cohort == fields.STUDY_TYPE_CLINICAL and case_study_type == fields.STUDY_TYPE_CLINICAL and barcode_decomposition.study_identifier == fields.STUDY_IDENTIFIER_CLINICAL:
        # Convert the number of study days
        return f"{subject_id}_{fields.STUDY_TYPE_CLINICAL}_{int(barcode_decomposition.study_day_or_week)}"

    return None


def _generate_specimen_type(
    barcode: str
) -> str | None:
    specimen_type = None
    barcode_decomposition = fields.decompose_specimen_barcode(barcode)
    
    if not barcode_decomposition.valid:
        return None

    specimen_type = fields.biospecimen_type_code_mapping.get(barcode_decomposition.specimen_type)
    return specimen_type


def generate_aliquot_node(
    biospecimen_catalog_path: Path, case_path: Path, cohort: str
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Generate an aliquot node file and quality control files given
    a biobank biospecimen catalog and an ARDaC case node file.
    New Aliquot nodes are generated only for biospecimens which
    match active cases already in ARDaC, and for biospecimens
    which have not already had an Aliquot node created for them.
    
    Parameters
    ----------
    biospecimen_catalog_path : Path
        The path to the biospecimen Excel spreadsheet from the
        biobank
    case_path : Path
        The path to the current cases in the given ARDaC study
    cohort : str
        The string indicating the cohort for the provided cases

    Returns
    -------
    A tuple of four dataframes: the new aliquots matching existing
        cases; the existing cases with bad submitter IDs; new biospecimens,
        collected for existing cases, that have invalid specimen barcodes;
        new biospecimens for which a proper follow up ID could not be
        generated to link a new Aliquot to.
    
    """
    if cohort not in {"observational", "clinical"}:
        raise ValueError(f"Unsupported cohort: {cohort}")

    logger.info("Reading biospecimen catalog: %s", biospecimen_catalog_path.as_posix())
    catalog = pd.read_excel(biospecimen_catalog_path.as_posix(), dtype=str)
    logger.info("Done reading biospecimen catalog")

    if not SUBJECT_ID in catalog.columns:
        logger.info("Cannot find the subject ID column '%s' in the provided biospecimen catalog", SUBJECT_ID)
        raise KeyError(f"Required column {SUBJECT_ID} is missing from the biospecimen catalog")

    logger.info("Reading %s case file: %s", cohort, case_path.as_posix())
    cases = pd.read_csv(case_path.as_posix(), sep="\t", dtype=str)
    logger.info("Done reading case file")

    # Assemble the provided cases as a new dataframe by extracting the subject ID from the
    # case submitter ID, and renaming the submitter ID as case_submitter_id
    subject_map = pd.DataFrame(
        {
            SUBJECT_ID: fields.extract_subject_id_column_from_case_submitter_ids(cases["*submitter_id"]),
            "case_submitter_id": cases["*submitter_id"],
        }
    )

    # Get the case submitter IDs where the External Subject ID is None
    bad_case_submitter_ids = subject_map.loc[
        subject_map[SUBJECT_ID].isna(),
        "case_submitter_id"
    ]
    qc_bad_case_submitter_ids = cases.loc[
        cases["*submitter_id"].isin(bad_case_submitter_ids)
    ]
    # Drop the rows of the subject map where the External Subject is not None
    subject_map = subject_map[subject_map[SUBJECT_ID].notna()]

    merged = catalog.merge(subject_map, "inner", SUBJECT_ID)
    merged["*follow_ups.submitter_id"] = merged.apply(
        lambda row: _generate_follow_up_id(
            row[fields.BIOSPECIMEN_CATALOG_BARCODE], row[SUBJECT_ID], row.get("case_submitter_id"), cohort
        ),
        axis=1,
    )

    # Get all barcodes in 'merged' that have invalid barcodes, and create a QC dataframe for them
    qc_bad_barcodes = merged[~merged[fields.BIOSPECIMEN_CATALOG_BARCODE].apply(lambda barcode: fields.decompose_specimen_barcode(barcode).valid)]
    qc_bad_follow_up_submitter_ids = merged[merged["*follow_ups.submitter_id"].isna()]

    aliquots = pd.DataFrame(
        {
            "*type": "aliquot",
            "project_id": "ARDaC-AlcHepNet",
            "*submitter_id": merged[fields.BIOSPECIMEN_CATALOG_BARCODE],
            "*follow_ups.submitter_id": merged["*follow_ups.submitter_id"],
            "labs.submitter_id": UNASSIGNED_LAB_ID,
            "aliquot_amount": pd.NA,
            "aliquot_collection_unit": pd.NA,
            "container_type": pd.NA,
            "specimen_type": merged[fields.BIOSPECIMEN_CATALOG_BARCODE].apply(
                lambda row: _generate_specimen_type(
                    row[fields.BIOSPECIMEN_CATALOG_BARCODE]),
                axis=1
            ),
        }
    )

    new_aliquots = aliquots.loc[aliquots["*follow_ups.submitter_id"].notna()]

    return new_aliquots, qc_bad_case_submitter_ids, qc_bad_barcodes, qc_bad_follow_up_submitter_ids


def main(command_arguments: argparse.Namespace) -> int:
    catalog_path = Path(command_arguments.biospecimenCatalogFile)
    case_path = Path(command_arguments.caseFile)
    node_output_path = Path(command_arguments.nodeOutputPath)

    if not catalog_path.is_file():
        raise FileNotFoundError(f"Cannot find biospecimen catalog: {catalog_path}")
    if not case_path.is_file():
        raise FileNotFoundError(f"Cannot find case TSV file: {case_path}")
    if not node_output_path.is_dir():
        raise FileNotFoundError(f"Cannot find node output directory: {node_output_path}")

    new_aliquots, qc_bad_case_submitter_ids, qc_bad_barcodes, qc_bad_follow_up_submitter_ids = generate_aliquot_node(
        catalog_path, case_path, command_arguments.subjects_type)
    aliquot_output_path = utilities.build_output_file_path(
        node_output_path, 'aliquot_obs', False, command_arguments.subjects_type)
    qc_bad_case_submitter_ids_path = utilities.build_output_file_path(
        node_output_path, 'bad_case_submitter_ids', True, command_arguments.subjects_type)
    qc_bad_barcodes_path = utilities.build_output_file_path(
        node_output_path, 'bad_biospecimen_catalog_barcodes', True, command_arguments.subjects_type)
    qc_bad_follow_up_submitter_ids_path = utilities.build_output_file_path(
        node_output_path, 'bad_follow_up_barcodes', True, command_arguments.subjects_type)

    new_aliquots.to_csv(aliquot_output_path, sep="\t", index=False)
    logger.info("Aliquot nodes saved to: %s", aliquot_output_path)
    qc_bad_case_submitter_ids.to_csv(qc_bad_case_submitter_ids_path, sep="\t", index=False)
    logger.info("Case nodes with malformed submitter ids saved to: %s", qc_bad_case_submitter_ids_path)
    qc_bad_barcodes.to_csv(qc_bad_barcodes_path, sep="\t", index=False)
    logger.info("Joined cases and catalog biospecimens with malformed specimen barcodes: %s", qc_bad_barcodes_path)
    qc_bad_follow_up_submitter_ids.to_csv(qc_bad_follow_up_submitter_ids_path, sep="\t", index=False)
    logger.info("Joined cases and catalog biospecimens with failed follow-up submitter IDs: %s", qc_bad_follow_up_submitter_ids_path)

    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generate ARDaC aliquot nodes from a biospecimen catalog and case TSV."
    )
    valid_log_level_names = logging.getLevelNamesMapping()
    valid_log_level_names.pop("NOTSET")
    parser.add_argument(
        "--version",
        action="version",
        version=f"DCC_VERSION={_constants.DCC_RELEASE_STRING},MAPPING_VERSION={_constants.MAPPING_VERSION_STRING}",
    )
    parser.add_argument("--dcc_version", action="version", version=_constants.DCC_RELEASE_STRING)
    parser.add_argument("--mapping_version", action="version", version=_constants.MAPPING_VERSION_STRING)
    parser.add_argument(
        "--log_level",
        dest="logLevel",
        default="INFO",
        choices=list(valid_log_level_names.keys()),
    )
    parser.add_argument(
        "--biospecimen_catalog_file",
        dest="biospecimenCatalogFile",
        required=True,
        help="Path to the biospecimen catalog Excel file",
    )
    parser.add_argument(
        "--case_file",
        dest="caseFile",
        required=True,
        help="Path to the ARDaC case node TSV file",
    )
    parser.add_argument(
        "--subjects_type",
        required=True,
        choices=["observational", "clinical"],
        help="Value indicating if the input subject data is from clinical trial subjects or observational study subjects",
    )
    parser.add_argument("--node_output_path", dest="nodeOutputPath", required=True)
    parsed_args = parser.parse_args()

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(parsed_args.logLevel)
    console_handler.setFormatter(
        logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    )
    logging.basicConfig(level=parsed_args.logLevel, handlers=[console_handler])
    logger.setLevel(parsed_args.logLevel)

    status = 3
    try:
        status = main(parsed_args)
    except FileNotFoundError as error:
        logger.critical("Input file or directory not found: %s", error)
    except ValueError as error:
        logger.critical("Command line argument or parameter had a bad value: %s", error)
    except Exception:
        logger.critical("Caught an exception", exc_info=True)
    raise SystemExit(status)
