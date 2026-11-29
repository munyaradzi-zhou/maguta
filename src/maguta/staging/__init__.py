"""Staging: raw snapshots parsed into validated, P-code resolved tables.

Each parser reads one snapshot, normalises names and units, resolves administrative
names to OCHA P-codes and validates the result against a pandera schema. Anything that
fails a contract stops the build; known source quirks are recorded as quality issues.
"""
