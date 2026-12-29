import datetime
import sqlite3

import pytest
from sample import NEWER, TABLES, many_restrictions, server

from bvl_psm import BvlError, Database, IncompleteDataError, NoDataError, UnreachableError
from bvl_psm.database import PRODUCT_TABLES
from bvl_psm.database import TABLES as STORED

ALL = [*PRODUCT_TABLES, *STORED]


@pytest.fixture
def db(tmp_path):
    with Database(tmp_path / "bvl.sqlite") as db:
        yield db


def content(db):
    return [tuple(row) for table in ["product", *STORED] for row in db._db.execute(f"SELECT * FROM {table}")]


def test_first_sync(db):
    result = db.sync(fetch=server())
    assert result.updated and result.products == 2
    assert db.data_version == datetime.datetime(2026, 11, 4, 7, 0, 48, tzinfo=datetime.timezone.utc)
    assert datetime.datetime.now(datetime.timezone.utc) - db.checked_at < datetime.timedelta(minutes=1)
    assert "Stand 04.11.2026" in db.attribution() and "(BVL) 2026" in db.attribution()


def test_same_version_is_not_loaded_again(db):
    db.sync(fetch=server())
    before = db.checked_at
    fetch = server()
    result = db.sync(fetch=fetch)
    assert not result.updated and result.products == 2 and fetch.requests == ["stand"] and db.checked_at > before
    fetch = server()
    assert db.sync(force=True, fetch=fetch).updated and "mittel" in fetch.requests


@pytest.mark.parametrize("table", ALL)
def test_empty_table_keeps_the_stored_data(db, table):
    db.sync(fetch=server())
    before = content(db), db.data_version, db.checked_at
    with pytest.raises(IncompleteDataError) as error:
        db.sync(allow_shrink=True, fetch=server(NEWER, **{table: []}))
    assert error.value.code == "empty_table" and error.value.details == {"table": table}
    assert (content(db), db.data_version, db.checked_at) == before
    assert db.sync(fetch=server(NEWER)).updated


@pytest.mark.parametrize("table", ALL)
def test_first_sync_with_an_empty_table_stores_nothing(db, table):
    with pytest.raises(IncompleteDataError):
        db.sync(fetch=server(**{table: []}))
    assert db.data_version is None and db.checked_at is None
    with pytest.raises(NoDataError):
        db.search("beispiel")


@pytest.mark.parametrize("table", ALL)
def test_missing_column_is_rejected(db, table):
    """Without the end of authorisation, for example, every product would count as authorised."""
    column = (PRODUCT_TABLES | STORED)[table].split()[-1]
    rows = [dict(row) for row in TABLES[table]]
    del rows[-1][column]
    with pytest.raises(IncompleteDataError) as error:
        db.sync(fetch=server(**{table: rows}))
    assert error.value.code == "columns_missing" and error.value.details["columns"] == [column]


def test_much_smaller_table(db):
    db.sync(fetch=server(auflagen=many_restrictions(100)))
    small = server(NEWER, auflagen=many_restrictions(89))
    for force in (False, True):
        with pytest.raises(IncompleteDataError, match="auflagen 89 instead of 100"):
            db.sync(force=force, fetch=small)
    assert len(db.restrictions("012345-00")) == 100
    assert db.sync(allow_shrink=True, fetch=small).shrunk == {"auflagen": (100, 89)}
    assert len(db.restrictions("012345-00")) == 89


def test_ten_percent_less_is_normal(db):
    db.sync(fetch=server(auflagen=many_restrictions(100)))
    assert db.sync(fetch=server(NEWER, auflagen=many_restrictions(90))).updated


def test_overlapping_pages(db):
    rows = [row | {"m_row$$": "same"} for row in many_restrictions(2)]
    with pytest.raises(IncompleteDataError) as error:
        db.sync(fetch=server(auflagen=rows))
    assert error.value.code == "pages_overlap"


def test_new_version_during_the_download(db):
    first, second = server(), server(NEWER)
    with pytest.raises(IncompleteDataError) as error:
        db.sync(fetch=lambda table: (second if first.requests.count("stand") else first)(table))
    assert error.value.code == "changed_meanwhile" and db.data_version is None


def test_connection_lost_during_the_download(db):
    db.sync(fetch=server())
    before, good = content(db), server(NEWER)

    def fetch(table):
        if table == "awg":
            raise UnreachableError("timeout", "unreachable", table=table)
        return good(table)
    with pytest.raises(UnreachableError):
        db.sync(fetch=fetch)
    assert content(db) == before


def test_error_while_writing(db):
    db.sync(fetch=server())
    before = content(db), db.data_version
    broken = [TABLES["awg_bem"][0] | {"auflage_bem": {"not": "storable"}}]
    with pytest.raises(sqlite3.Error):
        db.sync(fetch=server(NEWER, awg_bem=broken))
    assert (content(db), db.data_version) == before


@pytest.mark.parametrize("stand", [[], [{"datum": None}], [{"datum": "soon"}]])
def test_unusable_version(db, stand):
    with pytest.raises(IncompleteDataError):
        db.sync(fetch=server(stand=stand))


def test_unreadable_date(db):
    with pytest.raises(IncompleteDataError) as error:
        db.sync(fetch=server(mittel=[TABLES["mittel"][0] | {"zul_ende": "31.01.2027"}]))
    assert error.value.code == "bad_date" and db.data_version is None


def test_products_are_never_deleted(db):
    db.sync(fetch=server())
    other = TABLES["mittel"][0] | {"kennr": "099999-00", "mittelname": "Neu"}
    db.sync(fetch=server(NEWER, mittel=[other]))
    gone = db.product("012345-00")
    assert gone.name == "Beispiel FLO" and not gone.listed and db.product("099999-00").listed
    assert not gone.usable_on(datetime.date(2026, 12, 3))       # no longer listed, so the authorisation is not certain


def test_file_is_kept_and_foreign_files_are_refused(tmp_path):
    with Database(tmp_path / "bvl.sqlite") as db:
        db.sync(fetch=server())
    with Database(tmp_path / "bvl.sqlite") as db:
        assert db.product("012345-00")
    with sqlite3.connect(tmp_path / "other.sqlite") as other:
        other.execute("CREATE TABLE mine (a)")
    other.close()
    (tmp_path / "text.sqlite").write_text("not a database " * 100)
    for name in ("other.sqlite", "text.sqlite", "missing/folder.sqlite"):
        with pytest.raises(BvlError) as error:
            Database(tmp_path / name)
        assert error.value.code == "wrong_file"
