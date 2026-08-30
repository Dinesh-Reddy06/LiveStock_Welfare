"""
Unit tests for the Animal/Herd Pydantic schemas — pure validation logic,
no DB or network required (run alongside test_triage_engine.py: `pytest`
or `python -m unittest discover -s tests -v`).
"""
import os
import sys
import unittest

from pydantic import ValidationError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.models.animal import AnimalCreate  # noqa: E402
from app.models.herd import HerdCreate  # noqa: E402


class AnimalModelTests(unittest.TestCase):
    def test_valid_animal_creates(self):
        animal = AnimalCreate(
            animal_type="CATTLE",
            location_id="11111111-1111-1111-1111-111111111111",
            name_or_tag="Bella",
            approximate_age_years=3,
        )
        self.assertEqual(animal.animal_type, "CATTLE")

    def test_minimal_animal_only_requires_type_and_location(self):
        animal = AnimalCreate(
            animal_type="GOAT", location_id="11111111-1111-1111-1111-111111111111"
        )
        self.assertIsNone(animal.name_or_tag)
        self.assertIsNone(animal.date_of_birth)

    def test_invalid_animal_type_rejected(self):
        with self.assertRaises(ValidationError):
            AnimalCreate(animal_type="DRAGON", location_id="x")

    def test_negative_age_rejected(self):
        with self.assertRaises(ValidationError):
            AnimalCreate(animal_type="CATTLE", location_id="x", approximate_age_years=-1)


class HerdModelTests(unittest.TestCase):
    def test_valid_herd_creates(self):
        herd = HerdCreate(
            animal_type="POULTRY",
            location_id="11111111-1111-1111-1111-111111111111",
            herd_name="Backyard flock",
            total_count=25,
        )
        self.assertEqual(herd.total_count, 25)

    def test_total_count_must_be_at_least_one(self):
        # Matches the existing herds_total_count_check (total_count > 0).
        with self.assertRaises(ValidationError):
            HerdCreate(animal_type="SHEEP", location_id="x", total_count=0)

    def test_invalid_animal_type_rejected(self):
        with self.assertRaises(ValidationError):
            HerdCreate(animal_type="DRAGON", location_id="x", total_count=5)


if __name__ == "__main__":
    unittest.main()
