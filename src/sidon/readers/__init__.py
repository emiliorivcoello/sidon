# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Statement readers. Sidon ships no reader for any bank. A reader is a small file in the
user's folder (`my/readers/`) that the AI assistant writes for one statement layout and then tests."""

from .base import Line, ReadError, Statement
from .loader import find_reader, find_readers, load_readers, read_with

__all__ = ["Line", "ReadError", "Statement", "find_reader", "find_readers", "load_readers", "read_with"]
