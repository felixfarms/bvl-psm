# SPDX-FileCopyrightText: 2026 Felix Wierling
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Local copy of the BVL data in an SQLite file"""
import datetime
import json
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

from . import api
from .errors import BvlError, IncompleteDataError, NoDataError
from .models import ActiveSubstance, Code, Product, Range, Rate, Restriction, Use, WaitingPeriod

SCHEMA_VERSION = 1
MIN_SHARE = 0.9         # a table with less than 90 % of the stored rows counts as incomplete

# Tables and columns keep the names of the BVL, so its documentation applies to the file as well
PRODUCT_TABLES = {
    "mittel": "kennr mittelname formulierung_art zul_erstmalig_am zul_ende mittel_mit_geringem_risiko",
    "mittel_abgelaufen": "kennr mittelname formulierung_art zul_erstmalig_am zul_ende status aufbrauchfrist",
}
TABLES = {
    "wirkstoff": "wirknr wirkstoffname genehmigt",
    "wirkstoff_gehalt": "kennr wirknr wirkvar gehalt_rein gehalt_rein_grundstruktur gehalt_einheit",
    "kode": "kodeliste kode sprache kodetext",
    "auflagen": "auflagenr ebene auflage anwendbest kultur anwendungstechnik abstand redu_abstand weitere_bedingung",
    "awg": "awg_id kennr einsatzgebiet anwendungsbereich wirkungsbereich anwendungstechnik kultur_erl schadorg_erl "
           "stadium_kultur_von stadium_kultur_bis stadium_kultur_bem anwendungen_max_je_vegetation anwendungen_anz_je_befall "
           "aw_abstand_von aw_abstand_bis aw_abstand_einheit genehmigung huk anwenderkategorie",
    "awg_kultur": "awg_id kultur ausgenommen sortier_nr",
    "awg_schadorg": "awg_id schadorg ausgenommen sortier_nr",
    "awg_aufwand": "awg_id aufwandbedingung sortier_nr m_aufwand m_aufwand_einheit w_aufwand_von w_aufwand_bis w_aufwand_einheit",
    "awg_wartezeit": "awg_wartezeit_nr awg_id kultur anwendungsbereich erlaeuterung sortier_nr gesetzt_wartezeit gesetzt_wartezeit_bem",
    "awg_wartezeit_ausg_kultur": "awg_wartezeit_nr kultur",
    "awg_zeitpunkt": "awg_id zeitpunkt sortier_nr operand_zu_vorher",
    "awg_verwendungszweck": "awg_id verwendungszweck",
    "awg_bem": "awg_id auflage_bem",
}
INDEXES = {"wirkstoff_gehalt": "kennr", "kode": "kodeliste, kode", "auflagen": "ebene", "awg": "kennr", "awg_wartezeit_ausg_kultur": "awg_wartezeit_nr"}
PRODUCT_COLUMNS = ("kennr", "mittelname", "formulierung_art", "zul_erstmalig_am", "zul_ende", "aufbrauchfrist", "status",
                   "zugelassen", "geringes_risiko", "gelistet")

# Which code list explains which column (table KODELISTE_FELDNAME of the BVL)
AREA, FIELD, EFFECT, FORMULATION, UNIT, TECHNIQUE, RATE_CONDITION, TIME_UNIT, TIMING, PURPOSE = 4, 11, 21, 22, 25, 27, 28, 29, 30, 31
CROP_NOTE, PEST_NOTE, VARIANT, RESTRICTION, USE_NOTE, WAITING, PEST, CROP = 35, 36, 66, 74, 75, 89, 947, 948
RESTRICTION_TECHNIQUE, WAITING_NOTE, RESTRICTION_CONDITION = 226, 235, 287

LINKS = {",": ", ", ";": "; ", "UND": " und ", "ODER": " oder ", "BIS": " bis "}
REGISTRATION_NUMBER = re.compile(r"(?<![0-9A-Z])[0-9A-Z]{6}-[0-9]{2}(?![0-9A-Z])")


@dataclass(frozen=True)
class SyncResult:
    updated: bool                           # False: the BVL has no newer data
    data_version: datetime.datetime
    products: int                           # products listed by the BVL
    shrunk: dict[str, tuple[int, int]]      # tables accepted with allow_shrink: (before, now)


def find_registration_number(text):
    """First registration number in a text such as "Approval no.006220-00", or None"""
    match = REGISTRATION_NUMBER.search((text or "").upper())
    return match.group() if match else None


def _timestamp(value):
    try:
        moment = datetime.datetime.fromisoformat(value)
        return moment if moment.tzinfo else moment.replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        raise IncompleteDataError(f"The BVL sent an unreadable date: {value!r}.", "bad_date", value=value) from None


def _day(value):
    """The BVL sends days as midnight German time in UTC (22:00 or 23:00 of the day before)."""
    if value is None:
        return None
    return (_timestamp(value).astimezone(datetime.timezone.utc) + datetime.timedelta(hours=2)).date().isoformat()


def _decimal(value):
    """Without trailing zeros and without exponent (300 instead of 3E+2)"""
    return None if value is None else Decimal(f"{Decimal(str(value)).normalize():f}")


def _product_rows(data):
    rows = {}
    for row in data["mittel_abgelaufen"]:
        rows[row["kennr"]] = (row["kennr"], row["mittelname"], row["formulierung_art"], _day(row["zul_erstmalig_am"]),
                              _day(row["zul_ende"]), _day(row["aufbrauchfrist"]), row["status"], 0, 0, 1)
    for row in data["mittel"]:              # a current authorisation takes precedence
        rows[row["kennr"]] = (row["kennr"], row["mittelname"], row["formulierung_art"], _day(row["zul_erstmalig_am"]),
                              _day(row["zul_ende"]), None, None, 1, int(row["mittel_mit_geringem_risiko"] == "J"), 1)
    return list(rows.values())


class Database:
    """Opens the file and creates it if necessary. Use one instance per thread."""

    def __init__(self, path):
        self._texts = {}                    # code texts, kept during one query
        try:
            self._db = sqlite3.connect(path, timeout=30)
        except sqlite3.Error as error:
            raise BvlError(f"The file cannot be opened as a database ({error}).", "wrong_file") from error
        self._db.row_factory = sqlite3.Row
        try:
            version = self._one("PRAGMA user_version")[0]
            if version not in (0, SCHEMA_VERSION) or (version == 0 and self._one("SELECT 1 FROM sqlite_master")):
                raise BvlError("The file is not a database of this version of bvl-psm.", "wrong_file")
        except sqlite3.DatabaseError as error:
            self._db.close()
            raise BvlError(f"The file cannot be opened as a database ({error}).", "wrong_file") from error
        except BvlError:
            self._db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exception):
        self.close()

    def close(self):
        self._db.close()

    # --- synchronise ---

    def sync(self, force=False, allow_shrink=False, fetch=api.fetch):
        """Loads the BVL data if there is a newer version. On any error the stored data stays complete and unchanged.

        ``force`` loads the tables even if the version is the same. A table that lost more than 10 % of its rows is
        rejected, unless ``allow_shrink`` is set; empty tables are always rejected.
        """
        version = self._version(fetch)
        meta = self._meta()
        if not force and meta and meta["version"] == version.isoformat():
            with self._db:
                self._set_meta(checked=self._now())
            return SyncResult(False, version, self._listed(), {})

        data = {}
        for table, columns in (PRODUCT_TABLES | TABLES).items():
            data[table] = self._checked(table, columns.split(), fetch(table))
        if self._version(fetch) != version:
            raise IncompleteDataError("The BVL updated its data during the download. Please try again.", "changed_meanwhile")
        data["kode"] = [row for row in data["kode"] if row["sprache"] == "DE"]
        counts = {table: len(rows) for table, rows in data.items()}
        shrunk = self._shrunk(json.loads(meta["counts"]) if meta else {}, counts, allow_shrink)
        products = _product_rows(data)

        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._create()
            # Products are never deleted: records about their use must remain readable
            self._db.execute("UPDATE product SET gelistet = 0")
            self._insert("INSERT OR REPLACE", "product", PRODUCT_COLUMNS, products)
            for table, columns in TABLES.items():
                columns = columns.split()
                self._db.execute(f"DELETE FROM {table}")
                self._insert("INSERT", table, columns, ([row[c] for c in columns] for row in data[table]))
            self._set_meta(version=version.isoformat(), checked=self._now(), counts=json.dumps(counts))
        return SyncResult(True, version, len(products), shrunk)

    @staticmethod
    def _version(fetch):
        rows = fetch("stand")
        if not rows or not rows[0].get("datum"):
            raise IncompleteDataError("The BVL did not state the version of its data.", "no_version")
        return _timestamp(rows[0]["datum"])

    @staticmethod
    def _checked(table, columns, rows):
        if not rows:
            raise IncompleteDataError(f"The BVL sent an empty table: {table}.", "empty_table", table=table)
        missing = sorted({c for row in rows for c in columns if c not in row})
        if missing:
            raise IncompleteDataError(f"The BVL changed the format of {table}, missing: {', '.join(missing)}.", "columns_missing",
                                      table=table, columns=missing)
        # Pages that overlap also leave gaps elsewhere
        if max(Counter(row["m_row$$"] for row in rows if "m_row$$" in row).values(), default=1) > 1:
            raise IncompleteDataError(f"The pages of {table} do not fit together. Please try again.", "pages_overlap", table=table)
        return rows

    @staticmethod
    def _shrunk(before, now, allowed):
        shrunk = {table: (before[table], n) for table, n in now.items() if table in before and n < before[table] * MIN_SHARE}
        if shrunk and not allowed:
            text = ", ".join(f"{table} {new} instead of {old} rows" for table, (old, new) in shrunk.items())
            raise IncompleteDataError(f"The BVL sent much less data than before: {text}.", "shrunk", tables=shrunk)
        return shrunk

    def _create(self):
        if self._one("PRAGMA user_version")[0]:
            return
        self._db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        self._db.execute(f"CREATE TABLE product ({', '.join(PRODUCT_COLUMNS)}, PRIMARY KEY (kennr))")
        for table, columns in TABLES.items():
            self._db.execute(f"CREATE TABLE {table} ({', '.join(columns.split())})")
            index = INDEXES.get(table, "awg_id" if table.startswith("awg_") else columns.split()[0])
            self._db.execute(f"CREATE INDEX {table}_index ON {table} ({index})")
        self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def _insert(self, command, table, columns, rows):
        self._db.executemany(f"{command} INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", rows)

    def _set_meta(self, **values):
        self._db.executemany("INSERT OR REPLACE INTO meta VALUES (?, ?)", values.items())

    def _meta(self):
        if not self._one("PRAGMA user_version")[0]:
            return {}
        return dict(tuple(row) for row in self._db.execute("SELECT key, value FROM meta"))

    @staticmethod
    def _now():
        return datetime.datetime.now(datetime.timezone.utc).isoformat()

    def _listed(self):
        return self._one("SELECT count(*) FROM product WHERE gelistet")[0]

    # --- state of the data ---

    @property
    def data_version(self):
        """Time of the BVL data, None before the first synchronisation"""
        meta = self._meta()
        return _timestamp(meta["version"]) if meta else None

    @property
    def checked_at(self):
        """Last successful check for newer data, None before the first synchronisation"""
        meta = self._meta()
        return _timestamp(meta["checked"]) if meta else None

    def attribution(self):
        """Source reference required by the BVL when its data is published"""
        self._require_data()
        day = datetime.date.fromisoformat(_day(self._meta()["version"]))
        return (f"BUNDESAMT FÜR VERBRAUCHERSCHUTZ UND LEBENSMITTELSICHERHEIT (BVL) {day.year}: "
                f"https://psm-api.bvl.bund.de/, Stand {day:%d.%m.%Y}")

    # --- queries ---

    def search(self, text):
        """Products by registration number or part of the name; usable ones on the authorised list come first"""
        self._require_data()
        number = find_registration_number(text)
        if number:
            product = self.product(number)
            return [product] if product else []
        text = " ".join(text.split()).casefold()
        if not text:
            return []
        rows = [row for row in self._db.execute("SELECT * FROM product") if text in (row["mittelname"] or "").casefold()]
        rows.sort(key=lambda row: (not (row["zugelassen"] and row["gelistet"]), row["mittelname"].casefold(), row["kennr"]))
        return [self._product(row) for row in rows]

    def product(self, registration_number):
        """Product with this registration number, or None"""
        self._require_data()
        row = self._one("SELECT * FROM product WHERE kennr = ?", registration_number.strip().upper())
        return self._product(row) if row else None

    def active_substances(self, registration_number):
        self._require_data()
        approved = {"J": True, "N": False}
        rows = self._db.execute(
            "SELECT g.*, w.wirkstoffname, w.genehmigt FROM wirkstoff_gehalt g LEFT JOIN wirkstoff w USING (wirknr) "
            "WHERE g.kennr = ? ORDER BY w.wirkstoffname", (registration_number,))
        substances = []
        for r in rows:
            # The BVL writes 0 for "not stated"; X00 means that the substance is not contained as a variant
            variant = self._code(VARIANT, r["wirkvar"]) if r["wirkvar"] != "X00" else None
            content, variant_content = _decimal(r["gehalt_rein_grundstruktur"] or None), _decimal(r["gehalt_rein"] or None)
            if variant is None:
                content, variant_content = content or variant_content, None
            substances.append(ActiveSubstance(r["wirknr"], r["wirkstoffname"] or r["wirknr"], content, self._code(UNIT, r["gehalt_einheit"]),
                                              variant, variant_content, approved.get(r["genehmigt"])))
        return substances

    def restrictions(self, registration_number):
        """Restrictions of the product as a whole; those of single uses are in ``Use.restrictions``"""
        self._require_data()
        return list(self._restrictions(registration_number))

    def uses(self, registration_number):
        """Authorised uses; the BVL lists them only for products that are currently authorised"""
        self._require_data()
        rows = self._db.execute("SELECT * FROM awg WHERE kennr = ? ORDER BY awg_id", (registration_number,)).fetchall()
        return [self._use(row) for row in rows]

    def max_rate(self, registration_number, unit):
        """Highest rate of a single treatment in any use, e.g. for ``unit="l/ha"``; None if there is none in this unit"""
        self._require_data()
        rows = self._db.execute(
            "SELECT a.m_aufwand FROM awg_aufwand a JOIN awg USING (awg_id) JOIN kode k ON k.kodeliste = ? AND k.kode = a.m_aufwand_einheit "
            "WHERE awg.kennr = ? AND k.kodetext = ? AND a.m_aufwand IS NOT NULL AND trim(coalesce(a.aufwandbedingung, '')) != 'AMK'",
            (UNIT, registration_number, unit))
        return max((_decimal(row[0]) for row in rows), default=None)

    def _one(self, query, *values):
        return self._db.execute(query, values).fetchone()

    def _require_data(self):
        if not self._one("PRAGMA user_version")[0]:
            raise NoDataError("There is no data yet, please synchronise first.", "not_synchronised")
        self._texts.clear()                 # another process may have synchronised

    def _code(self, code_list, code):
        code = (code or "").strip()
        if not code:
            return None
        if (code_list, code) not in self._texts:
            row = self._one("SELECT kodetext FROM kode WHERE kodeliste = ? AND kode = ?", code_list, code)
            self._texts[code_list, code] = Code(code, (row and row[0]) or code)
        return self._texts[code_list, code]

    def _codes(self, code_list, codes):
        return tuple(c for c in (self._code(code_list, code) for code in codes) if c)

    def _product(self, row):
        def day(value):
            return datetime.date.fromisoformat(value) if value else None
        return Product(row["kennr"], row["mittelname"] or "", self._code(FORMULATION, row["formulierung_art"]), day(row["zul_erstmalig_am"]),
                       day(row["zul_ende"]), day(row["aufbrauchfrist"]), row["status"] or "", bool(row["zugelassen"]),
                       bool(row["geringes_risiko"]), bool(row["gelistet"]))

    def _restrictions(self, level):
        rows = self._db.execute("SELECT * FROM auflagen WHERE ebene = ? ORDER BY auflage, auflagenr", (level,)).fetchall()
        return tuple(Restriction(r["auflage"], str(self._code(RESTRICTION, r["auflage"])), r["anwendbest"] == "J", self._code(CROP, r["kultur"]),
                                 self._code(RESTRICTION_TECHNIQUE, r["anwendungstechnik"]), _decimal(r["abstand"]), (r["redu_abstand"] or "").strip(),
                                 self._code(RESTRICTION_CONDITION, r["weitere_bedingung"])) for r in rows)

    def _use(self, row):
        def rows(table, order="ORDER BY sortier_nr"):
            return self._db.execute(f"SELECT * FROM {table} WHERE awg_id = ? {order}", (row["awg_id"],)).fetchall()

        crops, pests = rows("awg_kultur"), rows("awg_schadorg")
        timing = ""
        for part in rows("awg_zeitpunkt"):
            link = part["operand_zu_vorher"]
            timing += (LINKS.get(link, f" {link} " if link else ", ") if timing else "") + str(self._code(TIMING, part["zeitpunkt"]) or "")
        rates = tuple(Rate(_decimal(r["m_aufwand"]), self._code(UNIT, r["m_aufwand_einheit"]), Range(_decimal(r["w_aufwand_von"]), _decimal(r["w_aufwand_bis"])),
                           self._code(UNIT, r["w_aufwand_einheit"]), self._code(RATE_CONDITION, r["aufwandbedingung"]))
                      for r in rows("awg_aufwand") if r["m_aufwand"] is not None)
        return Use(
            id=row["awg_id"],
            crops=self._codes(CROP, (r["kultur"] for r in crops if r["ausgenommen"] != "J")),
            except_crops=self._codes(CROP, (r["kultur"] for r in crops if r["ausgenommen"] == "J")),
            crop_note=self._code(CROP_NOTE, row["kultur_erl"]),
            purposes=self._codes(PURPOSE, (r["verwendungszweck"] for r in rows("awg_verwendungszweck", ""))),
            pests=self._codes(PEST, (r["schadorg"] for r in pests if r["ausgenommen"] != "J")),
            except_pests=self._codes(PEST, (r["schadorg"] for r in pests if r["ausgenommen"] == "J")),
            pest_note=self._code(PEST_NOTE, row["schadorg_erl"]),
            field=self._code(FIELD, row["einsatzgebiet"]), area=self._code(AREA, row["anwendungsbereich"]),
            effect=self._code(EFFECT, row["wirkungsbereich"]), technique=self._code(TECHNIQUE, row["anwendungstechnik"]),
            timing=timing,
            growth_stage=Range(row["stadium_kultur_von"], row["stadium_kultur_bis"]), growth_stage_note=row["stadium_kultur_bem"] or "",
            rates=rates,
            max_treatments=row["anwendungen_max_je_vegetation"], max_treatments_per_infestation=row["anwendungen_anz_je_befall"],
            interval=Range(row["aw_abstand_von"], row["aw_abstand_bis"]), interval_unit=self._code(TIME_UNIT, row["aw_abstand_einheit"]),
            waiting_periods=tuple(self._waiting_period(r) for r in rows("awg_wartezeit")),
            minor_use=row["genehmigung"] == "J", professional=row["anwenderkategorie"] == "Beruflich", home_garden=row["huk"] == "J",
            notes=self._codes(USE_NOTE, (r["auflage_bem"] for r in rows("awg_bem", ""))),
            restrictions=self._restrictions(row["awg_id"]),
        )

    def _waiting_period(self, row):
        excepted = self._db.execute("SELECT kultur FROM awg_wartezeit_ausg_kultur WHERE awg_wartezeit_nr = ?", (row["awg_wartezeit_nr"],))
        return WaitingPeriod(self._code(CROP, row["kultur"]), self._codes(CROP, [r[0] for r in excepted.fetchall()]),
                             self._code(AREA, row["anwendungsbereich"]), row["gesetzt_wartezeit"],
                             self._code(WAITING, row["gesetzt_wartezeit_bem"]), self._code(WAITING_NOTE, row["erlaeuterung"]))
