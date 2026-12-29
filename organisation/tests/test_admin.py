from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from model_bakery import baker

from itassets.test_api import random_dbca_email
from organisation.models import DepartmentUser

User = get_user_model()


class DepartmentUserAdminTestCase(TestCase):
    def setUp(self):
        super(DepartmentUserAdminTestCase, self).setUp()
        # Create & log in an admin user.
        self.admin_user = baker.make(User, username="admin", is_superuser=True, is_staff=True)
        self.admin_user.set_password("pass")
        self.admin_user.save()
        self.client.login(username="admin", password="pass")
        baker.make(DepartmentUser, _quantity=5, email=random_dbca_email)

    def test_departmentuser_export(self):
        """Test the customised DepartmentUserExport admin view"""
        url = reverse("service_desk_admin:organisation_departmentuser_export")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.has_header("Content-Disposition"))
        self.assertEqual(response["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def test_departmentuser_superuser_fields(self):
        """Test the customised DepartmentUserAdmin change view for superusers only"""
        user = DepartmentUser.objects.first()
        url = reverse("service_desk_admin:organisation_departmentuser_admin_change", kwargs={"object_id": user.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
