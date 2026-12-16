import argparse
import logging
import re
import sys
from pathlib import Path

import pandas as pd

import fields
import utilities
import _constants

SUBJECT_ID = "External Subject ID"
UNASSIGNED_LAB_ID = "lab_0"

logger = logging.getLogger(__name__)


def _generate_follow_up_id(
    barcode: str, subject_id: str, case_submitter_id: str | None, study_type: str
) -> str | None:
    """
    This function generates a follow-up ID for an Aliquot to reference.
    It constructs the follow-up ID from: the external subject ID in the
    biospecimen barcode; the number of days to the follow-up visit, which
    is also extracted from the barcode; and the study type (observational
    or clinical).

    Parameters
    ----------
    barcode : str
        The biospecimen barcode from the biospecimen catalog
    subject_id : str
        The ID of the study subject as extracted from the barcode
    case_submitter_id : str | None
        The submitter ID's from the ARDaC case nodes which have the same
        external subject ID as the biospecimen catalog barcodes.  This
        parameter is used to perform a check to make sure the 'subject_id'
        parameter is identical to the subject ID in the submitter ID of the
        cases
    study_type : str
        The expected study type of the biospecimens in the catalog and the
        existing aliquots in ARDaC

    Returns
    -------
    The follow-up ID of the follow-up visit, which generated the biospecimen,
    that the aliquot will reference
    """
    barcode_decomposition = fields.decompose_specimen_barcode(barcode)

    # Check that the biospecimen barcode is valid
    if not barcode_decomposition.valid:
        return None

    # Check that the case submitter ID is a string.
    # This is a validation and it should not fail in practice,
    # because the barcode should have been joined with a
    # specific case already.
    if not isinstance(case_submitter_id, str):
        return None

    # This is an extension of the previous check, but for when the
    # case submitter ID is a string.
    match = re.search(fields._case_submitter_id_pattern, case_submitter_id)
    
    if match:
        case_study_type = match.group(2)
    else:
        return None

    # The target study type, case study type, and barcode study type should all be the same
    if study_type == fields.STUDY_TYPE_OBSERVATIONAL and case_study_type == fields.STUDY_TYPE_OBSERVATIONAL and barcode_decomposition.study_identifier == fields.STUDY_IDENTIFIER_OBSERVATIONAL:
        # Observational study follow-ups are indicated in weeks, strip off
        # the 'W' and return the string containing the total number of study days
        num_days = int(barcode_decomposition.study_day_or_week[1:]) * 7
        days_str = str(num_days)
        return f"{subject_id}_{fields.STUDY_TYPE_OBSERVATIONAL}_{days_str}"
    elif study_type == fields.STUDY_TYPE_CLINICAL and case_study_type == fields.STUDY_TYPE_CLINICAL and barcode_decomposition.study_identifier == fields.STUDY_IDENTIFIER_CLINICAL:
        # Clinical study follow-ups are given in days, get the number of study days
        days_str = str(int(barcode_decomposition.study_day_or_week))
        return f"{subject_id}_{fields.STUDY_TYPE_CLINICAL}_{days_str}"

    return None


def _generate_specimen_type(
    barcode: str
) -> str | None:
    """
    This function maps the two-character specimen codes from a
    biospecimen barcode to the full text of the ARDaC specimen type.
    None is returned if the mapping fails or if the barcode
    was invalid.

    Parameters
    ----------
    barcode : str
        The biospecimen barcode from which the specimen
        type code will be extracted

    Returns
    -------
    The full text of the specimen type conforming to the
    ARDaC specimen type enumerated values
    """
    specimen_type = None
    barcode_decomposition = fields.decompose_specimen_barcode(barcode)
    
    if not barcode_decomposition.valid:
        return None

    specimen_type = fields.biospecimen_type_code_mapping.get(barcode_decomposition.specimen_type)
    return specimen_type


def generate_aliquot_node(
    biospecimen_catalog_path: Path, aliquot_path: Path, case_path: Path, follow_up_path: Path,
    collection_protocol: str, study_type: str
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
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
    aliquot_path : Path
        The path to the current aliquots in ARDaC
    case_path : Path
        The path to the current cases in the given ARDaC study
    follow_up_path : Path
        The path to the current follow-ups in the given ARDaC
        study
    collection_protocol : str
        The collection protocol under which the relevant biospecimens
        were collected.  Only biospecimens collected under this
        protocol will be considered.
    study_type : str
        The string indicating the study type for the provided cases

    Returns
    -------
    A tuple of five dataframes: the new aliquots matching existing
        cases; the existing cases with bad submitter IDs; new biospecimens,
        collected for existing cases, that have invalid specimen barcodes;
        new biospecimens for which a proper follow up ID could not be
        generated to link a new Aliquot to; new Aliquot records that
        reference non-existant Follow-up nodes; new Aliquot records that
        have mismatched study types
    """
    logger.info("Reading biospecimen catalog: %s", biospecimen_catalog_path.as_posix())
    catalog = pd.read_excel(biospecimen_catalog_path.as_posix(), dtype=str)
    catalog = catalog[catalog["Collection Protocol"] == collection_protocol]
    logger.info("Done reading biospecimen catalog")
    logger.info("Extracted biospecimens for collection protocol %s", collection_protocol)

    if not SUBJECT_ID in catalog.columns:
        logger.info("Cannot find the subject ID column '%s' in the provided biospecimen catalog", SUBJECT_ID)
        raise KeyError(f"Required column {SUBJECT_ID} is missing from the biospecimen catalog")

    if catalog.empty:
        logger.info("No biospecimens were found in the ")

    logger.info("Reading %s aliquot file: %s", study_type, aliquot_path)
    aliquots = pd.read_csv(aliquot_path, sep="\t", dtype=str)
    logger.info("Done reading aliquot file")

    logger.info("Reading %s case file: %s", study_type, case_path)
    cases = pd.read_csv(case_path, sep="\t", dtype=str)
    logger.info("Done reading case file")

    logger.info("Reading %s follow-up file: %s", study_type, follow_up_path)
    follow_ups = pd.read_csv(follow_up_path, sep="\t", dtype=str)
    logger.info("Done reading follow-up file")

    # Remove biospecimens from the catalog which are already in ARDaC
    catalog = catalog[~catalog[fields.BIOSPECIMEN_CATALOG_BARCODE].isin(aliquots["submitter_id"])]

    # Assemble the provided cases as a new dataframe by extracting the subject ID from the
    # case submitter ID, and renaming the submitter ID as case_submitter_id
    subject_map = pd.DataFrame(
        {
            SUBJECT_ID: fields.extract_subject_id_column_from_case_submitter_ids(cases["submitter_id"]),
            "case_submitter_id": cases["submitter_id"],
        }
    )

    #print(subject_map)

    # Get the case submitter IDs where the External Subject ID is None
    bad_case_submitter_ids = subject_map.loc[
        subject_map[SUBJECT_ID].isna(),
        "case_submitter_id"
    ]
    qc_malformed_case_submitter_ids = cases.loc[
        cases["submitter_id"].isin(bad_case_submitter_ids)
    ]

    if not qc_malformed_case_submitter_ids.empty:
        logger.warning(
            "There were %d ARDaC Case nodes with malformed submitter IDs",
            qc_malformed_case_submitter_ids.size
        )

    # Drop the rows of the subject map where the External Subject is not None
    subject_map = subject_map[subject_map[SUBJECT_ID].notna()]
    #print('subject_map after removing NA subject IDs')
    #print(subject_map)
    merged = catalog.merge(subject_map, "inner", SUBJECT_ID)
    #print('Creating merged')
    #print(merged.to_string())

    if merged.empty:
        logger.warning("No active ARDaC case subject IDs matched biospecimens in the catalog file")
        merged = pd.DataFrame()

    merged["follow_ups.submitter_id"] = merged.apply(
        lambda row: _generate_follow_up_id(
            row[fields.BIOSPECIMEN_CATALOG_BARCODE], row[SUBJECT_ID], row["case_submitter_id"], study_type
        ),
        axis=1,
    )
    #print(f'Number of non-NA follow_ups.submitter_id in merged: {merged["follow_ups.submitter_id"].notna().sum()}')

    # Get all barcodes in 'merged' that have invalid barcodes, and create a QC dataframe for them
    qc_malformed_barcodes = merged.loc[~merged[fields.BIOSPECIMEN_CATALOG_BARCODE].apply(
            lambda barcode: fields.decompose_specimen_barcode(barcode).valid
        )
    ]
    qc_malformed_follow_up_submitter_ids = merged.loc[merged["follow_ups.submitter_id"].isna()]

    aliquots = pd.DataFrame(
        {
            "*type": "aliquot",
            "project_id": "ARDaC-AlcHepNet",
            "*submitter_id": merged[fields.BIOSPECIMEN_CATALOG_BARCODE],
            "*follow_ups.submitter_id": merged["follow_ups.submitter_id"],
            "labs.submitter_id": UNASSIGNED_LAB_ID,
            "aliquot_amount": pd.NA,
            "aliquot_collection_unit": pd.NA,
            "container_type": pd.NA,
            "specimen_type": merged[fields.BIOSPECIMEN_CATALOG_BARCODE].apply(
                lambda barcode: _generate_specimen_type(barcode)
            )
        }
    )

    #print('aliquots')
    #print(aliquots)

    # Get the Aliquot nodes with non-None Follow-up IDs
    new_aliquots = aliquots.loc[aliquots["*follow_ups.submitter_id"].notna()]
    #print('new_aliquots')
    #print(new_aliquots)
    if new_aliquots.empty:
        raise Exception('new_aliquots is empty')
    # Get the Follow-up IDs column from the Aliquots
    aliquot_follow_up_ids = new_aliquots["*follow_ups.submitter_id"]
    # Get the Aliquot follow-up IDs that match existing Follow-up nodes
    registered_aliquot_follow_up_ids = aliquot_follow_up_ids.isin(follow_ups["submitter_id"])
    #logger.info('registered_aliquot_follow_up_ids size: %s', registered_aliquot_follow_up_ids.size)
    # Get the Aliquot nodes with Follow-up IDs that do not match any known Follow-up in ARDaC
    qc_aliquots_with_unknown_follow_up_ids = new_aliquots.loc[
        ~registered_aliquot_follow_up_ids]
    # Remove the Aliquot nodes that have no existing Follow-up node
    new_aliquots = new_aliquots.loc[registered_aliquot_follow_up_ids]
    # Join the Aliquot nodes with their Follow-up nodes, then join with the
    # Case nodes
    #print('new_aliquots')
    #print(new_aliquots.to_string())
    new_aliquots_with_follow_ups = new_aliquots[["*submitter_id", "*follow_ups.submitter_id"]].merge(
        follow_ups[["submitter_id", "cases.submitter_id"]],
        left_on = "*follow_ups.submitter_id",
        right_on = "submitter_id",
        how = "inner"
    ).drop(columns=["*follow_ups.submitter_id", "submitter_id"])

    new_aliquots_with_study_types = new_aliquots_with_follow_ups.merge(
        cases[["submitter_id", "studies.submitter_id"]],
        left_on = "cases.submitter_id",
        right_on = "submitter_id",
        how = "inner"
    ).drop(columns=["cases.submitter_id", "submitter_id"])
    #print('new_aliquots_with_study_types')
    #print(new_aliquots_with_study_types.to_string())
    # Check that the study code in *submitter_id is consistent with the
    # study type given by studies.submitter_id.  If the sixth character of
    # *submitter_id is fields.STUDY_IDENTIFIER_OBSERVATIONAL, then the
    # studies.submitter_id should be fields.STUDY_TYPE_OBSERVATIONAL.  If
    # the sixth character of *submitter_id is fields.STUDY_IDENTIFIER_CLINICAL,
    # then the studies.submitter_id should be fields.STUDY_TYPE_CLINICAL.
    barcodes_with_mismatched_study_types = new_aliquots_with_study_types.loc[
        (new_aliquots_with_study_types["*submitter_id"].str[5] == fields.STUDY_IDENTIFIER_OBSERVATIONAL) &
        (new_aliquots_with_study_types["studies.submitter_id"] != fields.STUDY_TYPE_OBSERVATIONAL) |
        (new_aliquots_with_study_types["*submitter_id"].str[5] == fields.STUDY_IDENTIFIER_CLINICAL) &
        (new_aliquots_with_study_types["studies.submitter_id"] != fields.STUDY_TYPE_CLINICAL),
        "*submitter_id"
    ]

    aliquots_with_mismatched_study_types = new_aliquots["*submitter_id"].isin(barcodes_with_mismatched_study_types)

    qc_aliquots_with_mismatched_study_types = new_aliquots.loc[
        aliquots_with_mismatched_study_types
    ]

    new_aliquots = new_aliquots.loc[
        ~aliquots_with_mismatched_study_types
    ]

    return new_aliquots, qc_malformed_case_submitter_ids, qc_malformed_barcodes, qc_malformed_follow_up_submitter_ids, qc_aliquots_with_unknown_follow_up_ids, qc_aliquots_with_mismatched_study_types


def main(command_arguments: argparse.Namespace) -> int:
    catalog_path = Path(command_arguments.biospecimen_catalog_file)
    aliquot_path = Path(command_arguments.aliquot_file)
    case_path = Path(command_arguments.case_file)
    follow_up_path = Path(command_arguments.follow_up_file)
    node_output_path = Path(command_arguments.node_output_path)

    if not aliquot_path.is_file():
        raise FileNotFoundError(f"Cannot find ARDaC aliquot file: {aliquot_path}")
    if not catalog_path.is_file():
        raise FileNotFoundError(f"Cannot find biospecimen catalog: {catalog_path}")
    if not case_path.is_file():
        raise FileNotFoundError(f"Cannot find ARDaC case TSV file: {case_path}")
    if not follow_up_path.is_file():
        raise FileNotFoundError(f"Cannot find ARDaC follow-up TSV file: {follow_up_path}")
    if not node_output_path.is_dir():
        raise FileNotFoundError(f"Cannot find node output directory: {node_output_path}")

    new_aliquots, qc_malformed_case_submitter_ids, qc_malformed_barcodes, qc_malformed_follow_up_submitter_ids, qc_aliquots_with_unknown_follow_up_ids, qc_aliquots_with_mismatched_study_types = generate_aliquot_node(
        catalog_path, aliquot_path, case_path, follow_up_path, command_arguments.collection_protocol, command_arguments.subjects_type)
    aliquot_output_path = utilities.build_output_file_path(
        node_output_path, f'aliquot', False, command_arguments.subjects_type)
    qc_malformed_case_submitter_ids_path = utilities.build_output_file_path(
        node_output_path, 'malformed_case_submitter_ids', True, command_arguments.subjects_type)
    qc_malformed_barcodes_path = utilities.build_output_file_path(
        node_output_path, 'malformed_biospecimen_catalog_barcodes', True, command_arguments.subjects_type)
    qc_malformed_follow_up_submitter_ids_path = utilities.build_output_file_path(
        node_output_path, 'malformed_follow_up_barcodes', True, command_arguments.subjects_type)
    qc_aliquots_with_unknown_follow_up_ids_path = utilities.build_output_file_path(
        node_output_path, 'aliquots_with_unknown_follow_up_ids', True, command_arguments.subjects_type)
    qc_aliquots_with_mismatched_study_types_path = utilities.build_output_file_path(
        node_output_path, 'aliquots_with_mismatched_study_types', True, command_arguments.subjects_type)

    new_aliquots.to_csv(aliquot_output_path, sep="\t", index=False)
    logger.info("Aliquot nodes saved to: %s", aliquot_output_path)
    qc_malformed_case_submitter_ids.to_csv(qc_malformed_case_submitter_ids_path, sep="\t", index=False)
    logger.info("Case nodes with malformed submitter ids saved to: %s", qc_malformed_case_submitter_ids_path)
    qc_malformed_barcodes.to_csv(qc_malformed_barcodes_path, sep="\t", index=False)
    logger.info("Joined cases and catalog biospecimens with malformed specimen barcodes: %s", qc_malformed_barcodes_path)
    qc_malformed_follow_up_submitter_ids.to_csv(qc_malformed_follow_up_submitter_ids_path, sep="\t", index=False)
    logger.info("Joined cases and catalog biospecimens with failed follow-up submitter IDs: %s", qc_malformed_follow_up_submitter_ids_path)
    qc_aliquots_with_unknown_follow_up_ids.to_csv(qc_aliquots_with_unknown_follow_up_ids_path, sep="\t", index=False)
    logger.info("Aliquots with unknown follow-up IDs: %s", qc_aliquots_with_unknown_follow_up_ids_path)
    qc_aliquots_with_mismatched_study_types.to_csv(qc_aliquots_with_mismatched_study_types_path, sep="\t", index=False)
    logger.info("Aliquots with mismatched study identifiers: %s", qc_aliquots_with_mismatched_study_types_path)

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
        dest="log_level",
        default="INFO",
        choices=list(valid_log_level_names.keys()),
    )
    parser.add_argument(
        "--biospecimen_catalog_file",
        dest="biospecimen_catalog_file",
        required=True,
        help="Path to the biospecimen catalog Excel file",
    )
    parser.add_argument(
        "--collection_protocol",
        dest="collection_protocol",
        required=True,
        help="The collection protocol indicating the project the biospecimens were collected under"
    )
    parser.add_argument(
            "--aliquot_file",
            dest="aliquot_file",
            required=True,
            help="Path to the ARDaC aliquot node TSV file",
        )
    parser.add_argument(
        "--case_file",
        dest="case_file",
        required=True,
        help="Path to the ARDaC case node TSV file",
    )
    parser.add_argument(
        "--follow_up_file",
        dest="follow_up_file",
        required=True,
        help="Path to the ARDaC follow-up TSV file"
    )
    parser.add_argument(
        "--subjects_type",
        dest="subjects_type",
        required=True,
        choices=[fields.STUDY_TYPE_OBSERVATIONAL, fields.STUDY_TYPE_CLINICAL],
        help="Value indicating if the input subject data is from clinical trial subjects or observational study subjects",
    )
    parser.add_argument(
        "--node_output_path",
        dest="node_output_path",
        required=True,
        help="Path to the directory where the TSV case node file is to be saved."
    )
    parsed_args = parser.parse_args()

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(parsed_args.log_level)
    console_handler.setFormatter(
        logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    )
    logging.basicConfig(level=parsed_args.log_level, handlers=[console_handler])
    logger.setLevel(parsed_args.log_level)

    status = 3
    try:
        status = main(parsed_args)
    except FileNotFoundError as error:
        logger.critical("Input file or directory not found: %s", error)
    except ValueError as error:
        logger.critical("Command line argument or dataframe had a bad value: %s", error, exc_info=error, stack_info=True)
    except KeyError as error:
        logger.critical("Missing dataframe or map key: %s", error, exc_info=error, stack_info=True)
    except Exception:
        logger.critical("Caught an exception", exc_info=True)
    raise SystemExit(status)
