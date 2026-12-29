# bvl-psm

**English:** Python package that keeps a local copy of the German plant protection product database: authorisations, uses, rates, waiting periods and restrictions as published by the BVL. It has no dependencies and no user interface and can be built into your own software.

**Deutsch:** Python-Paket für eine lokale Kopie der BVL-Datenbank der Pflanzenschutzmittel: Zulassungen, Anwendungsgebiete, Aufwandmengen, Wartezeiten und Auflagen. Es braucht keine weiteren Pakete, hat keine Oberfläche und lässt sich in eigene Programme einbauen. Die Texte zu den Mitteln sind deutsch.

- **One SQLite file** with all authorised products and those expired since 2000
- **Loads only what is new:** the tables are fetched only if the BVL has published a newer version, usually once a month
- **Safe against incomplete answers:** if a table is empty, cut off, in another format or more than 10 % smaller than before, the stored data stays as it is
- **Products are never deleted**, so your spray records stay readable
- **Readable texts** instead of codes, with the authorised and the use-up period per product

This is a building block for people who write software, not a ready-made program. It was created on an arable farm for its own farm management software.

**Privacy:** The BVL only receives the names of the tables and page numbers. What you search for stays on your computer.

## Disclaimer

The software comes without any warranty and is not connected to the BVL. **The label and the current authorisation apply.** The data can be out of date or incomplete, and the package does not decide whether an application is permitted.

## Installation

Python 3.11 or later and Git:

```
pip install git+https://github.com/felixfarms/bvl-psm
```

In your own software, better pin a version, e.g. with `@v0.1.0` at the end of the address.

## Try it on the command line

```
bvl-psm sync
bvl-psm search "kerb flo"
bvl-psm show 006220-00
```

The first command creates `bvl.sqlite` in the current folder (about 30 MB; choose another file with `--db` before the command).

## Example

```python
import datetime

import bvl_psm

today = datetime.date.today()

with bvl_psm.Database("bvl.sqlite") as db:
    result = db.sync()                               # run it once a day or once a week
    print(result.updated, result.data_version)

    for product in db.search("kerb"):                # name or registration number
        print(product, product.usable_on(today), product.authorised_until, product.use_up_until)

    number = "006220-00"
    for substance in db.active_substances(number):
        print(substance.name, substance.content, substance.unit)
    for restriction in db.restrictions(number):      # for the whole product
        print(restriction.code, restriction.binding, restriction.text)

    for use in db.uses(number):
        print(", ".join(str(crop) for crop in use.crops), "BBCH", use.growth_stage)
        for rate in use.rates:
            print("  ", rate.amount, rate.unit, rate.condition or "")
        for period in use.waiting_periods:
            print("  ", period.days if period.days is not None else period.reason)
        for restriction in use.restrictions:         # for this use, in addition to those above
            print("  ", restriction.code, restriction.text)

    print(db.max_rate(number, "l/ha"))               # highest single rate in any use
    print(db.attribution())
```

`bvl_psm.find_registration_number("Approval no.006220-00")` finds the number in a text, for example on a delivery note.

All fields are described in [`models.py`](src/bvl_psm/models.py). The tables in the file have the names and columns of the BVL, so you can also query them with SQL; only `product` (both product lists in one) and `meta` are added.

## Good to know

- **`usable_on`** is true if the product is authorised on that day or within its use-up period. If an authorisation has ended and the BVL has not yet published a use-up period or an extension, the answer is `False`. The first day of authorisation is not checked.
- **Uses exist only for authorised products.** For expired ones, the BVL publishes only the active substances, not uses or restrictions.
- **`binding`** marks an "Anwendungsbestimmung"; the others are "Auflagen".
- **Yearly totals:** some rates are the maximum for the crop or calendar year. They have `rate.yearly` set and `max_rate` leaves them out.
- **Waiting period without days:** `reason` is then `XF` (covered by the conditions of use) or `XN` (not relevant).
- **Crops can be groups**, e.g. "Getreide". The package does not resolve them into single crops.

## If a synchronisation fails

`sync` raises `UnreachableError` or `IncompleteDataError`, and the old data remains usable. `db.checked_at` tells when the last check succeeded, so your software can warn if that was too long ago.

If the BVL has really removed more than 10 % of a table, accept it with `db.sync(allow_shrink=True)` or `bvl-psm sync --allow-shrink`. Empty tables are always rejected.

All errors for users inherit from `BvlError`. Their text is English; `error.code` and `error.details` stay the same across languages, so your software can show its own text.

## Limits

- Not included: hazard statements (GHS), pack sizes, contents in biological units, positive notes such as "not harmful to bees" (`HINWEIS`), tank mix partners, authorisation holders, adjuvants and plant strengtheners.
- Uses on other levels, e.g. emergency authorisations or permits of the federal states, are not part of this data.

## Data source

[PSM-API of the BVL](https://psm-api.bvl.bund.de/), free for commercial and non-commercial use under its [terms of use](https://www.bvl.bund.de/SharedDocs/Downloads/04_Pflanzenschutzmittel/PSM_API_Nutzungsbedingungen.html) (German). By loading the data you accept them. **If you publish data, you must name the source**; `db.attribution()` returns the text. This package contains no BVL data.

## Tests

```
pip install ".[test]"
pytest
```

The tests use made-up products and need no network access.

## Contributing

Bugs and suggestions are welcome as issues, changes as pull requests with a test. Issues in German are fine, too. Contributions are under the same licence. Please report errors in the data itself to the BVL.

## Licence

Copyright © 2026 Felix Wierling. `AGPL-3.0-or-later`, see [LICENSE](LICENSE). Use and sale are allowed; anyone who passes the package on, or offers a modified version over a network, must make the source code available to the users.
