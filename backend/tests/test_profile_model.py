"""
Unit tests for the Profile Pydantic schemas — pure validation logic, no DB
or network required (run alongside the other suites: `pytest` or
`python -m unittest discover -s tests -v`).

FINAL BUG-FIX pass, req #1/#2: phone_number is now mandatory (not optional)
for every role, and signup/profile-edit take a free-text `address`
(village/block/district/state) instead of a `location_id` picked from a
dropdown of every user's saved locations.

PHASE 1 (2026), items 3/7/9/10: ProfileCreate gained role-specific,
registered-once fields (`primary_district`/`service_areas` for Vet/Para-Vet,
`primary_district`/`department`/`designation` for Official), enforced by
`_check_role_specific_fields` -- see ProfileCreateRoleCoverageTests below.
`ProfileUpdate.address` was removed entirely: a registered address is
display-only after signup (the "prototype location rule"), so there is no
longer any payload shape that can change it.
"""
import os
import sys
import unittest

from pydantic import ValidationError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.models.profile import VALID_ROLES, Profile, ProfileCreate, ProfileUpdate  # noqa: E402

_ADDRESS = {"village": "Kandukur", "district": "Nellore", "state": "Andhra Pradesh"}


class ProfileCreateTests(unittest.TestCase):
    def test_phone_number_is_required(self):
        with self.assertRaises(ValidationError):
            ProfileCreate(full_name="Asha Devi", role="FARMER", address=_ADDRESS)

    def test_valid_phone_number_accepted(self):
        for value in ["9876543210", "+91 98765 43210", "(080) 1234-5678"]:
            profile = ProfileCreate(full_name="Asha Devi", role="FARMER", phone_number=value, address=_ADDRESS)
            self.assertEqual(profile.phone_number, value)

    def test_blank_phone_number_rejected(self):
        # Phone is now mandatory -- a blank string must fail, not silently
        # normalize to "no phone on file" the way it used to.
        with self.assertRaises(ValidationError):
            ProfileCreate(full_name="Asha Devi", role="FARMER", phone_number="   ", address=_ADDRESS)

    def test_invalid_phone_number_rejected(self):
        with self.assertRaises(ValidationError):
            ProfileCreate(full_name="Asha Devi", role="FARMER", phone_number="call me maybe", address=_ADDRESS)

    def test_too_short_phone_number_rejected(self):
        with self.assertRaises(ValidationError):
            ProfileCreate(full_name="Asha Devi", role="FARMER", phone_number="123", address=_ADDRESS)

    def test_para_vet_is_a_valid_role(self):
        # MAJOR PHASE 1, section A: PARA_VET added to the role check
        # constraint/VALID_ROLES tuple alongside the four existing roles.
        self.assertIn("PARA_VET", VALID_ROLES)
        profile = ProfileCreate(
            full_name="Ravi Kumar",
            role="PARA_VET",
            phone_number="9876543210",
            address=_ADDRESS,
            primary_district="Nellore",
            service_areas=["Kandukur"],
            professional_id_number="EMP-1",
        )
        self.assertEqual(profile.role, "PARA_VET")

    def test_unknown_role_still_rejected(self):
        with self.assertRaises(ValidationError):
            ProfileCreate(full_name="Asha Devi", role="SUPERVET", phone_number="9876543210", address=_ADDRESS)

    def test_missing_address_rejected(self):
        # req #1: signup must ask for the caller's own address -- omitting
        # it entirely must fail, not silently create a profile with no
        # location at all.
        with self.assertRaises(ValidationError):
            ProfileCreate(full_name="Asha Devi", role="FARMER", phone_number="9876543210")

    def test_location_id_is_not_an_accepted_client_field(self):
        # req #2/#19: the client can never hand the backend an existing
        # location_id to "select" -- only free-text address fields.
        profile = ProfileCreate(
            full_name="Asha Devi", role="FARMER", phone_number="9876543210", address=_ADDRESS
        )
        self.assertFalse(hasattr(profile, "location_id"))


class ProfileCreateRoleCoverageTests(unittest.TestCase):
    """PHASE 1 (items 3/7/9/10): the registered-once role-coverage fields on
    ProfileCreate, enforced by `_check_role_specific_fields`."""

    def test_vet_requires_primary_district_and_at_least_one_service_area(self):
        with self.assertRaises(ValidationError):
            ProfileCreate(full_name="Dr. Vet", role="VETERINARIAN", phone_number="9876543210", address=_ADDRESS)

    def test_vet_service_areas_capped_at_five(self):
        with self.assertRaises(ValidationError):
            ProfileCreate(
                full_name="Dr. Vet",
                role="VETERINARIAN",
                phone_number="9876543210",
                address=_ADDRESS,
                primary_district="Nellore",
                service_areas=["V1", "V2", "V3", "V4", "V5", "V6"],
            )

    def test_vet_with_valid_coverage_accepted(self):
        profile = ProfileCreate(
            full_name="Dr. Vet",
            role="VETERINARIAN",
            phone_number="9876543210",
            address=_ADDRESS,
            primary_district="Nellore",
            service_areas=["Kandukur", "Ongole"],
            professional_id_number="VCI-12345",
        )
        self.assertEqual(profile.primary_district, "Nellore")
        self.assertEqual(profile.service_areas, ["Kandukur", "Ongole"])

    def test_official_requires_department_designation_and_jurisdiction_district(self):
        with self.assertRaises(ValidationError):
            ProfileCreate(full_name="An Official", role="OFFICIAL", phone_number="9876543210", address=_ADDRESS)

    def test_official_with_valid_coverage_accepted(self):
        profile = ProfileCreate(
            full_name="An Official",
            role="OFFICIAL",
            phone_number="9876543210",
            address=_ADDRESS,
            primary_district="Nellore",
            department="Department of Animal Husbandry",
            designation="District Veterinary Officer",
            professional_id_number="GOVT-EMP-1",
        )
        self.assertEqual(profile.primary_district, "Nellore")
        self.assertEqual(profile.department, "Department of Animal Husbandry")

    def test_official_service_areas_rejected(self):
        # Jurisdiction is district-only for officials -- service_areas is a
        # Vet/Para-Vet-only concept.
        with self.assertRaises(ValidationError):
            ProfileCreate(
                full_name="An Official",
                role="OFFICIAL",
                phone_number="9876543210",
                address=_ADDRESS,
                primary_district="Nellore",
                department="Department of Animal Husbandry",
                designation="District Veterinary Officer",
                service_areas=["Kandukur"],
            )

    def test_farmer_rejects_role_specific_coverage_fields(self):
        with self.assertRaises(ValidationError):
            ProfileCreate(
                full_name="A Farmer",
                role="FARMER",
                phone_number="9876543210",
                address=_ADDRESS,
                primary_district="Nellore",
            )


class ProfileUpdateTests(unittest.TestCase):
    def test_role_is_not_an_editable_field(self):
        # Role changes are deliberately not self-service (see ProfileUpdate
        # docstring) — passing one should simply be ignored by Pydantic
        # rather than silently changing the caller's role.
        update = ProfileUpdate(full_name="Asha Devi", preferred_language="en", phone_number="9876543210", address=_ADDRESS, role="OFFICIAL")
        self.assertFalse(hasattr(update, "role"))

    def test_valid_update_with_phone_number(self):
        update = ProfileUpdate(
            full_name="Asha Devi",
            preferred_language="hi",
            phone_number="9876543210",
        )
        self.assertEqual(update.phone_number, "9876543210")
        self.assertEqual(update.full_name, "Asha Devi")
        self.assertEqual(update.preferred_language, "hi")

    def test_address_is_not_an_editable_field(self):
        # PHASE 1 (item 3, "prototype location rule"): a registered address
        # is captured once at signup and is display-only afterward -- there
        # is no longer any payload shape that can change it, so passing one
        # here must simply be ignored by Pydantic (not stored, not an
        # error) rather than updating anything.
        update = ProfileUpdate(
            full_name="Asha Devi", preferred_language="en", phone_number="9876543210", address=_ADDRESS
        )
        self.assertFalse(hasattr(update, "address"))

    def test_invalid_phone_number_rejected(self):
        with self.assertRaises(ValidationError):
            ProfileUpdate(full_name="Asha Devi", preferred_language="en", phone_number="not-a-number!!", address=_ADDRESS)

    def test_missing_phone_number_rejected(self):
        with self.assertRaises(ValidationError):
            ProfileUpdate(full_name="Asha Devi", preferred_language="en", address=_ADDRESS)


class ProfileResponseTests(unittest.TestCase):
    def test_phone_number_and_address_default_to_none_for_existing_rows(self):
        # Rows created before this migration won't have a phone_number/
        # address value — the response model must not require one.
        profile = Profile(id="abc", full_name="Asha Devi", role="FARMER", preferred_language="en")
        self.assertIsNone(profile.phone_number)
        self.assertIsNone(profile.address)


if __name__ == "__main__":
    unittest.main()
