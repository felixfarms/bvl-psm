# SPDX-FileCopyrightText: 2026 Felix Wierling
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Download of the tables from the PSM-API of the BVL. Only table names and page numbers are sent."""
import http.client
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .errors import IncompleteDataError, UnreachableError

BASE_URL = "https://psm-api.bvl.bund.de/ords/psm/api-v1/"
USER_AGENT = "bvl-psm"
PAGE_SIZE = 10000


def fetch(table, timeout=60):
    """All rows of a table, page by page"""
    rows = []
    while True:
        query = urlencode({"limit": PAGE_SIZE, "offset": len(rows)})
        request = Request(f"{BASE_URL}{table}/?{query}", headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urlopen(request, timeout=timeout) as response:
                content = response.read()
        except (OSError, http.client.HTTPException) as error:
            raise UnreachableError(f"The BVL server could not be reached ({table}: {error}).", "unreachable", table=table) from error
        try:
            page = json.loads(content)
            items, more = page["items"], page.get("hasMore")
        except (ValueError, KeyError, TypeError, AttributeError):
            items = None
        if not isinstance(items, list) or not all(isinstance(row, dict) for row in items):
            raise IncompleteDataError(f"The BVL server sent no data for {table}.", "no_data", table=table)
        rows += items
        if not more:
            return rows
        if not items:
            raise IncompleteDataError(f"The data for {table} ends after {len(rows)} rows.", "cut_off", table=table, rows=len(rows))
