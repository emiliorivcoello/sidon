# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""System 2, the double-entry ledger: every line is an entry with two or more postings, and the
postings of each entry add up to zero.

A balance is the opening balance plus every posting after it. This package must not import
`sidon.tracker` and must not read its results. `tests/test_independence.py` checks it.
"""
