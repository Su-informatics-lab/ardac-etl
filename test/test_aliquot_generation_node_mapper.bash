#!/usr/bin/env bash

this_script_name=`basename $0`
MAPPERS_HOME="$(cd "`dirname "$0"`"/..; pwd)"
echo "INFO($this_script_name): MAPPERS_HOME=${MAPPERS_HOME}"

#source ${MAPPERS_HOME}/test/test_config.bash

BIOSPECIMEN_CATALOG_FILE="/Users/jmccombs/projects/RDS/ardac/lab_biospecimen/ITAALD_Biosample_Files/Catalogs/IB240019 (AHN) Specimen Inventory_12.01.2026.xlsx"
COLLECTION_PROTOCOL="MMGE-NIAAA-ALCHEPNET"
ALIQUOT_FILE=/Users/jmccombs/projects/RDS/ardac/ardac-etl/current_data/tsv/aliquot.tsv
CASE_FILE=/Users/jmccombs/projects/RDS/ardac/ardac-etl/current_data/tsv/case.tsv
FOLLOW_UP_FILE=/Users/jmccombs/projects/RDS/ardac/ardac-etl/current_data/tsv/follow_up.tsv
NODE_OUTPUT_PATH=/Users/jmccombs/projects/RDS/ardac/ardac-etl/aliquot_output

mapper_script=${MAPPERS_HOME}/python/ardac/etl/aliquot_node_mapper.py
echo "INFO($this_script_name): mapper_script=${mapper_script}"

version=$(python ${mapper_script} --version)
echo "INFO($this_script_name): version='${version}'"

dcc_version=$(python ${mapper_script} --dcc_version)
echo "INFO($this_script_name): dcc_version='${dcc_version}'"

mapping_version=$(python ${mapper_script} --mapping_version)
echo "INFO($this_script_name): mapping_version='${mapping_version}'"

python ${mapper_script} --log_level DEBUG --subjects_type obs --node_output_path ${NODE_OUTPUT_PATH} --biospecimen_catalog_file "${BIOSPECIMEN_CATALOG_FILE}" --collection_protocol ${COLLECTION_PROTOCOL} --aliquot_file ${ALIQUOT_FILE} --case_file ${CASE_FILE} --follow_up_file ${FOLLOW_UP_FILE}


