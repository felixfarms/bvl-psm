import datetime
from decimal import Decimal

import pytest
from sample import TABLES, USE, server

from bvl_psm import Database, NoDataError, Range, find_registration_number
from bvl_psm.__main__ import main


@pytest.fixture
def db(tmp_path):
    with Database(tmp_path / "bvl.sqlite") as db:
        db.sync(fetch=server())
        yield db


def test_product_and_dates(db):
    product = db.product(" 012345-00 ")
    assert str(product) == "Beispiel FLO (012345-00)" and product.formulation.text == "Suspensionskonzentrat"
    # 23:00 UTC in winter and 22:00 UTC in summer are both midnight in Germany
    assert product.authorised_until == datetime.date(2027, 1, 31) and product.first_authorised == datetime.date(2007, 10, 19)
    assert db.product("000000-00") is None


def test_usable(db):
    current, old = db.product("012345-00"), db.product("054321-00")
    assert current.usable_on(datetime.date(2027, 1, 31)) and not current.usable_on(datetime.date(2027, 2, 1))
    assert not current.in_use_up_period(datetime.date(2027, 1, 31)) and not current.in_use_up_period(datetime.date(2027, 2, 1))
    assert old.in_use_up_period(datetime.date(2027, 11, 30)) and not old.usable_on(datetime.date(2027, 12, 1))


def test_suspended_product_is_not_usable(db):
    """The BVL keeps suspended products in the list of expired ones, with an end in the future."""
    row = TABLES["mittel_abgelaufen"][0] | {"status": "Zugelassen, ruht aber", "zul_ende": "2030-05-30T22:00:00Z", "aufbrauchfrist": None}
    db.sync(force=True, fetch=server(mittel_abgelaufen=[row]))
    assert not db.product("054321-00").usable_on(datetime.date(2026, 12, 1))


def test_current_authorisation_takes_precedence(db):
    db.sync(force=True, fetch=server(mittel_abgelaufen=[TABLES["mittel_abgelaufen"][0] | {"kennr": "012345-00"}]))
    assert db.product("012345-00").authorised and db.product("012345-00").use_up_until is None


def test_search(db):
    assert [p.registration_number for p in db.search("  BEISPIEL ")] == ["012345-00", "054321-00"]
    assert [p.name for p in db.search("Approval no.054321-00")] == ["Altes Beispiel"]
    assert db.search("") == [] and db.search("nichts") == [] and db.search("111111-11") == []


@pytest.mark.parametrize("text, number", [("Approval no.006220-00", "006220-00"), ("Zul.-Nr. 00a814-61, 5 l", "00A814-61"),
                                          ("1006220-00", None), ("006220-001", None), ("", None), (None, None)])
def test_registration_number_in_text(text, number):
    assert find_registration_number(text) == number


def test_active_substances(db):
    substance, = db.active_substances("012345-00")
    assert (substance.name, substance.content, str(substance.unit), substance.approved) == ("Examplamid", 400, "g/l", True)
    assert str(substance.content) == "400" and substance.variant is None and substance.variant_content is None


@pytest.mark.parametrize("variant, pure, base, expected", [
    ("X31", 305, 250, (250, "Isopropylammonium-Salz", 305)), ("X31", 0, 250, (250, "Isopropylammonium-Salz", None)),
    ("X31", 305, 0, (None, "Isopropylammonium-Salz", 305)), ("X00", 300, 0, (300, None, None)), ("X00", None, None, (None, None, None))])
def test_content_of_variants(db, variant, pure, base, expected):
    row = TABLES["wirkstoff_gehalt"][0] | {"wirkvar": variant, "gehalt_rein": pure, "gehalt_rein_grundstruktur": base}
    db.sync(force=True, fetch=server(wirkstoff_gehalt=[row]))
    substance, = db.active_substances("012345-00")
    assert (substance.content, substance.variant and substance.variant.text, substance.variant_content) == expected


def test_restrictions_of_product_and_use(db):
    product, = db.restrictions("012345-00")
    assert (product.code, product.text, product.binding) == ("NW1", "Nicht in Gewässer.", False)
    restriction, = db.uses("012345-00")[0].restrictions
    assert (restriction.code, restriction.binding, restriction.distance, restriction.reduced_distance) == ("NT1", True, 10, "50%  5")


def test_use(db):
    use, = db.uses("012345-00")
    assert use.id == USE and use.professional and not use.minor_use and not use.home_garden
    assert [c.text for c in use.crops] == ["Winterraps"] and [c.text for c in use.except_crops] == ["Sommerraps"]
    assert [c.text for c in use.pests] == ["Acker-Fuchsschwanz"] and use.except_pests == ()
    assert (str(use.field), str(use.area), str(use.effect)) == ("Ackerbau", "Freiland", "Herbizid")
    assert str(use.technique) == "spritzen oder sprühen"        # list 27; list 28 has the same code with another text
    assert use.timing == "nach dem Auflaufen, Frühjahr und Herbst"
    assert str(use.growth_stage) == "≥ 14" and str(use.interval) == "10–14" and str(use.interval_unit) == "Tage"
    assert use.max_treatments == 2 and use.max_treatments_per_infestation == 1
    assert use.purposes[0].text == "UNKNOWN"                     # no text at the BVL


def test_rates(db):
    single, yearly = db.uses("012345-00")[0].rates
    assert single.amount == Decimal("1.875") and str(single.unit) == "l/ha" and str(single.water) == "200–400"
    assert single.condition is None and not single.yearly
    assert yearly.amount == Decimal("3.75") and yearly.yearly and not yearly.water


def test_max_rate_ignores_yearly_totals_and_other_units(db):
    assert db.max_rate("012345-00", "l/ha") == Decimal("1.875")
    assert db.max_rate("012345-00", "kg/ha") is None and db.max_rate("054321-00", "l/ha") is None


def test_waiting_periods(db):
    covered, days = db.uses("012345-00")[0].waiting_periods
    assert covered.days is None and covered.reason.code == "XF" and covered.reason.text == "abgedeckt"
    assert days.days == 35 and days.reason is None and [c.text for c in days.except_crops] == ["Winterraps"]


@pytest.mark.parametrize("low, high, text", [(14, None, "≥ 14"), (None, 29, "≤ 29"), (14, 14, "14"), (14, 29, "14–29"), (None, None, ""), (0, None, "≥ 0")])
def test_range(low, high, text):
    assert str(Range(low, high)) == text and bool(Range(low, high)) == bool(text)


@pytest.mark.parametrize("query", [lambda db: db.search("x"), lambda db: db.product("x"), lambda db: db.uses("x"), lambda db: db.restrictions("x"),
                                   lambda db: db.active_substances("x"), lambda db: db.max_rate("x", "l/ha"), lambda db: db.attribution()])
def test_without_data_no_empty_answers(tmp_path, query):
    with Database(tmp_path / "new.sqlite") as db, pytest.raises(NoDataError):
        query(db)


def test_command_line(db, tmp_path, capsys):
    file = ["--db", str(tmp_path / "bvl.sqlite")]
    assert main([*file, "search", "beispiel"]) == 0
    text = capsys.readouterr().out
    assert "012345-00  Beispiel FLO" in text and "BUNDESAMT" in text
    assert main([*file, "show", "012345-00"]) == 0
    text = capsys.readouterr().out
    for part in ("Winterraps (except Sommerraps)", "Rate: 1.875 l/ha in 200–400 l/ha water", "! NT1", "35 days", "BBCH ≥ 14", "abgedeckt"):
        assert part in text
    assert main([*file, "search", "nichts"]) == 1
    assert main(["--db", str(tmp_path / "new.sqlite"), "search", "x"]) == 2 and "synchronise first" in capsys.readouterr().err
