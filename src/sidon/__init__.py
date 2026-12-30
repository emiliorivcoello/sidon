# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Sidon: a private personal finance tracker."""

__version__ = "0.1.0"

#: The version of the files in the user's data folder. `migrate.py` moves old files forward.
DATA_VERSION = 1

#: The code of this version. The license asks for this link on the page: change it if you share a changed version.
SOURCE = "https://github.com/emiliorivcoello/sidon"
#: It stands at the top of each page that Sidon makes. The data in the page is not part of it.
NOTICE = (f"The program in this page is Sidon {__version__}. Copyright (C) 2026 the owner of {SOURCE} and the contributors. "
          f"License: AGPL-3.0-only, without any warranty. The code and the license: {SOURCE}. The data belongs to the person who made this page.")
