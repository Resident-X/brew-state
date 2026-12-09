"""Names the component document tests share: the synthetic machine record folder, the tasks the
round hands over for the document check, and the real machine record's test module."""

FOLDER = "docs/tst-machine"
ENUMERATION = f"{FOLDER}/controller-io.md"
DECISION = "specs/decisions/DEC-TEST-001.req.yaml"
DOCS_CHECK = "docs:check"
DOCS_READS = "docs:reads"
RECORD_TESTS_FOLDER = "firmware/tools/record_tests"
RECORD_TESTS_MODULE = f"{RECORD_TESTS_FOLDER}/test_real_machine_record.py"
RECORD_TESTS_COMMAND = f"python3 {{{{.FW_DIR}}}}/tools/run_tool_tests.py --tests {{{{.FW_DIR}}}}/tools/record_tests 1>&2"
