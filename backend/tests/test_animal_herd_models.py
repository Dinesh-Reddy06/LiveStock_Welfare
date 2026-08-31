"""
Unit tests for the Animal/Herd Pydantic schemas — pure validation logic,
no DB or network required (run alongside test_triage_engine.py: `pytest`
or `python -m unittest discover -s tests -v`).

FINAL BUG-FIX pass: animals/herds now take a free-text `address`
(village/block/district/state) instead of a `location_id` picked from a
shared dropdown — see app/models/reference.py's AddressInput docstring.
"""
import os
import sys
import unittest

from pydantic import ValidationError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.models.animal import AnimalCreate  # noqa: E402
from app.models.herd import HerdCreate  # noqa: E402
from app.models.reference import AddressInput  # noqa: E402

_ADDRESS = {"village": "Kandukur", "district": "Nellore", "state": "Andhra Pradesh"}


class AnimalModelTests(unittest.TestCase):
    def test_valid_animal_creates(self):
        animal = AnimalCreate(
            animal_type="CATTLE",
            address=_ADDRESS,
            name_or_tag="Bella",
            approximate_age_years=3,
        )
        self.assertEqual(animal.animal_type, "CATTLE")
        self.assertEqual(animal.address.village, "Kandukur")

    def test_minimal_animal_only_requires_type_and_address(self):
        animal = AnimalCreate(animal_type="GOAT", address=_ADDRESS)
        self.assertIsNone(animal.name_or_tag)
        self.assertIsNone(animal.date_of_birth)

    def test_invalid_animal_type_rejected(self):
        with self.assertRaises(ValidationError):
            AnimalCreate(animal_type="DRAGON", address=_ADDRESS)

    def test_negative_age_rejected(self):
        with self.assertRaises(ValidationError):
            AnimalCreate(animal_type="CATTLE", address=_ADDRESS, approximate_age_years=-1)

    def test_missing_address_rejected(self):
        with self.assertRaises(ValidationError):
            AnimalCreate(animal_type="CATTLE")

    def test_blank_village_rejected(self):
        # No dropdown of other users' locations means this is now free-text
        # the caller must actually fill in -- an empty village must not
        # silently pass through as a "valid" address.
        with self.assertRaises(ValidationError):
            AnimalCreate(animal_type="CATTLE", address={**_ADDRESS, "village": "   "})

    def test_block_is_optional(self):
        animal = AnimalCreate(animal_type="CATTLE", address=_ADDRESS)
        self.assertIsNone(animal.address.block)


class HerdModelTests(unittest.TestCase):
    def test_valid_herd_creates(self):
        herd = HerdCreate(
            animal_type="POULTRY",
            address=_ADDRESS,
            herd_name="Backyard flock",
            total_count=25,
        )
        self.assertEqual(herd.total_count, 25)
        self.assertEqual(herd.address.district, "Nellore")

    def test_total_count_must_be_at_least_one(self):
        # Matches the existing herds_total_count_check (total_count > 0).
        with self.assertRaises(ValidationError):
            HerdCreate(animal_type="SHEEP", address=_ADDRESS, total_count=0)

    def test_invalid_animal_type_rejected(self):
        with self.assertRaises(ValidationError):
            HerdCreate(animal_type="DRAGON", address=_ADDRESS, total_count=5)

    def test_missing_address_rejected(self):
        with self.assertRaises(ValidationError):
            HerdCreate(animal_type="SHEEP", total_count=5)


class AddressInputTests(unittest.TestCase):
    def test_trims_whitespace(self):
        address = AddressInput(village="  Kandukur  ", district=" Nellore ", state=" Andhra Pradesh ")
        self.assertEqual(address.village, "Kandukur")
        self.assertEqual(address.district, "Nellore")

    def test_blank_block_normalizes_to_none(self):
        address = AddressInput(village="Kandukur", block="   ", district="Nellore", state="Andhra Pradesh")
        self.assertIsNone(address.block)

    def test_blank_district_rejected(self):
        with self.assertRaises(ValidationError):
            AddressInput(village="Kandukur", district="  ", state="Andhra Pradesh")


if __name__ == "__main__":
    unittest.main()
