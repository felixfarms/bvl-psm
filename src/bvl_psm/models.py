# SPDX-FileCopyrightText: 2026 Felix Wierling
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the queries return. Texts come from the BVL and are in German."""
import datetime
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Code:
    """Code of the BVL with its text; if the BVL has no text for it, ``text`` repeats the code"""
    code: str
    text: str

    def __str__(self):
        return self.text


@dataclass(frozen=True)
class Range:
    """``low`` alone means "at least", ``high`` alone "at most"."""
    low: object = None
    high: object = None

    def __bool__(self):
        return self.low is not None or self.high is not None

    def __str__(self):
        if self.high is None:
            return "" if self.low is None else f"≥ {self.low}"
        if self.low is None:
            return f"≤ {self.high}"
        return f"{self.low}" if self.low == self.high else f"{self.low}–{self.high}"


@dataclass(frozen=True)
class Product:
    registration_number: str
    name: str
    formulation: Code | None
    first_authorised: datetime.date | None
    authorised_until: datetime.date | None
    use_up_until: datetime.date | None      # "Aufbrauchfrist"
    status: str                             # reason why the authorisation ended, or that it is suspended
    authorised: bool                        # in the BVL list of authorised products
    low_risk: bool
    listed: bool                            # False: the BVL no longer lists the product at all

    def __str__(self):
        return f"{self.name} ({self.registration_number})"

    def usable_on(self, day):
        """Authorised or within the use-up period on this day, according to the stored data"""
        if self.listed and self.authorised and (self.authorised_until is None or day <= self.authorised_until):
            return True
        return self.use_up_until is not None and day <= self.use_up_until

    def in_use_up_period(self, day):
        """The authorisation has ended, but remaining stock may still be used"""
        ended = not self.authorised or (self.authorised_until is not None and self.authorised_until < day)
        return ended and self.usable_on(day)


@dataclass(frozen=True)
class ActiveSubstance:
    number: str
    name: str
    content: Decimal | None                 # of the active substance itself
    unit: Code | None
    variant: Code | None                    # e.g. the salt or ester contained in the product
    variant_content: Decimal | None         # of the variant, in the same unit
    approved: bool | None                   # approved in the EU; None if the BVL does not say


@dataclass(frozen=True)
class Restriction:
    """"Anwendungsbestimmung" (``binding``) or other condition ("Auflage")"""
    code: str
    text: str
    binding: bool
    crop: Code | None
    technique: Code | None
    distance: Decimal | None                # metres
    reduced_distance: str                   # as delivered, e.g. "50%  5,75%  5,90%  *"
    condition: Code | None


@dataclass(frozen=True)
class Rate:
    amount: Decimal
    unit: Code
    water: Range
    water_unit: Code | None
    condition: Code | None                  # e.g. plant height or soil

    @property
    def yearly(self):
        """Total for the crop or calendar year, not the rate of a single treatment"""
        return self.condition is not None and self.condition.code == "AMK"


@dataclass(frozen=True)
class WaitingPeriod:
    """``days`` is None if the BVL sets no number; ``reason`` then says why (XF or XN)."""
    crop: Code | None
    except_crops: tuple[Code, ...]
    area: Code | None
    days: int | None
    reason: Code | None
    note: Code | None


@dataclass(frozen=True)
class Use:
    """Authorised use ("Anwendungsgebiet") of a product"""
    id: str
    crops: tuple[Code, ...]                 # crops or crop groups
    except_crops: tuple[Code, ...]
    crop_note: Code | None
    purposes: tuple[Code, ...]              # what the harvest may be used for
    pests: tuple[Code, ...]
    except_pests: tuple[Code, ...]
    pest_note: Code | None
    field: Code | None                      # e.g. "Ackerbau"
    area: Code | None                       # e.g. "Freiland"
    effect: Code | None                     # e.g. "Herbizid"
    technique: Code | None
    timing: str
    growth_stage: Range                     # BBCH
    growth_stage_note: str
    rates: tuple[Rate, ...]
    max_treatments: int | None              # per crop or year
    max_treatments_per_infestation: int | None
    interval: Range                         # between treatments
    interval_unit: Code | None
    waiting_periods: tuple[WaitingPeriod, ...]
    minor_use: bool                         # extension of authorisation for a minor use
    professional: bool                      # professional users only
    home_garden: bool
    notes: tuple[Code, ...]
    restrictions: tuple[Restriction, ...]   # for this use, in addition to those of the product
