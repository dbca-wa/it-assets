from uuid import uuid1, uuid4

from django.contrib.auth.models import User
from django.test import Client, TestCase
from faker import Faker
from model_bakery import baker

from organisation.models import CostCentre, DepartmentUser, Location

fake = Faker()


def random_dbca_email():
    """Return a random email address ending in dbca.wa.gov.au."""
    return f"{fake.first_name()}.{fake.last_name()}.{uuid4().hex[:8]}@dbca.wa.gov.au".lower()


class ApiTestCase(TestCase):
    client = Client()

    def setUp(self):
        # Generate some locations.
        self.loc1 = baker.make(Location, name=f"Location {uuid4().hex[:8]}")
        self.loc2 = baker.make(Location, name=f"Location {uuid4().hex[:8]}")

        # Generate a basic org structure.
        self.cc1 = CostCentre.objects.create(code="001", division_name="Division A")
        self.cc2 = CostCentre.objects.create(code="002", division_name="Division B")

        # Generate some other DepartmentUser objects.
        self.user_permanent = baker.make(
            DepartmentUser,
            active=True,
            email=random_dbca_email,
            ad_guid=str(uuid1()),
            azure_guid=str(uuid1()),
            account_type=2,  # Permanent
            cost_centre=self.cc1,
            assigned_licences=["MICROSOFT 365 E5"],
        )
        self.user_contract = baker.make(
            DepartmentUser,
            active=True,
            email=random_dbca_email,
            azure_guid=str(uuid1()),
            account_type=0,  # Contract
            cost_centre=self.cc1,
            assigned_licences=["MICROSOFT 365 F3"],
        )
        self.inactive_user = baker.make(
            DepartmentUser,
            active=False,
            email=random_dbca_email,
            account_type=2,  # Permanent
            cost_centre=self.cc1,
        )

        # Generate a test user for endpoint responses.
        self.testuser = User.objects.create_user(username="testuser", email="user@dbca.wa.gov.au", password="pass")
        # Create a DepartmentUser object for testuser.
        baker.make(DepartmentUser, active=True, email=self.testuser.email, cost_centre=None, ad_guid=str(uuid1()))
        # Log in testuser by default.
        self.client.login(username="testuser", password="pass")
