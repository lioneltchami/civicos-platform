"""StaffProfileAdmin appointment-types picker must be scoped by organization."""

from __future__ import annotations

import uuid

from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import RequestFactory, TestCase

from apps.appointments.admin import StaffProfileAdmin
from apps.appointments.models import (
    AppointmentType,
    Location,
    Organization,
    ServiceType,
    StaffProfile,
)

User = get_user_model()


def _org(slug: str) -> Organization:
    return Organization.objects.create(
        slug=slug,
        name_en=slug,
        name_fr=slug,
        organization_type="other",
        is_active=True,
    )


def _location(org: Organization, slug: str) -> Location:
    return Location.objects.create(
        organization=org,
        slug=slug,
        name_en=slug,
        name_fr=slug,
        timezone="America/Toronto",
    )


def _staff_user(email: str, location: Location, *, superuser: bool = False) -> User:
    if superuser:
        user = User.objects.create_superuser(email=email, password="pass!", is_staff=True)
    else:
        user = User.objects.create_user(email=email, password="pass!", is_staff=True)
    StaffProfile.objects.create(user=user, location=location, is_accepting_bookings=True)
    return user


def _appt_type(slug: str) -> AppointmentType:
    service_type = ServiceType.objects.create(
        slug=f"svc-{slug}-{uuid.uuid4().hex[:6]}",
        name_en=slug,
        name_fr=slug,
    )
    return AppointmentType.objects.create(
        service_type=service_type,
        slug=slug,
        name_en=slug,
        name_fr=slug,
        duration_minutes=30,
    )


class StaffProfileAdminAppointmentTypeScopeTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.admin = StaffProfileAdmin(StaffProfile, AdminSite())
        self.field = StaffProfile._meta.get_field("appointment_types")

        self.org_a = _org("org-a")
        self.org_b = _org("org-b")
        self.loc_a = _location(self.org_a, "loc-a")
        self.loc_b = _location(self.org_b, "loc-b")

        self.admin_a = _staff_user("admin-a@example.com", self.loc_a)
        self.admin_b = _staff_user("admin-b@example.com", self.loc_b)
        self.superuser = User.objects.create_superuser(
            email="super@example.com", password="pass!", is_staff=True
        )

        self.type_a = _appt_type("type-org-a")
        self.type_b = _appt_type("type-org-b")
        self.type_unassigned = _appt_type("type-unassigned")
        self.admin_a.staff_profile.appointment_types.add(self.type_a)
        self.admin_b.staff_profile.appointment_types.add(self.type_b)

    def _queryset_for(self, user):
        request = self.factory.get("/admin/appointments/staffprofile/")
        request.user = user
        formfield = self.admin.formfield_for_manytomany(self.field, request)
        return formfield.queryset

    def test_org_admin_sees_own_org_and_unassigned_types_only(self):
        qs = self._queryset_for(self.admin_a)
        self.assertIn(self.type_a, qs)
        self.assertIn(self.type_unassigned, qs)
        self.assertNotIn(self.type_b, qs)

    def test_other_org_admin_cannot_see_first_org_types(self):
        qs = self._queryset_for(self.admin_b)
        self.assertIn(self.type_b, qs)
        self.assertNotIn(self.type_a, qs)

    def test_superuser_sees_all_appointment_types(self):
        qs = self._queryset_for(self.superuser)
        self.assertIn(self.type_a, qs)
        self.assertIn(self.type_b, qs)
        self.assertIn(self.type_unassigned, qs)

    def test_admin_without_staff_profile_sees_no_appointment_types(self):
        orphan = User.objects.create_user(
            email="orphan@example.com", password="pass!", is_staff=True
        )
        qs = self._queryset_for(orphan)
        self.assertEqual(list(qs), [])

    def test_form_rejects_appointment_type_from_another_organization(self):
        request = self.factory.get("/admin/appointments/staffprofile/")
        request.user = self.admin_a
        formfield = self.admin.formfield_for_manytomany(self.field, request)
        with self.assertRaises(ValidationError):
            formfield.clean([str(self.type_b.pk)])
