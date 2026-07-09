"""A single exception type for problems the user needs to fix (missing
files, empty CSVs, wrong columns) - kept separate from bugs in our own
code, which should still surface as real tracebacks in output/run.log.
"""


class PipelineInputError(Exception):
    """Raised when the input CSVs are missing, empty, or malformed."""
