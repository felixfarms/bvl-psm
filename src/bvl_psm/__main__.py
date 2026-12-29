# SPDX-FileCopyrightText: 2026 Felix Wierling
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Command line: python -m bvl_psm sync | search | show"""
import argparse
import datetime
import sys

from .database import Database
from .errors import BvlError


def _join(codes, excepted=()):
    text = ", ".join(map(str, codes))
    return text + (f" (except {', '.join(map(str, excepted))})" if excepted else "")


def _state(product, today):
    if product.in_use_up_period(today):
        return f"use up until {product.use_up_until}"
    if product.usable_on(today):
        return f"authorised until {product.authorised_until or '?'}"
    return "NOT usable" + (f" ({product.status})" if product.status else "")


def _show(db, product, today):
    print(f"{product} – {_state(product, today)}")
    for s in db.active_substances(product.registration_number):
        print(f"  {s.name}" + (f" {s.content} {s.unit or ''}" if s.content is not None else "")
              + (f" ({s.variant}" + (f" {s.variant_content} {s.unit or ''}" if s.variant_content is not None else "") + ")" if s.variant else ""))
    print("\nRestrictions for the whole product (! = binding):")
    for r in db.restrictions(product.registration_number):
        print(f"  {'!' if r.binding else ' '} {r.code}: {r.text}")
    for use in db.uses(product.registration_number):
        print(f"\n{use.id}: {_join(use.crops, use.except_crops)} – {_join(use.pests, use.except_pests)}")
        for note in (use.crop_note, use.pest_note, *use.purposes, *use.notes):
            if note:
                print(f"  Note: {note}")
        print(f"  {use.area or ''}, {use.technique or ''}, {use.timing}" + (f", BBCH {use.growth_stage}" if use.growth_stage else "")
              + (f" ({use.growth_stage_note})" if use.growth_stage_note else ""))
        for rate in use.rates:
            print(f"  Rate: {rate.amount} {rate.unit}" + (f" in {rate.water} {rate.water_unit or ''} water" if rate.water else "")
                  + (f" ({rate.condition})" if rate.condition else ""))
        print(f"  Treatments: at most {use.max_treatments or '?'}" + (f", interval {use.interval} {use.interval_unit or ''}" if use.interval else ""))
        for w in use.waiting_periods:
            period = f"{w.days} days" if w.days is not None else w.reason or "not stated"
            print(f"  Waiting period {_join([w.crop] if w.crop else [], w.except_crops)}: {period}" + (f" ({w.note})" if w.note else ""))
        for r in use.restrictions:
            print(f"  {'!' if r.binding else ' '} {r.code}: {r.text}")


def main(arguments=None):
    parser = argparse.ArgumentParser(prog="bvl-psm", description="Local copy of the German plant protection product database (BVL)")
    parser.add_argument("--db", default="bvl.sqlite", help="database file (default: %(default)s)")
    commands = parser.add_subparsers(dest="command", required=True)
    sync = commands.add_parser("sync", help="load the data if the BVL has a newer version")
    sync.add_argument("--force", action="store_true", help="load the tables even if the version is the same")
    sync.add_argument("--allow-shrink", action="store_true", help="accept tables with much less rows than before")
    commands.add_parser("search", help="search by name or registration number").add_argument("text")
    commands.add_parser("show", help="all details of a product").add_argument("registration_number")
    args = parser.parse_args(arguments)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    today = datetime.date.today()
    try:
        with Database(args.db) as db:
            if args.command == "sync":
                result = db.sync(force=args.force, allow_shrink=args.allow_shrink)
                print(f"{'Loaded' if result.updated else 'Already up to date'}: {result.products} products, BVL data of {result.data_version:%Y-%m-%d}")
                return 0
            products = db.search(args.text if args.command == "search" else args.registration_number)
            if not products:
                print("Nothing found.")
                return 1
            if args.command == "search":
                for product in products:
                    print(f"{product.registration_number}  {product.name} – {_state(product, today)}")
            elif len(products) == 1:
                _show(db, products[0], today)
            else:
                print("Please give the registration number, see: search")
                return 1
            print(f"\n{db.attribution()}")
    except BvlError as error:
        print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
