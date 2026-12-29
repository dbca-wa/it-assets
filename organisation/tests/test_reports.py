from io import BytesIO

from faker import Faker
from model_bakery import baker

from itassets.test_api import ApiTestCase
from organisation.models import AscenderActionLog, DepartmentUser
from organisation.reports import department_user_export, user_account_export, user_changes_export

fake = Faker()


class ReportsTestCase(ApiTestCase):
    def test_department_user_export(self):
        report = department_user_export(BytesIO(), DepartmentUser.objects.all())
        self.assertTrue(report.getbuffer().nbytes > 0)

    def test_user_account_export(self):
        report = user_account_export(BytesIO(), DepartmentUser.objects.all())
        self.assertTrue(report.getbuffer().nbytes > 0)

    def test_user_changes_export(self):
        # Generate some logs.
        baker.make(
            AscenderActionLog,
            _quantity=2,
            level="INFO",
            log=f"{self.user_permanent.email} {fake.text()}",
        )
        report = user_changes_export(BytesIO(), AscenderActionLog.objects.all())
        self.assertTrue(report.getbuffer().nbytes > 0)
