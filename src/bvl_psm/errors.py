# SPDX-FileCopyrightText: 2026 Felix Wierling
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Errors whose text can be shown to users; ``code`` and ``details`` allow applications to translate them"""


class BvlError(Exception):
    def __init__(self, text, code, **details):
        super().__init__(text)
        self.code, self.details = code, details


class UnreachableError(BvlError):
    """The BVL server did not answer"""


class IncompleteDataError(BvlError):
    """The answer is empty, cut off, much smaller than before or has another format; stored data stays as it is"""


class NoDataError(BvlError):
    """The database has not been synchronised yet"""
