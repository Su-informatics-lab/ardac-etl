import re
import sys
from pathlib import Path

import fields
import _constants

def build_output_file_path(
        output_path: Path, output_file_prefix: str,
        is_qc_file: bool, subjects_type: str
) -> Path:
    """
    This function builds a path for output node and quality control
    files.

    Parameters
    ----------
    ouput_path : Path
        The path to the directory where the output files are
        written
    output_file_prefix : str
        The begining part of the file name
    is_qc_file : bool
        A flag indicating if the file is for quality control;
        it will add an indication to the file name that it is
        for quality control purposes
    subjects_type : str
        Indicates the type of subjects or cohort

    Returns
    -------
    The assembled path to the output file
    """
    file_name = output_file_prefix

    if is_qc_file:
        file_name += "_qc_"

    
    file_name += f"_{subjects_type}_" + _constants.DCC_RELEASE_STRING + _constants.__node_file_extension__
    path = Path(output_path, file_name)
    return path