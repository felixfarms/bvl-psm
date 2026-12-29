# SPDX-FileCopyrightText: 2026 Felix Wierling
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Local copy of the German plant protection product database (BVL). No dependencies, no user interface."""
from .database import Database, SyncResult, find_registration_number
from .errors import BvlError, IncompleteDataError, NoDataError, UnreachableError
from .models import ActiveSubstance, Code, Product, Range, Rate, Restriction, Use, WaitingPeriod

__all__ = [
    "ActiveSubstance", "BvlError", "Code", "Database", "IncompleteDataError", "NoDataError", "Product", "Range", "Rate", "Restriction",
    "SyncResult", "UnreachableError", "Use", "WaitingPeriod", "find_registration_number",
]
