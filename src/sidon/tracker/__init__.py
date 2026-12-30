# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""System 1, the tracker method: one line, one category, one calendar month.

A balance is the last one that a statement printed or that the user typed, plus the lines after it. This package must
not import `sidon.books` and must not read its results. `tests/test_independence.py` checks it.
"""
