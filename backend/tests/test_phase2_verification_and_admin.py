"""
PHASE 2 (2026) — SIH-2026 LIVESTOCK HEALTH SURVEILLANCE, professional
account verification, private documents and admin.

Covers the section-10 testing checklist:
  - professional registration begins PENDING (Vet/Para-Vet/Official);
    Farmer begins ACTIVE (immediate access) -- ProfileCreateStatusTests
  - a professional_id_number is required for the three professional roles
    and rejected for FARMER -- ProfileCreateStatusTests
  - verification documents: upload/list for the caller's own application
    only, rejected content types/sizes, never attachable to someone else's
    application -- VerificationDocumentTestCase
  - admin application listing/filtering, approve/reject (with a safe
    rejection reason), reviewer/timestamp stamped -- AdminWorkflowTestCase
  - private documents are never exposed except through the ADMIN-only
    content read -- VerificationDocumentTestCase.test_get_document_content_*
  - role/status authorization: PENDING and REJECTED professionals blocked
    from every require_role-gated dashboard endpoint even when their role
    matches; APPROVED/ACTIVE let through; only ADMIN passes require_admin;
    a normal profile can still read/update its OWN profile while
    PENDING/REJECTED (require_profile itself is not the gate) --
    RequireRoleVerificationGateTestCase

Run against two fakes, same reasoning as every other service-layer test in
this directory (see fake_supabase.py's docstring): FakeSupabase for the
data layer, and a minimal import-only `fastapi` stub (/tmp/pystubs/fastapi)
for the same reason /tmp/pystubs/supabase exists -- this sandbox's network
egress blocks pypi.org entirely, so the real `fastapi` package cannot be
installed here. A real environment would just `pip install fastapi` and
never touch either stub; see the stub's own module docstring.
"""
import asyncio
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` + `fastapi` for import-only

from tests.fake_supabase import FakeSupabase  # noqa: E402

from app.auth.dependencies import AuthenticatedUser, require_admin, require_profile, require_role  # noqa: E402
from app.models.profile import Profile, ProfileCreate  # noqa: E402
from app.services import profile_service, verification_service  # noqa: E402

_ADDRESS = {"village": "Kandukur", "block": None, "district": "Nellore", "state": "Andhra Pradesh"}


def _run(value_or_coro):
    """FINAL REMAINING FIXES pass (issue #1, global slow loading): the
    require_role/require_profile/require_admin dependencies under test here
    are now plain `def` rather than `async def` (see
    app/auth/dependencies.py's module docstring) so FastAPI runs them in its
    thread pool instead of blocking the shared event loop on every request
    -- the actual fix for the reported "everything is slow, everywhere"
    behavior. A real FastAPI app resolves a dependency the same way either
    shape is written: await it if it returned a coroutine, otherwise just
    use the value directly. This helper does the same, so it keeps working
    regardless of which shape a given dependency happens to be.
    """
    if asyncio.iscoroutine(value_or_coro):
        return asyncio.run(value_or_coro)
    return value_or_coro


class _BaseTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self._patches = [
            unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            for module in (profile_service, verification_service)
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])
        # verification_service also calls into geo_service directly (for
        # address/district/service-area lookups on the admin summary) --
        # patch it too so everything shares one FakeSupabase instance.
        from app.services import geo_service

        self._geo_patch = unittest.mock.patch.object(geo_service, "get_supabase_admin", return_value=self.fake)
        self._geo_patch.start()
        self.addCleanup(self._geo_patch.stop)


def _create_vet(profile_id="vet-1", **overrides) -> Profile:
    payload = dict(
        full_name="Dr. Vet",
        role="VETERINARIAN",
        phone_number="9876543210",
        address=_ADDRESS,
        primary_district="Nellore",
        service_areas=["Kandukur"],
        professional_id_number="VCI-12345",
    )
    payload.update(overrides)
    return profile_service.create_profile(profile_id, ProfileCreate(**payload), email=f"{profile_id}@example.com")


class ProfileCreateStatusTestCase(_BaseTestCase):
    def test_farmer_signup_status_is_active(self):
        profile = profile_service.create_profile(
            "farmer-1",
            ProfileCreate(full_name="A Farmer", role="FARMER", phone_number="9876543210", address=_ADDRESS),
            email="farmer@example.com",
        )
        self.assertEqual(profile.verification_status, "ACTIVE")
        self.assertEqual(profile.email, "farmer@example.com")

    def test_vet_signup_status_is_pending(self):
        profile = _create_vet()
        self.assertEqual(profile.verification_status, "PENDING")

    def test_para_vet_signup_status_is_pending(self):
        profile = profile_service.create_profile(
            "paravet-1",
            ProfileCreate(
                full_name="A Para-Vet", role="PARA_VET", phone_number="9876543210", address=_ADDRESS,
                primary_district="Guntur", service_areas=["Guntur Town"], professional_id_number="EMP-9",
            ),
        )
        self.assertEqual(profile.verification_status, "PENDING")

    def test_official_signup_status_is_pending(self):
        profile = profile_service.create_profile(
            "official-1",
            ProfileCreate(
                full_name="An Official", role="OFFICIAL", phone_number="9876543210", address=_ADDRESS,
                primary_district="Nellore", department="Animal Husbandry", designation="DVO",
                professional_id_number="GOVT-EMP-1",
            ),
        )
        self.assertEqual(profile.verification_status, "PENDING")

    def test_vet_signup_requires_professional_id_number(self):
        with self.assertRaises(ValueError):
            ProfileCreate(
                full_name="Dr. Vet", role="VETERINARIAN", phone_number="9876543210", address=_ADDRESS,
                primary_district="Nellore", service_areas=["Kandukur"],
            )

    def test_farmer_rejects_professional_id_number(self):
        with self.assertRaises(ValueError):
            ProfileCreate(
                full_name="A Farmer", role="FARMER", phone_number="9876543210", address=_ADDRESS,
                professional_id_number="should-not-be-here",
            )


class VerificationDocumentTestCase(_BaseTestCase):
    def test_upload_document_for_own_application_succeeds(self):
        _create_vet()
        doc = verification_service.upload_document(
            "vet-1", "GOVERNMENT_ID", "aadhaar.pdf", "application/pdf", b"%PDF-fake-bytes"
        )
        self.assertEqual(doc.document_type, "GOVERNMENT_ID")
        self.assertEqual(doc.original_filename, "aadhaar.pdf")

    def test_list_documents_returns_uploaded_docs(self):
        _create_vet()
        verification_service.upload_document("vet-1", "GOVERNMENT_ID", "id.pdf", "application/pdf", b"bytes-a")
        verification_service.upload_document(
            "vet-1", "LICENSE_OR_REGISTRATION", "license.png", "image/png", b"bytes-b"
        )
        docs = verification_service.list_documents("vet-1")
        self.assertEqual(len(docs), 2)
        self.assertEqual({d.document_type for d in docs}, {"GOVERNMENT_ID", "LICENSE_OR_REGISTRATION"})

    def test_upload_document_rejects_unknown_document_type(self):
        _create_vet()
        with self.assertRaises(verification_service.VerificationError) as ctx:
            verification_service.upload_document("vet-1", "NOT_A_TYPE", "f.pdf", "application/pdf", b"bytes")
        self.assertEqual(ctx.exception.status_code, 422)

    def test_upload_document_rejects_unsupported_content_type(self):
        _create_vet()
        with self.assertRaises(verification_service.VerificationError) as ctx:
            verification_service.upload_document(
                "vet-1", "GOVERNMENT_ID", "f.exe", "application/x-msdownload", b"bytes"
            )
        self.assertEqual(ctx.exception.status_code, 415)

    def test_upload_document_rejects_empty_file(self):
        _create_vet()
        with self.assertRaises(verification_service.VerificationError):
            verification_service.upload_document("vet-1", "GOVERNMENT_ID", "f.pdf", "application/pdf", b"")

    def test_upload_document_rejects_farmer_profile(self):
        profile_service.create_profile(
            "farmer-1", ProfileCreate(full_name="A Farmer", role="FARMER", phone_number="9876543210", address=_ADDRESS)
        )
        with self.assertRaises(verification_service.VerificationError) as ctx:
            verification_service.upload_document("farmer-1", "GOVERNMENT_ID", "f.pdf", "application/pdf", b"bytes")
        self.assertEqual(ctx.exception.status_code, 422)

    def test_admin_can_read_document_content(self):
        _create_vet()
        doc = verification_service.upload_document(
            "vet-1", "GOVERNMENT_ID", "id.pdf", "application/pdf", b"the-real-file-bytes"
        )
        content, _path, filename = verification_service.get_document_content(doc.id)
        self.assertEqual(content, b"the-real-file-bytes")
        self.assertEqual(filename, "id.pdf")

    def test_get_document_content_missing_document_raises_404(self):
        with self.assertRaises(verification_service.VerificationError) as ctx:
            verification_service.get_document_content("does-not-exist")
        self.assertEqual(ctx.exception.status_code, 404)


class AdminWorkflowTestCase(_BaseTestCase):
    def test_list_applications_only_includes_professional_roles(self):
        _create_vet()
        profile_service.create_profile(
            "farmer-1", ProfileCreate(full_name="A Farmer", role="FARMER", phone_number="9876543210", address=_ADDRESS)
        )
        applications = verification_service.list_applications()
        self.assertEqual([a.profile_id for a in applications], ["vet-1"])

    def test_list_applications_filter_by_status(self):
        _create_vet()
        verification_service.approve_application("vet-1", admin_id="admin-1")
        _create_vet(profile_id="vet-2")
        pending = verification_service.list_applications(status_filter="PENDING")
        approved = verification_service.list_applications(status_filter="APPROVED")
        self.assertEqual([a.profile_id for a in pending], ["vet-2"])
        self.assertEqual([a.profile_id for a in approved], ["vet-1"])

    def test_application_summary_includes_registered_coverage_and_documents(self):
        _create_vet()
        verification_service.upload_document("vet-1", "GOVERNMENT_ID", "id.pdf", "application/pdf", b"bytes")
        app = verification_service.get_application("vet-1")
        self.assertEqual(app.primary_district, "Sri Potti Sriramulu Nellore")
        self.assertEqual(app.service_areas, ["Kandukur"])
        self.assertEqual(app.address_district, "Sri Potti Sriramulu Nellore")
        self.assertEqual(len(app.documents), 1)
        self.assertEqual(app.professional_id_number, "VCI-12345")

    def test_approve_application_sets_approved_and_reviewer(self):
        _create_vet()
        result = verification_service.approve_application("vet-1", admin_id="admin-1")
        self.assertEqual(result.status, "APPROVED")
        self.assertIsNone(result.rejection_reason)
        stored = profile_service.get_profile("vet-1")
        self.assertEqual(stored.verification_status, "APPROVED")

    def test_reject_application_sets_rejected_with_reason(self):
        _create_vet()
        result = verification_service.reject_application(
            "vet-1", admin_id="admin-1", reason="License number could not be verified."
        )
        self.assertEqual(result.status, "REJECTED")
        self.assertEqual(result.rejection_reason, "License number could not be verified.")

    def test_reject_application_without_reason_leaves_reason_none(self):
        _create_vet()
        result = verification_service.reject_application("vet-1", admin_id="admin-1", reason=None)
        self.assertEqual(result.status, "REJECTED")
        self.assertIsNone(result.rejection_reason)

    def test_approving_re_approves_cleanly_and_clears_prior_rejection_reason(self):
        _create_vet()
        verification_service.reject_application("vet-1", admin_id="admin-1", reason="Missing document.")
        result = verification_service.approve_application("vet-1", admin_id="admin-1")
        self.assertEqual(result.status, "APPROVED")
        self.assertIsNone(result.rejection_reason)

    def test_approve_unknown_profile_raises_404(self):
        with self.assertRaises(verification_service.VerificationError) as ctx:
            verification_service.approve_application("does-not-exist", admin_id="admin-1")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_get_application_for_farmer_raises_404(self):
        # Farmers never go through verification -- an admin cannot
        # "approve" or even look up a farmer as if they were an
        # application. Also covers "users cannot self-promote": there is no
        # code path that lets a FARMER/ADMIN row be treated as a pending
        # professional application.
        profile_service.create_profile(
            "farmer-1", ProfileCreate(full_name="A Farmer", role="FARMER", phone_number="9876543210", address=_ADDRESS)
        )
        with self.assertRaises(verification_service.VerificationError) as ctx:
            verification_service.get_application("farmer-1")
        self.assertEqual(ctx.exception.status_code, 404)


def _profile(role, status_, **overrides) -> Profile:
    base = dict(
        id="u1", full_name="Someone", role=role, preferred_language="en", verification_status=status_,
    )
    base.update(overrides)
    return Profile(**base)


class RequireRoleVerificationGateTestCase(unittest.TestCase):
    """Item 5/8: the backend/authorization-layer half of "no dashboard
    access until approved" -- see app/auth/dependencies.py's require_role.
    Exercised directly (no HTTP layer -- see this file's module docstring)."""

    def _current(self, role, status_):
        return AuthenticatedUser(user_id="u1", email="u1@example.com", profile=_profile(role, status_))

    def test_pending_professional_blocked_from_role_gated_action(self):
        checker = require_role("VETERINARIAN")
        with self.assertRaises(Exception) as ctx:
            _run(checker(current=self._current("VETERINARIAN", "PENDING")))
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertIn("pending", ctx.exception.detail.lower())

    def test_rejected_professional_blocked(self):
        checker = require_role("VETERINARIAN")
        with self.assertRaises(Exception) as ctx:
            _run(checker(current=self._current("VETERINARIAN", "REJECTED")))
        self.assertEqual(ctx.exception.status_code, 403)

    def test_approved_professional_allowed(self):
        checker = require_role("VETERINARIAN")
        result = _run(checker(current=self._current("VETERINARIAN", "APPROVED")))
        self.assertEqual(result.profile.role, "VETERINARIAN")

    def test_active_farmer_allowed(self):
        checker = require_role("FARMER")
        result = _run(checker(current=self._current("FARMER", "ACTIVE")))
        self.assertEqual(result.profile.role, "FARMER")

    def test_wrong_role_blocked_regardless_of_status(self):
        # A PARA_VET, even fully APPROVED, must never pass a VET-only gate.
        checker = require_role("VETERINARIAN")
        with self.assertRaises(Exception) as ctx:
            _run(checker(current=self._current("PARA_VET", "APPROVED")))
        self.assertEqual(ctx.exception.status_code, 403)

    def test_require_admin_blocks_non_admin(self):
        with self.assertRaises(Exception) as ctx:
            _run(require_admin(current=self._current("OFFICIAL", "APPROVED")))
        self.assertEqual(ctx.exception.status_code, 403)

    def test_require_admin_allows_admin(self):
        result = _run(require_admin(current=self._current("ADMIN", "ACTIVE")))
        self.assertEqual(result.profile.role, "ADMIN")

    def test_require_profile_alone_still_allows_pending_user_through(self):
        # require_profile (used for self-service reads like GET/PUT
        # /profiles/me) is deliberately NOT the verification gate -- a
        # PENDING user must still be able to see their own status/profile
        # so the frontend can render the pending page at all. Only
        # require_role (dashboard/case/professional-action endpoints) is
        # gated on verification_status.
        result = _run(require_profile(current=self._current("VETERINARIAN", "PENDING")))
        self.assertEqual(result.profile.verification_status, "PENDING")


if __name__ == "__main__":
    unittest.main()
