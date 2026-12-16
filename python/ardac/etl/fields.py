import re
import sys
from pathlib import Path

import pandas

import _constants


# Configuration for data fields

# Biospecimen catalogs
BIOSPECIMEN_CATALOG_BARCODE = "Barcode"
BIOSPECIMEN_CATALOG_TYPE = "Specimen Type"

# Barcode configuration
SPECIMEN_BARCODE_LENGTH = 13
SUBJECT_ID_LENGTH = 5
STUDY_TYPE_CLINICAL = 'clinical'
STUDY_TYPE_OBSERVATIONAL = 'obs'
STUDY_IDENTIFIER_CLINICAL = 'R'
STUDY_IDENTIFIER_OBSERVATIONAL = 'B'

# Useful patterns
_case_submitter_id_pattern = rf"^(\d+)_({re.escape(STUDY_TYPE_CLINICAL)}|{re.escape(STUDY_TYPE_OBSERVATIONAL)})$"

# Maps from the type code embedded in the biospecimen
# barcode to the ARDaC enumerated specimen_type field
# in the Aliquot record.
biospecimen_type_code_mapping = {
    "AK": "Anakinra",
    "CP": "CPT Plasma",
    "LV": "Liver Tissue",
    "NT": "NEAT Plasma",
    "PA": "HCl Acidified Plasma",
    "PB": "PBMC",
    "PP": "Platelet Poor Plasma",
    "PR": "Platelet Rich Plasma",
    "RB": "Lysed RBC",
    "SE": "Serum",
    "ST": "Stool",
    "SV": "Saliva",
    "UR": "Urine",
    "WB": "Whole Blood"
}

class SpecimenBarcodeDecomposition:
    """
    This class contains the decomposition of a
    specimen barcode into its distinct components
    and provides a flag indicating the validity
    of each component.  The 'valid' is 'True'
    if all components were of valid format, and
    'False' if one or more components is improperly
    formatted or if the barcode length was incorrect.
    """
    def __init__(self):
      self.valid: bool = False
      self.subject_id: str | None = None
      self.subject_id_valid: bool = False
      self.study_identifier: str | None = None
      self.study_identifier_valid: bool = False
      self.study_day_or_week: str | None = None
      self.study_day_or_week_valid: bool = False
      self.specimen_type: str | None = None
      self.specimen_type_valid: bool = False
      self.aliquot_number: str | None = None
      self.aliquot_number_valid: bool = False



def decompose_specimen_barcode(
        specimen_barcode: str
) -> SpecimenBarcodeDecomposition:
    """
    This function decompses a provided specimen barcode into
    its components and determines the validity of each component.
    
    Parameters
    ----------
    specimen_barcode : str
        The barcode to be decomposed and validated

    Returns
    -------
    A decomposition object containing the barcode components
    and valdity flags for each.  A global validity flag is
    set to 'True' if all components are valid.
    """
    barcode_decomposition = SpecimenBarcodeDecomposition()

    if len(specimen_barcode) != SPECIMEN_BARCODE_LENGTH:
        return barcode_decomposition

    barcode_decomposition.subject_id = specimen_barcode[0:5]
    barcode_decomposition.study_identifier = specimen_barcode[5]
    barcode_decomposition.study_day_or_week = specimen_barcode[6:9]
    barcode_decomposition.specimen_type = specimen_barcode[9:11]
    barcode_decomposition.aliquot_number = specimen_barcode[11:13]

    match = re.match(r"^\d{5}$", barcode_decomposition.subject_id)

    if not match:
        return barcode_decomposition

    if len(barcode_decomposition.subject_id) != SUBJECT_ID_LENGTH:
        return barcode_decomposition

    barcode_decomposition.subject_id_valid = True

    if barcode_decomposition.study_identifier != STUDY_IDENTIFIER_CLINICAL and barcode_decomposition.study_identifier != STUDY_IDENTIFIER_OBSERVATIONAL:
        return barcode_decomposition

    barcode_decomposition.study_identifier_valid = True

    # Attempt to match the study day
    match = re.match(r"^\d{3}$", barcode_decomposition.study_day_or_week)

    if not match:
        # Attempt to match the study week
        match = re.match(r"^W\d{2}$", barcode_decomposition.study_day_or_week)

        if not match:
            return barcode_decomposition

    barcode_decomposition.study_day_or_week_valid = True

    # Attempt to match the aliquot number
    match = re.match(r"^\d{2}$", barcode_decomposition.aliquot_number)

    if not match:
        return barcode_decomposition

    barcode_decomposition.aliquot_number_valid = True
    barcode_decomposition.valid = True
    return barcode_decomposition

def extract_subject_id_from_case_submitter_id(
        submitter_id: str
) -> str | None:
    """
    This function extracts the subject ID from an
    ARDaC Case node submitter ID.

    Parameters
    ----------
    submitter_id : str
        The submitter ID from the ARDaC Case node

    Returns
    -------
    The extracted submitter ID
    """
    subject_id = None
    match = re.search(_case_submitter_id_pattern, submitter_id)
        
    if match:
        subject_id = match.group(1)

    return subject_id

def extract_study_type_from_case_submitter_id(
        submitter_id: str
) -> str | None:
    """
    This function extracts the study type from an ARDaC
    Case node submitter ID.

    Parameters
    ----------
    submitter_id : str
        The submitter ID from the ARDaC Case node

    Returns
    -------
    The extracted study type
    """
    study_type = None
    match = re.search(_case_submitter_id_pattern, submitter_id)
        
    if match:
        study_type = match.group(1)

    return study_type

    
def extract_subject_id_column_from_case_submitter_ids(
        submitter_id_col: pandas.Series
) -> pandas.Series:
    """
    This function extracts the subject ID from case submitter ID

    Parameters
    ----------
    submitter_id_col : pandas.Series
       The case submitter IDs from which subject IDs will be extracted
   
    Returns
    -------
    A Series containing subject IDs, or None for values that are not strings
    """
    return submitter_id_col.apply(
        lambda submitter_id: extract_subject_id_from_case_submitter_id(submitter_id)
    )


    
    

   