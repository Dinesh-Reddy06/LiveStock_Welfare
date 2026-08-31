"""
Unit tests for the Profile Pydantic schemas — pure validation logic, no DB
or network required (run alongside the other suites: `pytest` or
`python -m unittest discover -s tests -v`).
"""
import os
import sys
import unittest

from pydantic import ValidationError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.models.profile import VALID_ROLES, Profile, ProfileCreate, ProfileUpdate  # noqa: E402


class ProfileCreateTests(unittest.TestCase):
    def test_phone_number_is_optional(self):
        profile = ProfileCreate(full_name="Asha Devi", role="FARMER")
        self.assertIsNone(profile.phone_number)

    def test_valid_phone_number_accepted(self):
        for value in ["9876543210", "+91 98765 43210", "(080) 1234-5678"]:
            profile = ProfileCreate(full_name="Asha Devi", role="FARMER", phone_number=value)
            self.assertEqual(profile.phone_number, value)

    def test_blank_phone_number_normalizes_to_none(self):
        profile = ProfileCreate(full_name="Asha Devi", role="FARMER", phone_number="   ")
        self.assertIsNone(profile.phone_number)

    def test_invalid_phone_number_rejected(self):
        with self.assertRaises(ValidationError):
            ProfileCreate(full_name="Asha Devi", role="FARMER", phone_number="call me maybe")

    def test_too_short_phone_number_rejected(self):
        with self.assertRaises(ValidationError):
            ProfileCreate(full_name="Asha Devi", role="FARMER", phone_number="123")

    def test_para_vet_is_a_valid_role(self):
        # MAJOR PHASE 1, section A: PARA_VET added to the role check
        # constraint/VALID_ROLES tuple alongside the four existing roles.
        self.assertIn("PARA_VET", VALID_ROLES)
        profile = ProfileCreate(full_name="Ravi Kumar", role="PARA_VET")
        self.assertEqual(profile.role, "PARA_VET")

    def test_unknown_role_still_rejected(self):
        with self.assertRaises(ValidationError):
            ProfileCreate(full_name="Asha Devi", role="SUPERVET")


class ProfileUpdateTests(unittest.TestCase):
    def test_role_is_not_an_editable_field(self):
        # Role changes are deliberately not self-service (see ProfileUpdate
        # docstring) — passing one should simply be ignored by Pydantic
        # rather than silently changing the caller's role.
        update = ProfileUpdate(full_name="Asha Devi", preferred_language="en", role="OFFICIAL")
        self.assertFalse(hasattr(update, "role"))

    def test_valid_update_with_phone_number(self):
        update = ProfileUpdate(
            full_name="Asha Devi",
            preferred_language="hi",
            location_id=None,
            phone_number="9876543210",
        )
        self.assertEqual(update.phone_number, "9876543210")

    def test_invalid_phone_number_rejected(self):
        with self.assertRaises(ValidationError):
            ProfileUpdate(full_name="Asha Devi", preferred_language="en", phone_number="not-a-number!!")


class ProfileResponseTests(unittest.TestCase):
    def test_phone_number_defaults_to_none_for_existing_rows(self):
        # Rows created before this migration won't have a phone_number
        # value — the response model must not require one.
        profile = Profile(id="abc", full_name="Asha Devi", role="FARMER", preferred_language="en")
        self.assertIsNone(profile.phone_number)


if __name__ == "__main__":
    unittest.main()
