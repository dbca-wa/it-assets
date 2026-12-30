from datetime import datetime, timedelta
from random import Random
from uuid import uuid4

from django.test import TestCase, override_settings
from django.utils.crypto import get_random_string
from django.utils.html import escape
from django.utils.timezone import localtime as now
from model_bakery import baker

from assets.enum_library import Severity, SeverityMT, State, AssetSource
from assets.models import Asset, Vulnerability, Repository
from itassets.test_api import random_dbca_email
from itsystems.models import ITSystemRecord
from organisation.models import DepartmentUser


class AssetModelTestCase(TestCase):
    def setUp(self):
        self.asset1, self.asset2, self.asset3 = RandomAssetGenerator().generate(3)
        self.asset1.save()
        self.asset2.save()
        self.asset3.save()

    def test_add_tag(self):
        """
        validates that the add_tag function works as intended
        """

        # Basic Add
        self.asset1.add_tag("test_tag_1", "test_category")
        self.asset1.add_tag("test_tag_2", "test_category_2")
        self.asset1.save()
        self.assertEqual(len(self.asset1.tags.all()), 2)
        self.assertIn("test_tag_1", self.asset1.get_display_tags())
        self.assertIn("test_tag_2", self.asset1.get_display_tags())

        # Add tag with new value but existing category
        self.asset2.add_tag("new_tag_test", "test_category")
        self.asset2.save()
        self.assertEqual(len(self.asset2.tags.all()), 1)
        self.assertIn("new_tag_test", self.asset2.get_display_tags())
        self.assertIn("test_category", self.asset2.get_display_tags())

        # Add tag with existing value but new category
        self.asset3.add_tag("test_tag_1", "diff_category")
        self.asset1.add_tag("test_tag_1", "diff_category")
        self.asset1.save()
        self.asset3.save()
        self.assertEqual(len(self.asset3.tags.all()), 1)
        self.assertIn("test_tag_1", self.asset3.get_display_tags())
        self.assertIn("diff_category", self.asset3.get_display_tags())
        self.assertEqual(len(self.asset1.tags.all()), 3)
        self.assertIn("test_tag_1", self.asset1.get_display_tags())
        self.assertIn("diff_category", self.asset1.get_display_tags())

        # Add duplicate
        self.asset1.add_tag("test_tag_1", "test_category")
        self.asset1.save()
        self.assertEqual(len(self.asset1.tags.all()), 3)
        self.assertIn("test_tag_1", self.asset1.get_display_tags())
        self.assertIn("test_category", self.asset1.get_display_tags())
        self.assertIn("test_tag_2", self.asset1.get_display_tags())
        self.assertIn("test_category_2", self.asset1.get_display_tags())
        self.assertIn("diff_category", self.asset1.get_display_tags())

    def test_remove_tag(self):
        """
        Validates that the remove_tag function works as intended
        """

        # Remove existing
        self.asset1.add_tag("test_tag", "test_category")
        self.asset2.add_tag("test_tag", "test_category")
        self.asset1.save()
        self.asset2.save()
        self.assertEqual(len(self.asset1.tags.all()), 1)
        self.assertEqual(len(self.asset2.tags.all()), 1)
        self.asset1.remove_tag("test_tag", "test_category")
        self.asset1.save()
        self.assertEqual(len(self.asset1.tags.all()), 0)
        self.assertEqual(len(self.asset2.tags.all()), 1)

        # Remove non-existing tag
        self.asset2.remove_tag("no_tag", "no_category")
        self.asset2.save()
        self.assertEqual(len(self.asset2.tags.all()), 1)

        # Remove tag that the asset doesn't have
        self.asset1.add_tag("new_tag", "new_category")
        self.asset1.save()
        self.assertEqual(len(self.asset1.tags.all()), 1)
        self.asset2.remove_tag("new_tag", "new_category")
        self.asset2.save()
        self.assertEqual(len(self.asset2.tags.all()), 1)

        # Remove non-existent tag with existing category
        self.asset2.remove_tag("fake_tag", "test_category")
        self.asset2.save()
        self.assertEqual(len(self.asset2.tags.all()), 1)

        # Remove existing tag non-existing category
        self.asset2.remove_tag("test_tag", "fake_category")
        self.asset2.save()
        self.assertEqual(len(self.asset2.tags.all()), 1)

    def test_has_tag(self):
        """
        Validates that the has_tag function works as intended.
        """
        self.asset1.add_tag("test_tag_1", "test_category_1")
        self.asset1.add_tag("test_tag_2", "test_category_2")
        self.asset2.add_tag("test_tag_3", "test_category_3")
        self.asset1.save()
        self.asset2.save()

        # Has tag
        self.assertTrue(self.asset1.has_tag("test_tag_1", "test_category_1"))

        # Doesn't have tag
        self.assertFalse(self.asset1.has_tag("test_tag_3", "test_category_3"))
        self.assertFalse(self.asset1.has_tag("FAKE", "FAKE_CAT"))

        # has tag and has category, but not together
        self.assertFalse(self.asset1.has_tag("test_tag_2", "test_category_1"))

        # Doesn't have tag but has category
        self.assertFalse(self.asset1.has_tag("FAKE", "test_category_1"))

        # Doesn't have category, but has tag
        self.assertFalse(self.asset1.has_tag("test_tag_1", "FAKE"))

    def test_split_tenable_os_and_version(self):
        """
        validates that the __split_tenable_os_and_version function works as intended
        """
        # pattern x.x
        os = "Oracle Linux Server 9.8"
        os_2 = "Ubuntu 16.04.7 LTS (Xenial Xerus)"
        os, ver = self.asset1._Asset__split_tenable_os_and_version(os)
        self.assertEqual("Oracle Linux Server", os)
        self.assertEqual("9.8", ver)
        os, ver = self.asset1._Asset__split_tenable_os_and_version(os_2)
        self.assertEqual("Ubuntu", os)
        self.assertEqual("16.04.7", ver)

        # pattern x.x.x
        os = "macOS 15.7.1"
        os_2 = "Microsoft Windows Server 2012 R2 Standard 6.3.9600 0"
        os, ver = self.asset1._Asset__split_tenable_os_and_version(os)
        self.assertEqual("macOS", os)
        self.assertEqual("15.7.1", ver)
        os, ver = self.asset1._Asset__split_tenable_os_and_version(os_2)
        self.assertEqual("Microsoft Windows Server 2012 R2 Standard", os)
        self.assertEqual("6.3.9600", ver)

        # pattern x.x.x.x
        os = "Ubuntu 16.04.7.123451234 LTS (Xenial Xerus)"
        os, ver = self.asset1._Asset__split_tenable_os_and_version(os)
        self.assertEqual("Ubuntu", os)
        self.assertEqual("16.04.7", ver)

        # pattern .x & x.ABC
        os = "Linux Kernel 5.x on Red Hat Enterprise Linux"
        os_2 = "Linux Kernel .12 on Red Hat Enterprise Linux"
        os, ver = self.asset1._Asset__split_tenable_os_and_version(os)
        self.assertEqual("Linux Kernel 5.x on Red Hat Enterprise Linux", os)
        self.assertIsNone(ver)
        os, ver = self.asset1._Asset__split_tenable_os_and_version(os_2)
        self.assertEqual("Linux Kernel .12 on Red Hat Enterprise Linux", os)
        self.assertIsNone(ver)

        # pattern abc
        os = "Cisco Device"
        os_2 = "Microsoft Windows Server 2003 R2 Service Pack 2"
        os, ver = self.asset1._Asset__split_tenable_os_and_version(os)
        self.assertEqual("Cisco Device", os)
        self.assertIsNone(ver)
        os, ver = self.asset1._Asset__split_tenable_os_and_version(os_2)
        self.assertEqual("Microsoft Windows Server 2003 R2 Service Pack 2", os)
        self.assertIsNone(ver)

        # debian edge case
        os = "Debian GNU/Linux 11 (bullseye)"
        os, ver = self.asset1._Asset__split_tenable_os_and_version(os)
        self.assertEqual("Debian GNU/Linux", os)
        self.assertEqual("11", ver)

        # pattern abc.abc
        os = "macOS x.y.z"
        os_2 = "macOS x.y"
        os, ver = self.asset1._Asset__split_tenable_os_and_version(os)
        self.assertEqual("macOS x.y.z", os)
        self.assertIsNone(ver)
        os, ver = self.asset1._Asset__split_tenable_os_and_version(os_2)
        self.assertEqual("macOS x.y", os)
        self.assertIsNone(ver)

    def test_decommission(self):
        """
        Ensures that a non-force deletion decomissions an asset instead of deleting it.
        A decomissioned asset should have all related vulns deleted, and have effective_to set to the time of deletion.
        """
        # Add 2 tags
        self.asset1.add_tag(category="Example_cat", tag="Example_val")
        self.asset1.add_tag(category="Example_cat_2", tag="Example_val_2")
        self.assertTrue(self.asset1.has_tag(category="Example_cat", tag="Example_val"))
        self.assertTrue(self.asset1.has_tag(category="Example_cat_2", tag="Example_val_2"))
        self.assertEqual(len(self.asset1.tags.all()), 2)
        # Add 2 vulns - actionable critical
        vuln_1, vuln_2 = RandomVulnGenerator().generate(asset=self.asset1, generations=2)
        vuln_1.state = State.OPEN
        vuln_1.severity = Severity.CRITICAL
        vuln_1.severity_modification_type = SeverityMT.NONE
        vuln_1.save()
        vuln_2.state = State.OPEN
        vuln_2.severity = Severity.CRITICAL
        vuln_2.severity_modification_type = SeverityMT.NONE
        vuln_2.save()
        self.assertEqual(len(self.asset1.vulns.all()), 2)
        # "Delete" asset
        self.assertEqual(self.asset1.status, "Active")
        asset_1_pk = self.asset1.pk
        self.asset1.delete()
        self.assertEqual(self.asset1.status, "Decommissioned")
        # Assert that asset is only visible in the correct manager
        self.assertFalse(Asset.objects.filter(pk=asset_1_pk).exists())
        self.assertTrue(Asset.decommissioned.filter(pk=asset_1_pk).exists())
        self.assertTrue(Asset.all_states.filter(pk=asset_1_pk).exists())
        # Assert that tags were retained
        self.assertTrue(self.asset1.has_tag(category="Example_cat", tag="Example_val"))
        self.assertTrue(self.asset1.has_tag(category="Example_cat_2", tag="Example_val_2"))
        self.assertEqual(len(self.asset1.tags.all()), 2)
        # Assert that vulns were removed
        self.assertEqual(len(self.asset1.vulns.all()), 0)
        self.assertEqual(self.asset1.total_vulns, 0)
        self.assertEqual(self.asset1.total_active_vulns, 0)
        self.assertEqual(self.asset1.total_critical_vulns, 0)

    def test_update_from_raw_data(self):
        """
        Tests that update_from_raw_data behaves as expected
        """

        # Web app
        webapp_data = {
            "id": "webapp_id",
            "network": {
                "fqdns": ["example.dbca.wa.gov.au"],
            },
            "sources": [{"first_seen": "2025-05-31T12:00:02.328Z", "last_seen": "2026-09-17T16:00:10.488Z", "name": "WAS"}],
            "tags": [
                {"key": "Custodian", "value": "TST"},
                {"key": "Devices", "value": "Web App"},
            ],
            "types": ["webapp"],
        }

        self.asset1.update_from_raw_data(tenable_data=webapp_data)
        self.assertEqual(self.asset1.name, "example.dbca.wa.gov.au")
        self.assertTrue(self.asset1.has_tag(tag="TST", category="Custodian"))
        self.assertTrue(self.asset1.has_tag(tag="Web App", category="Devices"))
        self.assertEqual(self.asset1.last_synced.date(), now().date())
        self.assertEqual(len(self.asset1.tags.all()), 2)
        self.asset1.save()
        # Validates web app device tag auto-add
        webapp_data["tags"] = []
        self.asset1.update_from_raw_data(tenable_data=webapp_data)
        self.assertEqual(self.asset1.name, "example.dbca.wa.gov.au")
        self.assertTrue(self.asset1.has_tag(tag="Web App", category="Devices"))
        self.assertEqual(len(self.asset1.tags.all()), 1)

        server_data = {
            "id": "server_id",
            "network": {
                "fqdns": ["example-server-001.name.domain"],
                "hostnames": ["example-server-001.name.domain"],
            },
            "operating_systems": ["Oracle Linux 6.10", "Linux Kernel 3.8.13-118.19.7.el6uek.x86_64 on Oracle Linux Server release 6.10"],
            "sources": [{"first_seen": "2025-03-13T02:23:29.463Z", "last_seen": "2026-09-29T04:57:17.925Z", "name": "NESSUS_SCAN"}],
            "tags": [
                {"key": "Devices", "value": "Server"},
                {"key": "Custodian", "value": "TST2"},
            ],
            "types": ["host"],
        }

        self.asset2.update_from_raw_data(tenable_data=server_data)
        self.assertEqual(self.asset2.name, "example-server-001")
        self.assertTrue(self.asset2.has_tag(tag="TST2", category="Custodian"))
        self.assertTrue(self.asset2.has_tag(tag="Server", category="Devices"))
        self.assertEqual(self.asset2.os, "Oracle Linux")
        self.assertEqual(self.asset2.os_version, "6.10")

        # device
        user_device = {
            "agent_names": ["device-agent_name"],
            "id": "user_device_id",
            "network": {
                "hostnames": ["example-device-name"],
            },
            "operating_systems": ["Microsoft Windows 11 Enterprise 10.0.26200 0"],
            "sources": [{"first_seen": "2026-09-24T03:24:21.323Z", "last_seen": "2026-10-01T01:01:24.909Z", "name": "NESSUS_AGENT"}],
            "tags": [
                {"key": "Devices", "value": "User Device"},
            ],
            "types": ["host"],
        }

        self.asset3.update_from_raw_data(tenable_data=user_device)
        self.assertEqual(self.asset3.name, "example-device-name")
        self.assertTrue(self.asset3.has_tag(tag="User Device", category="Devices"))
        self.assertEqual(self.asset3.os, "Microsoft Windows 11 Enterprise")
        self.assertEqual(self.asset3.os_version, "10.0.26200")

        # Switch
        switch_data = {
            "id": "switch_id",
            "network": {
                "fqdns": ["example-switch.name.domain"],
            },
            "operating_systems": [
                "CISCO IOS 15\nCISCO IOS 12\nCisco IOS XE\nCISCO PIX",
                "CISCO IOS 12",
                "CISCO PIX",
                "Cisco IOS XE",
                "CISCO IOS 15",
            ],
            "sources": [{"first_seen": "2025-08-04T12:43:01.796Z", "last_seen": "2026-09-29T04:53:01.524Z", "name": "NESSUS_SCAN"}],
            "tags": [
                {"key": "Devices", "value": "Switch"},
            ],
            "types": ["host"],
        }

        self.asset1.update_from_raw_data(tenable_data=switch_data)
        self.assertEqual(self.asset1.name, "example-switch")
        self.assertEqual(self.asset1.os, "CISCO IOS 15\nCISCO IOS 12\nCisco IOS XE\nCISCO PIX")
        self.assertIsNone(self.asset1.os_version)
        self.assertTrue(self.asset1.has_tag(tag="Switch", category="Devices"))

        # Example of printer or other device
        other_data = {
            "id": "other_id",
            "operating_systems": ["XEROX"],
            "sources": [{"first_seen": "2026-04-29T04:41:22.032Z", "last_seen": "2026-09-30T03:10:24.967Z", "name": "NESSUS_SCAN"}],
            "tags": [
                {"key": "OS", "value": "Others"},
            ],
            "types": ["host"],
        }

        self.asset1.update_from_raw_data(tenable_data=other_data)
        self.assertIsNone(self.asset1.name)
        self.assertEqual(self.asset1.os, "XEROX")
        self.assertIsNone(self.asset1.os_version)
        self.assertTrue(self.asset1.has_tag(tag="Others", category="OS"))

        # empty data test
        empty_data = {
            "id": "other_id",
            "sources": [{"first_seen": "2026-04-29T04:41:22.032Z", "last_seen": "2026-09-30T03:10:24.967Z", "name": "NESSUS_SCAN"}],
        }
        self.asset1.update_from_raw_data(tenable_data=empty_data)
        self.assertEqual(self.asset1.last_synced.date(), now().date())
        self.assertEqual(self.asset1.get_display_tags(), "")
        self.assertEqual(self.asset1.asset_type, "")
        self.assertEqual(self.asset1.custodian, "")
        self.assertIsNone(self.asset1.os_version)
        self.assertIsNone(self.asset1.os)
        self.assertEqual(self.asset1.operating_systems, "")
        self.assertIsNone(self.asset1.name)

        # Empty data, but in terms of empty arrays
        empty_array_data = {
            "id": "other_id",
            "operating_systems": ["", None],
            "sources": [{"first_seen": "2026-04-29T04:41:22.032Z", "last_seen": "2026-09-30T03:10:24.967Z", "name": "NESSUS_SCAN"}],
            "tags": [],
            "types": [],
        }
        self.asset1.update_from_raw_data(tenable_data=empty_array_data)
        self.assertEqual(self.asset1.last_synced.date(), now().date())
        self.assertEqual(self.asset1.get_display_tags(), "")
        self.assertEqual(self.asset1.asset_type, "")
        self.assertEqual(self.asset1.custodian, "")
        self.assertIsNone(self.asset1.os_version)
        self.assertIsNone(self.asset1.os)
        self.assertEqual(self.asset1.operating_systems, "")
        self.assertIsNone(self.asset1.name)

    @override_settings(ORGANISATION_REPOSITORY_PREFIXES=["https://github.com/abc/", "https://github.com/123/"])
    def test_update_from_raw_data_image(self):
        # Init relevant data for testing
        repo_name = get_random_string(20)
        digest = get_random_string(20)
        creation_time = now() - timedelta(days=20)
        sync_time = now() - timedelta(hours=5)
        last_scan_time = now() - timedelta(days=2)
        repo_owner = "abc"
        repo_high_priority = f"https://github.com/{repo_owner}/{repo_name}"
        repo_low_priority = f"https://github.com/123{get_random_string(3)}/{get_random_string(20)}"
        data = {
            "Clusters": [{"Name": get_random_string(20)}],
            "CreationTime": datetime_to_iso_utc(creation_time),
            "Digest": f"sha256:{digest}",
            "Id": f"ab/ghcr.io/{repo_owner}/{repo_name}/sha256:{digest}",
            "ImageLabels": [
                {"Key": "com.azure.dev.image.build.repository.uri", "Value": repo_low_priority},
                {"Key": "org.opencontainers.image.source", "Value": repo_high_priority},
            ],
            "Labels": ["OS End-of-Life", "OS Unpatched"],
            "Name": f"ghcr.io/{repo_owner}/{repo_name}:12-5.6",
            "OperatingSystem": "Debian 11.11",
            "OperatingSystemType": "Linux",
            "Repository": None,
            "RepositoryUri": f"ghcr.io/{repo_owner}/{repo_name}",
            "SyncTime": datetime_to_iso_utc(sync_time),
            "Tags": [],
            "Type": "ContainerImage",
            "Used": True,
            "VirtualMachines": [{"Name": get_random_string(20)}],
            "VulnerabilityScanTime": datetime_to_iso_utc(last_scan_time),
        }
        self.asset1.tags.clear()

        # Run the update
        self.asset1.update_from_raw_data(data)

        # Validate that all fields are accurately populated for images
        self.assertEqual(self.asset1.source, AssetSource.CLOUD_SECURITY)
        self.assertTrue(self.asset1.has_tag(category="Devices", tag="Container Image"))
        self.assertTrue(self.asset1.has_tag(category="SEoL", tag="Image SEoL"))
        self.assertTrue(self.asset1.has_tag(category="SEoL", tag="Linux SEoL"))
        self.assertTrue(self.asset1.has_tag(category="Image Label", tag="OS End-of-Life"))
        self.assertTrue(self.asset1.has_tag(category="Image Label", tag="OS Unpatched"))
        self.assertTrue(self.asset1.has_tag(tag="Linux", category="OS"))
        self.assertEqual(self.asset1.os, "Debian")
        self.assertEqual(self.asset1.os_version, "11.11")
        self.assertEqual(self.asset1.name, f"ghcr.io/{repo_owner}/{repo_name}:12-5.6")
        self.assertEqual(self.asset1.repository.url, repo_high_priority)
        self.assertEqual(datetime_to_iso_utc(self.asset1.first_seen), datetime_to_iso_utc(creation_time + timedelta(hours=8)))
        self.assertEqual(datetime_to_iso_utc(self.asset1.last_seen), datetime_to_iso_utc(sync_time + timedelta(hours=8)))

    @override_settings(ORGANISATION_REPOSITORY_PREFIXES=["https://github.com/abc/", "https://github.com/123/"])
    def test_assign_repository_from_tenable_data(self):
        """
        Validates that __assign_repository_from_tenable_data accurately creates and/ or assigns repos.
        """
        # Init relevant data for testing
        repo_high_priority = f"https://github.com/abc/{get_random_string(20)}"
        repo_low_priority = f"https://github.com/123{get_random_string(3)}/{get_random_string(20)}"

        # Initializes asset as container image and saves image labels
        data = {
            "ImageLabels": [
                {"Key": "com.azure.dev.image.build.repository.uri", "Value": repo_low_priority},
                {"Key": "org.opencontainers.image.source", "Value": repo_high_priority},
            ]
        }
        self.asset1.tenable_data = data
        self.asset1.source = AssetSource.CLOUD_SECURITY
        self.asset1.tags.clear()
        self.asset1.add_tag(tag="Image Container", category="Devices")

        # Assigns repository
        self.asset1._Asset__assign_repository_from_tenable_data()
        self.asset1.save()

        # Tests that repository was successfully created and assigned
        repos = Repository.objects.all()
        self.assertEqual(repos.count(), 1)
        self.assertTrue(repos.filter(url=repo_high_priority).exists())
        self.assertNotEqual(self.asset1.repository, None)
        self.assertEqual(self.asset1.repository.url, repo_high_priority)

        # Sets asset 1's repository to have it's IT System, then sets asset 2 to use it's repo
        self.asset1.repository.it_system = self.asset1.systems.first()
        self.asset1.repository.save()
        data = {
            "ImageLabels": [
                {
                    "Key": "source_blah",  # tests skipping invalid sources
                    "Value": repo_low_priority,
                },
                {
                    "Key": "com.azure.dev.image.build.repository.uri",  # tests usage of lower priority sources
                    "Value": repo_high_priority,  #
                },
            ]
        }
        self.asset2.tenable_data = data
        self.asset2.source = AssetSource.CLOUD_SECURITY
        self.asset2.tags.clear()
        self.asset2.add_tag(tag="Image Container", category="Devices")
        self.asset2._Asset__assign_repository_from_tenable_data()
        self.asset2.save()

        # Assert that no new repo was created, and that asset 2 changed to match asset1's system
        repos = Repository.objects.all()
        self.assertEqual(repos.count(), 1)
        self.assertTrue(repos.filter(url=repo_high_priority).exists())
        self.assertEqual(self.asset1.systems.first(), self.asset2.systems.first())


class VulnerabilityModelTestCase(TestCase):
    def test_update_from_raw_vuln_data(self):
        gen = RandomAssetGenerator()
        asset1, asset2 = gen.generate(2)

        # Sample tenable vulnerability with random data
        raw = {
            "port": {"port": 1, "protocol": "TCP"},
            "scan": {
                "uuid": "example_scan_uuid",
                "target": "1.1.1.1",
                "started_at": "2026-10-09T10:02:28.348Z",
                "schedule_uuid": "example_schedule_uuid",
            },
            "asset": {
                "fqdn": "test_asset.example.domain",
                "ipv4": "1.2.3.4",
                "uuid": asset1.tenable_id,
                "tracked": True,
                "hostname": "test_asset",
                "bios_uuid": "example_bios_uuid",
                "agent_uuid": "example_agent_uuid",
                "network_id": "0000000000000000",
                "device_type": "general-purpose",
                "mac_address": "01:02:03:04:05",
                "netbios_name": "TEST_ASSET",
                "last_scan_target": "10.6.20.16",
                "operating_system": ["Microsoft Windows Server 2019 Standard 10.0.17763 0"],
                "last_authenticated_results": "2026-10-09T11:03:02.078Z",
            },
            "state": "OPEN",
            "output": "example plugin output",
            "plugin": {
                "id": 1234,
                "cpe": ["cpename"],
                "name": "plugin name example",
                "type": "local",
                "xrefs": [],
                "family": "Windows",
                "version": "1.12",
                "see_also": ["http://www.nessus.org/random_url"],
                "solution": "this is an example solution",
                "synopsis": "This is an example synopsis",
                "family_id": 1,
                "has_patch": False,
                "cvss_vector": {
                    "raw": "raw/vector:/thingy",
                    "access_vector": "Local",
                    "authentication": "None required",
                    "integrity_impact": "Complete",
                    "access_complexity": "Low",
                    "availability_impact": "Complete",
                    "confidentiality_impact": "Complete",
                },
                "description": "example plugin description",
                "in_the_news": False,
                "risk_factor": "high",
                "cvss3_vector": {
                    "raw": "blahblahblah",
                    "access_vector": "Local",
                    "integrity_impact": "High",
                    "access_complexity": "Low",
                    "availability_impact": "High",
                    "confidentiality_impact": "High",
                },
                "has_workaround": False,
                "cvss_base_score": 7.2,
                "cvss3_base_score": 8.4,
                "publication_date": "2013-03-06T00:00:00Z",
                "exploit_available": False,
                "modification_date": "2025-03-14T00:00:00Z",
                "checks_for_malware": False,
                "exploited_by_nessus": False,
                "cvss_temporal_vector": {},
                "exploited_by_malware": False,
                "cvss3_temporal_vector": {},
                "unsupported_by_vendor": False,
                "exploit_framework_core": False,
                "exploit_framework_canvas": False,
                "checks_for_default_account": False,
                "exploit_framework_d2_elliot": False,
                "exploit_framework_exploithub": False,
                "exploit_framework_metasploit": False,
                "vpr": {
                    "drivers": {
                        "age_of_vuln": {"lower_bound": 60, "upper_bound": 230},
                    },
                },
            },
            "source": "AGENT",
            "indexed": "2026-10-09T11:13:38.924904Z",
            "severity": "high",
            "finding_id": "random_finding_id",
            "last_found": "2026-10-09T11:03:02.078Z",
            "first_found": "2025-03-13T02:23:29.463Z",
            "severity_id": 3,
            "severity_default_id": 3,
            "severity_modification_type": "NONE",
        }

        # Add the vuln
        asset1.update_from_raw_data(vuln_data=[raw])

        # ===========================================
        #               General Tests
        # ============================================
        new_vuln = asset1.get_active_vulns().first()
        # Top level tests
        self.assertEqual(new_vuln.finding_id, raw["finding_id"])
        # Plugin test
        self.assertEqual(new_vuln.cvss3_base_score, raw["plugin"]["cvss3_base_score"])
        # Vuln Age test
        self.assertEqual(new_vuln.vuln_age, "60-230 days")
        # date conversion test
        self.assertEqual(new_vuln.first_found, datetime.fromisoformat(raw["first_found"]))
        # Choice value tests
        self.assertEqual(new_vuln.get_severity_display(), "High")
        self.assertEqual(new_vuln.severity, Severity.HIGH)
        self.assertEqual(new_vuln.get_severity_modification_type_display(), "None")
        self.assertEqual(new_vuln.severity_modification_type, SeverityMT.NONE)
        self.assertEqual(new_vuln.get_state_display(), "Open")
        self.assertEqual(new_vuln.state, State.OPEN)

        # ==============================================
        #          Stat & vuln assignment tests
        # ===============================================

        # Adding critical vuln - should bump both total and critical stats
        # Also bundles in new vuln age test value
        raw["severity_id"] = Severity.CRITICAL
        raw["plugin"]["vpr"]["drivers"]["age_of_vuln"]["lower_bound"] = 800

        # Runs it twice to test update vs replacement
        asset1.update_from_raw_data(vuln_data=[raw, raw])

        # Test that a new vuln wasn't added, just reclassified to critical
        self.assertEqual(asset1.total_critical_vulns, 1)
        self.assertEqual(asset1.total_active_vulns, 1)
        self.assertEqual(len(Vulnerability.objects.all()), 1)
        self.assertEqual(asset1.vulns.count(), 1)
        self.assertEqual(len(asset1.get_active_vulns()), 1)
        self.assertEqual(len(Vulnerability.objects.all()), 1)
        self.assertTrue(asset1.has_vuln(finding_id=raw["finding_id"]))

        # age of vuln alt value check
        new_vuln = asset1.get_active_vulns().first()
        self.assertEqual(new_vuln.vuln_age, "More than 730 days")

        # Adding 3 non-active vulns - shouldn't impact the active count, but should impact the general count
        raw["finding_id"] = "different_finding_id"
        raw["state"] = "FIXED"
        asset1.update_from_raw_data(vuln_data=[raw])
        raw["finding_id"] = "even_more_different_finding_id"
        raw["state"] = "OPEN"
        raw["severity_id"] = Severity.INFO
        asset1.update_from_raw_data(vuln_data=[raw])
        raw["finding_id"] = "extremely_diff_finding_id"
        raw["severity_id"] = Severity.CRITICAL
        raw["severity_modification_type"] = "ACCEPTED"
        asset1.update_from_raw_data(vuln_data=[raw])

        # Verifies that all 3 vulns were added, but only 1 vuln is active + critical
        self.assertEqual(asset1.total_active_critical_vulns, 1)
        self.assertEqual(asset1.total_active_vulns, 1)
        self.assertEqual(asset1.total_vulns, 2)
        self.assertEqual(len(Vulnerability.objects.all()), 4)
        self.assertEqual(asset1.vulns.all().count(), 4)
        self.assertEqual(len(asset1.get_active_vulns()), 1)

        # has_vuln check
        self.assertTrue(asset1.has_vuln(finding_id="different_finding_id"))
        self.assertTrue(asset1.has_vuln(finding_id="even_more_different_finding_id"))
        self.assertTrue(asset1.has_vuln(finding_id="extremely_diff_finding_id"))
        self.assertTrue(asset1.has_vuln(finding_id="random_finding_id"))

        # remove vuln check & refresh stats check
        asset1.remove_vuln(finding_id="random_finding_id", refresh_stats=True)
        self.assertEqual(asset1.total_active_critical_vulns, 0)
        self.assertEqual(asset1.total_critical_vulns, 1)
        self.assertEqual(asset1.total_active_vulns, 0)
        self.assertEqual(asset1.total_vulns, 1)
        self.assertEqual(asset1.vulns.all().count(), 3)

    def test_update_from_raw_data_image(self):
        """Tests updating the raw data using cloud security findings"""
        # generate asset for testing
        gen = RandomAssetGenerator()
        (asset1,) = gen.generate(1)
        asset1.source = AssetSource.CLOUD_SECURITY
        asset1.add_tag(tag="Container Image", category="Devices")
        asset1.save()

        # Set vuln fields and data
        finding_id = "finding_id_1"
        context = "This is a string that describes the context of the whole vulnerability"
        description = "This is a string that describes the exact vulnerability"
        label_EOL = "OS End-of-Life"
        label_unpatched = "OS Unpatched"
        policy_id = "policy_id_1"
        policy_name = "This is the policy name"
        policy_description = "This is the description of the policy that detects findings within images"
        policy_category = "This is the policy category"
        remediation_steps = "These are the steps the user should take to solve the issue"
        severity = "Medium"
        status = "Open"
        substatus = "Reopened"
        creation_time = datetime_to_iso_utc(now() - timedelta(days=30))
        vuln_scan_time = datetime_to_iso_utc(now() - timedelta(days=6))
        status_update_time = datetime_to_iso_utc((now() - timedelta(days=13)).date())
        cves = [
            "CVE-1900-12345",
            "CVE-1900-56677",
            "CVE-1900-50500",
            "CVE-1900-03939",
            "CVE-1900-93939",
            "CVE-1900-45454",
        ]

        vuln = {
            "Context": context,
            "CreationTime": creation_time,
            "Description": description,
            "Id": finding_id,
            "Labels": [
                label_EOL,
                label_unpatched,
            ],
            "Policy": {"Category": policy_category, "Description": policy_description, "Id": policy_id, "Name": policy_name},
            "Remediation": {"Console": {"Steps": remediation_steps}},
            "Severity": severity,
            "Status": status,
            "StatusUpdateTime": status_update_time,
            "SubStatus": substatus,
            "Vulnerabilities": cves,
            "VulnerabilityScanTime": vuln_scan_time,
        }

        # update asset_1
        asset1.update_from_raw_data(vuln_data=[vuln])

        # Assert variables matchted to vuln_management fields as intended
        self.assertEqual(asset1.vulns.count(), 1)
        vuln1 = asset1.vulns.first()
        self.assertEqual(vuln1.finding_id, f"{finding_id}_{asset1.tenable_id}")
        self.assertEqual(vuln1.state, State.REOPENED)
        self.assertEqual(vuln1.severity_modification_type, SeverityMT.NONE)
        self.assertEqual(vuln1.severity, Severity.MEDIUM)
        self.assertEqual(vuln1.output, description)
        self.assertEqual(vuln1.cve, ", ".join(cves))
        self.assertTrue(vuln1.has_patch)
        self.assertEqual(datetime_to_iso_utc(vuln1.first_found - timedelta(hours=8)), creation_time)
        self.assertEqual(vuln1.last_fixed, None)
        self.assertEqual(datetime_to_iso_utc(vuln1.last_found - timedelta(hours=8)), vuln_scan_time)
        self.assertEqual(datetime_to_iso_utc(vuln1.resurfaced_date - timedelta(hours=8)), status_update_time)
        self.assertEqual(vuln1.plugin_id, policy_id)
        self.assertEqual(vuln1.plugin_description, policy_description)
        self.assertEqual(vuln1.plugin_family, policy_category)
        self.assertEqual(vuln1.plugin_name, policy_name)
        self.assertEqual(vuln1.solution, remediation_steps)
        self.assertEqual(vuln1.plugin_output, policy_name)

        # Test ignored status
        vuln["Status"] = "Ignored"
        vuln["SubStatus"] = None
        asset1.update_from_raw_data(vuln_data=[vuln])
        self.assertEqual(asset1.vulns.count(), 1)
        vuln1 = asset1.vulns.first()
        self.assertEqual(vuln1.finding_id, f"{finding_id}_{asset1.tenable_id}")
        self.assertEqual(vuln1.severity_modification_type, SeverityMT.ACCEPTED)
        self.assertEqual(vuln1.state, State.OPEN)
        self.assertEqual(vuln1.last_fixed, None)
        self.assertEqual(vuln1.resurfaced_date, None)

        # Test closed status
        vuln["Status"] = "Closed"
        asset1.update_from_raw_data(vuln_data=[vuln])
        self.assertEqual(asset1.vulns.count(), 1)
        vuln1 = asset1.vulns.first()
        self.assertEqual(vuln1.finding_id, f"{finding_id}_{asset1.tenable_id}")
        self.assertEqual(vuln1.severity_modification_type, SeverityMT.NONE)
        self.assertEqual(vuln1.state, State.FIXED)
        self.assertEqual(datetime_to_iso_utc(vuln1.last_fixed - timedelta(hours=8)), status_update_time)
        self.assertEqual(vuln1.resurfaced_date, None)

    def test_vuln_properties(self):
        """
        Validates that vuln property fields retrieve data accurately.
        Only tests property fields that have some level of logic that isn't just a plugin retrieval wrapper.
        """

        # Generate 2 random vulns attached to a generated asset.
        # - vuln 1 is fully populated, vuln 2 is filled with None values
        gen = RandomVulnGenerator()
        (vuln1,) = gen.generate(generations=1, asset=RandomAssetGenerator().generate()[0])
        (vuln2,) = gen.generate(generations=1, asset=vuln1.asset, empty=True)

        # Test asset related properties
        self.assertEqual(vuln1.asset_name, vuln1.asset.name)
        self.assertEqual(vuln1.ipv4_addresses, vuln1.asset.ipv4s)
        self.assertEqual(vuln1.operating_systems, vuln1.asset.operating_systems)

        # Plugin related properties
        # cve
        self.assertEqual(vuln1.cve, ", ".join(vuln1.plugin["cve"]))
        # patch publication date
        self.assertEqual(vuln1.patch_publication_date, datetime.fromisoformat(vuln1.plugin["patch_publication_date"]).date())
        # vuln age
        va_obj = vuln1.plugin["vpr"]["drivers"]["age_of_vuln"]
        if va_obj["lower_bound"] >= 730:
            age_str = "More than 730 days"
        else:
            age_str = f"{va_obj['lower_bound']}-{va_obj['upper_bound']} days"
        self.assertEqual(vuln1.vuln_age, age_str)
        # vuln age in days
        self.assertEqual(vuln1.age_in_days, (now() - vuln1.first_found).days)

        # Summary verification
        def assert_in_summary(field, vuln):
            """Checks that field is in both summary properties"""
            # html_summary escapes payload values, summary does not.
            self.assertIn(escape(str(field)), vuln.html_summary)
            self.assertIn(str(field), vuln.summary)

        assert_in_summary(field=vuln1.asset_name, vuln=vuln1)
        assert_in_summary(field=vuln1.get_severity_display(), vuln=vuln1)
        assert_in_summary(field=vuln1.get_state_display(), vuln=vuln1)
        assert_in_summary(field=vuln1.get_severity_modification_type_display(), vuln=vuln1)
        assert_in_summary(field=vuln1.first_found.strftime("%d/%m/%Y, %H:%M"), vuln=vuln1)
        assert_in_summary(field=vuln1.last_found.strftime("%d/%m/%Y, %H:%M"), vuln=vuln1)
        assert_in_summary(field=vuln1.age_in_days, vuln=vuln1)
        assert_in_summary(field=vuln1.plugin_name, vuln=vuln1)
        assert_in_summary(field=vuln1.plugin_output, vuln=vuln1)
        assert_in_summary(field=vuln1.solution, vuln=vuln1)

        # Test asset related properties
        self.assertEqual(vuln2.asset_name, vuln2.asset.name)
        self.assertEqual(vuln2.ipv4_addresses, vuln2.asset.ipv4s)
        self.assertEqual(vuln2.operating_systems, vuln2.asset.operating_systems)

        # Plugin related properties
        self.assertEqual(vuln2.cve,"")
        self.assertIsNone(vuln2.patch_publication_date)
        self.assertIsNone(vuln2.vuln_age)
        self.assertIsNone(vuln2.age_in_days)


class RandomVulnGenerator:
    rand = Random()
    tenable_id_inc = 0

    def generate(self, asset: Asset, generations: int = 1, empty: bool = False) -> tuple[Vulnerability]:
        """
        generates a tuple of mock vulnerability objects. If empty is set to true it generates a vuln filled with none or empty values where possible.
        """
        if empty:
            return tuple([self.__create_empty(asset) for i in range(generations)])

        else:
            return tuple([self.__create(asset, self.rand) for i in range(generations)])

    def __create(self, asset: Asset, rand: Random):
        self.tenable_id_inc += 1
        return baker.make(
            Vulnerability,
            asset=asset,
            output=get_random_string(50),
            plugin={
                "cve": [get_random_string(20), get_random_string(20), get_random_string(20)],
                "cvss3_base_score": round(rand.uniform(0.0, 10.0), 1),
                "exploitability_ease": get_random_string(20),
                "exploited_by_malware": rand.choice([True, False]),
                "exploited_by_nessus": rand.choice([True, False]),
                "has_patch": rand.choice([True, False]),
                "patch_publication_date": (now() - timedelta(days=rand.randint(0, 30), hours=rand.randint(-24, 0))).isoformat(),
                "description": get_random_string(30),
                "family": get_random_string(10),
                "id": get_random_string(10),
                "name": f"{get_random_string(10)}_{self.tenable_id_inc}",  # ensures that plugin name is unique (helps with admin testing)
                "synopsis": get_random_string(30),
                "solution": get_random_string(30),
                "vpr": {
                    "drivers": {
                        "age_of_vuln": {
                            "lower_bound": rand.randint(0, 731),
                            "upper_bound": rand.randint(0, 731),
                        },
                    },
                },
                "workaround": get_random_string(30),
            },
            port={
                "port": rand.randint(0, 150),
                "protocol": rand.choice(["TCP", "UDP"]),
            },
            scan={
                "schedule_uuid": get_random_string(30),
                "started_at": (now() - timedelta(days=rand.randint(0, 30), hours=rand.randint(-24, 0))).isoformat(),
                "target": f"{rand.randint(0, 255)}.{rand.randint(0, 255)}.{rand.randint(0, 255)}.{rand.randint(0, 255)}",
                "uuid": get_random_string(30),
            },
            recast_reason=get_random_string(20),
            recast_rule_uuid=get_random_string(20),
            severity=rand.randint(0, 4),
            severity_default=rand.randint(0, 4),
            severity_modification_type=rand.choice(list(SeverityMT.LOOKUP.values())),
            first_found=(now() - timedelta(days=rand.randint(0, 30), hours=rand.randint(-24, 0))).replace(microsecond=0),
            last_found=(now() - timedelta(days=rand.randint(0, 30), hours=rand.randint(-24, 0))).replace(microsecond=0),
            last_fixed=(now() - timedelta(days=rand.randint(0, 30), hours=rand.randint(-24, 0))).replace(microsecond=0),
            indexed=(now() - timedelta(days=rand.randint(0, 30), hours=rand.randint(-24, 0))).replace(microsecond=0),
            state=rand.choice(list(State.LOOKUP.values())),
            source=get_random_string(10),
            finding_id=f"FINDING_ID_{self.tenable_id_inc}",
            resurfaced_date=(now() - timedelta(days=rand.randint(0, 30))).date(),
            time_taken_to_fix=rand.randint(0, 100000),
            software_vulns=[],
            raw_vuln_data={},
        )

    def __create_empty(self, asset: Asset):
        self.tenable_id_inc += 1
        return baker.make(
            Vulnerability,
            asset=asset,
            finding_id=self.tenable_id_inc,
            output=None,
            plugin={},
            port={},
            scan={},
            recast_reason=None,
            recast_rule_uuid=None,
            severity=None,
            severity_default=None,
            severity_modification_type=None,
            first_found=None,
            last_found=None,
            last_fixed=None,
            indexed=None,
            state=None,
            source=None,
            resurfaced_date=None,
            time_taken_to_fix=None,
            software_vulns=[],
            raw_vuln_data={},
        )


class RandomAssetGenerator:
    tenable_id_inc = 0
    rand = Random()

    def __create(self, rand: Random):
        self.tenable_id_inc += 1
        asset = baker.make(
            Asset,
            tenable_id=f"TENABLE_ID_{self.tenable_id_inc}",
            name=get_random_string(20),
            os=rand.choice(("Windows", "Linux", "MacOS", "Other")),
            os_version=get_random_string(5),
            description=rand.choice(("16", "24.04", "10.1.8", "0.0.1")),
            repository=None,
            first_seen=now() - timedelta(days=rand.randint(0, 30), hours=rand.randint(-24, 0)),
            last_seen=now() - timedelta(days=rand.randint(0, 30), hours=rand.randint(-24, 0)),
            total_vulns=0,
            total_active_vulns=0,
            total_critical_vulns=0,
            total_active_critical_vulns=0,
            source=AssetSource.UNKNOWN,
        )
        asset.contacts.add(baker.make(DepartmentUser, email=random_dbca_email))
        asset.systems.add(baker.make(ITSystemRecord, system_id=uuid4().hex, name=f"System {uuid4().hex[:8]}"))
        return asset

    def generate(self, generations: int = 1) -> tuple[Asset]:
        return tuple([self.__create(self.rand) for i in range(generations)])


def datetime_to_iso_utc(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")
