from __future__ import annotations

import re
from datetime import date, datetime

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import JSONField
from django.template.defaultfilters import linebreaksbr
from django.utils.html import format_html
from django.utils.timezone import localtime as now
from github import Github

from dbca_utils.models import ActiveMixin
from assets.enum_library import Severity, SeverityMT, State, AssetSource
from itsystems.models import ITSystemRecord, Project
from organisation.models import DepartmentUser


class ActiveManager(models.Manager):
    """Automatically filters for active assets only"""

    def get_queryset(self):
        return super().get_queryset().filter(effective_to=None)


class DecommissionedManager(models.Manager):
    """Automatically filters for Decommissioned assets only"""

    def get_queryset(self):
        return super().get_queryset().filter(effective_to__isnull=False)


class AssetTagCategory(models.Model):
    """
    Represents an arbitrary category for 1 or more asset tags
    """

    class Meta:
        verbose_name = "Tag"
        verbose_name_plural = "Tags"

    name = models.CharField(max_length=255, unique=True, verbose_name="Name")

    @classmethod
    def get_default_pk(cls) -> int:
        return AssetTagCategory.objects.get_or_create(name="Misc.")[0].pk

    def number_of_values(self) -> int:
        return self.tag_values.all().count()

    def __str__(self) -> str:
        return self.name


class AssetTag(models.Model):
    """
    Represents an asset tag value under a given tag category
    """

    class Meta:
        verbose_name = "Tag Value"
        verbose_name_plural = "Tag Values"
        # Forces tags to be unique within their own category
        constraints = [models.UniqueConstraint(fields=["name", "category"], name="unique_tag")]

    name = models.CharField(max_length=255, verbose_name="Name")
    category = models.ForeignKey(
        AssetTagCategory,
        on_delete=models.CASCADE,
        default=AssetTagCategory.get_default_pk,
        related_name="tag_values",
        verbose_name="Tag Category",
        help_text="Tag Category",
    )

    def number_of_tagged_assets(self) -> int:
        return self.tagged_assets.all().count()

    def __str__(self) -> str:
        return f"{self.category.name}: {self.name}"


class Asset(ActiveMixin):
    """
    Represents a physical or digital asset owned by the organisation.
    IE; a server, a user device, a web app, etc
    """

    objects = ActiveManager()  # Defaults to active only
    decommissioned = DecommissionedManager()  # Shows decommissioned only
    all_states = models.Manager()  # Shows all

    class Meta(ActiveMixin.Meta):
        verbose_name = "Asset"
        verbose_name_plural = "Assets"
        indexes = [
            models.Index(fields=["effective_to", "-total_active_vulns", "-total_critical_vulns", "name"], name="admin_default_index"),
            models.Index(fields=["-total_active_vulns", "-total_critical_vulns", "name"], name="api_default_index"),
            models.Index(fields=["effective_to"], name="status_index"),
            models.Index(fields=["name"], name="name_index"),
            models.Index(fields=["last_seen"], name="last_seen_index"),
        ]
    # Choices for asset source
    SOURCE_CHOICES = {
        AssetSource.VULN_MANAGEMENT: "Tenable Vuln Management",
        AssetSource.CLOUD_SECURITY: "Tenable Cloud Security",
        AssetSource.ADMIN: "IT Assets Admin",
        AssetSource.UNKNOWN: "Unknown"
    }

    tenable_id = models.CharField(max_length=255, unique=True, verbose_name="tenable_id", editable=False)
    name = models.CharField(max_length=255, unique=False, null=True, blank=True, verbose_name="Name")
    source = models.PositiveSmallIntegerField(choices=SOURCE_CHOICES, verbose_name="Asset Source",help_text="Data source of this asset", default=AssetSource.UNKNOWN)
    aliases = models.JSONField(verbose_name="Alternate names", default=list, null=True, blank=True, editable=False)
    description = models.TextField(null=True, blank=True, verbose_name="Description")
    notes = models.TextField(null=True, blank=True, verbose_name="Notes")
    contacts = models.ManyToManyField(
        DepartmentUser,
        blank=True,
        verbose_name="Contacts",
        related_name="asset_contact_of",
        help_text="The department user(s) to contact for a technical request",
    )
    systems = models.ManyToManyField(
        ITSystemRecord,
        blank=True,
        verbose_name="Associated IT Systems",
        related_name="related_assets",
        help_text="IT Systems associated with this asset",
    )    
    repository = models.ForeignKey(
        "Repository",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        verbose_name="Associated code repository",
        related_name="related_repository",
        help_text="Code repository associated with this asset",
    )
    os = models.CharField(
        max_length=255,
        verbose_name="Primary OS",
        null=True,
        blank=True
        )
    os_version = models.CharField(
        max_length=255,
        verbose_name="Primary OS Version",
        null=True,
        blank=True,
        validators=[
            RegexValidator(
                regex=r"^(?:$|(?:(\d+)\.)?(?:(\d+)\.)?(\d+))$",
                message="Invalid OS Version formatting. Please use format Int[.Int[.Int]], ie; '24.04', '12.6.03', etc).",
                code="invalid_os_version",
            )
        ],
    )
    os_list = models.JSONField(default=list, null=True, blank=True)
    ipv4_list = models.JSONField(default=list, null=True, blank=True)
    first_seen = models.DateTimeField(
        verbose_name="First Seen",
        help_text="First time this asset was seen by Tenable",
        null=True,
        blank=True,
    )
    last_seen = models.DateTimeField(
        verbose_name="Last Seen",
        help_text="Last time this asset was seen by Tenable",
        null=True,
        blank=True,
    )
    last_synced = models.DateTimeField(
        verbose_name="Last Synced",
        help_text="Last time this asset was synchronised to Tenable",
        null=True,
        blank=True
    )
    last_modified = models.DateTimeField(auto_now=True, verbose_name="Last Modified")
    tenable_data = models.JSONField(
        default=dict,
        null=True,
        blank=True,
    )
    tags = models.ManyToManyField(AssetTag, blank=True, verbose_name="Tags", related_name="tagged_assets", help_text="Tenable Tags")

    # Cached during every sync for better load performance and to enable admin ordering
    # the use-case doesn't include manually adding or deleting vulns, so this should be fine
    total_vulns = models.IntegerField(null=True, blank=True, verbose_name="Total Vulns", default=0)
    total_active_vulns = models.IntegerField(null=True, blank=True, verbose_name="Total Active Vulns", default=0)
    total_critical_vulns = models.IntegerField(null=True, blank=True, verbose_name="Total Critical Vulns", default=0)

    def delete(self, *args, **kwargs):
        """removes all vulns, then decomissions the system if true, else hard deletes it"""
        self.vulns.all().delete()
        self.__refresh_vuln_stats()
        return super().delete(*args, **kwargs)

    @property
    def status(self) -> str:
        return "Active" if self.is_active() else "Decommissioned"

    @property
    def asset_contacts(self) -> str:
        """Provides a string representation of all contacts"""
        return ", ".join([str(c) for c in self.contacts.all()])

    @property
    def associated_systems(self) -> str:
        """Provides a string representation of all associated IT Systems"""
        return ", ".join([str(s) for s in self.systems.all().order_by("system_id")])

    @property
    def projects(self):
        """Provides all associated Projects"""
        return Project.objects.filter(systems__in=self.systems.all()).order_by("id")

    @property
    def associated_projects(self) -> str:
        """Provides a string representation of all associated Projects"""
        return ", ".join([str(s) for s in self.projects])

    @property
    def operating_system(self) -> str:
        """Provides a combined 'OS - Version' string for display"""
        displayString = self.os or ""
        if self.os_version:
            displayString += f" - {self.os_version}"
        return displayString

    @property
    def operating_systems(self) -> str:
        """Provides a string representation of all operating systems"""
        return ", ".join(self.os_list) if self.os_list else ""

    @property
    def ipv4s(self) -> str:
        """Returns a string representation of all ipv4 values"""
        return ", ".join(self.ipv4_list) if self.ipv4_list else ""

    @property
    def custodian(self) -> str:
        """
        Returns a string representation of the custodian tag.
        """
        return self.__get_tag_category_string("Custodian")

    @property
    def asset_type(self) -> str:
        """
        Returns a string representation of the device type tag.
        """
        return self.__get_tag_category_string("Devices")

    @property
    def display_tags(self) -> str:
        """Returns a string representation of each tag"""
        return ", ".join([f"{t.category.name}: {t.name}" for t in self.tags.all()]) if self.tags.all().exists() else ""

    def is_container_image(self)->bool:
        """Returns a True if the asset is a container image, else returns False"""
        return self.source == AssetSource.CLOUD_SECURITY and self.has_tag(category="Devices", tag="Container Image")

    def save(self, *args, **kwargs):
        """
        Overrides the default save method.
        This override converts empty string values to null values.
        """
        if self.description == "":
            self.description = None

        if self.os == "":
            self.os = None

        super().save(*args, **kwargs)

    def update_from_raw_data(self, tenable_data: dict = {}, vuln_data: list = []) -> None:
        """
        Updates internal fields using data found in tenable_data or vuln_data.
        If tenable_data is passed in, it overrides the equivalent field before updating.
        Vuln data may also be passed in to additionally update and create vulnerabilities tied to this asset.
        """

        # Update asset data if any
        if tenable_data:
            # Meta data update
            self.last_synced = now()
            # convenience rename
            t = tenable_data
            # Raw data set
            self.tenable_data = t

            # Set asset source
            if self.source is AssetSource.UNKNOWN:
                if len(t)>0:
                    if t.get("Type","") == "ContainerImage":
                        # Container images are exclusively source from cloud security
                        self.source = AssetSource.CLOUD_SECURITY
                    else:
                        self.source = AssetSource.VULN_MANAGEMENT

            # Container Image
            if self.source == AssetSource.CLOUD_SECURITY:
                # Meta-data Update
                self.first_seen = convert_iso(t["CreationTime"])
                self.last_seen = convert_iso(t["SyncTime"])
                # No Aliases or IPv4
                self.name = t["Name"]
                self.aliases = [self.name]
                # Set OS & OS Version, and OS list
                if t["OperatingSystem"]:
                        self.os, self.os_version = (
                            self.__split_tenable_os_and_version(t["OperatingSystem"])
                        )
                        self.os_list = [t["OperatingSystem"]]
                # Replace tags
                self.tags.clear()
                # Add new tags
                self.add_tag(tag="Container Image", category="Devices")
                if t["OperatingSystemType"]:
                    self.add_tag(tag=t["OperatingSystemType"], category="OS")
                for label in t.get("Labels",[]):
                    self.add_tag(tag=label,category="Image Label")
                if self.has_tag(tag="OS End-of-Life", category="Image Label"):
                    self.add_tag(tag="Image SEoL", category="SEoL")
                    self.add_tag(tag=f"{t["OperatingSystemType"]} SEoL", category="SEoL")
                if self.repository == None:
                    # get or creates a repository, links it to this record and adds the system to itself if possible
                    self.__assign_repository_from_tenable_data()
                else:
                    # Appends the repository's linked IT System to it's own systems list
                    self.__sync_systems_from_repository()
            # Standard asset or web app  
            else:
                # Meta-data update
                if t.get("timestamps"):
                    self.first_seen = convert_iso(t["timestamps"].get("first_seen"))
                    self.last_seen = convert_iso(t["timestamps"].get("last_seen"))
                # Retrieve Aliases & IPv4s
                aliases = []
                if t.get("network"):
                    self.ipv4_list = t["network"].get("ipv4s")
                    if t["network"].get("hostnames"):
                        aliases.append(t["network"]["hostnames"][0].split(".")[0])
                        aliases.extend(t["network"]["hostnames"])
                    if t["network"].get("fqdns"):
                        # If it's found through a web app scan, use the FQDN as the primary alias, otherwise treat as normal
                        if "webapp" in t["types"]:
                            aliases.extend(t["network"]["fqdns"])
                        else:
                            aliases.append(t["network"]["fqdns"][0].split(".")[0])
                            aliases.extend(t["network"]["fqdns"])
                if t.get("agent_names"):
                    aliases.extend(t["agent_names"])
                # Set name & aliases
                self.aliases = []  # clear aliases
                self.name = None
                if aliases:
                    self.name = aliases[0]
                    self.aliases = list(set(aliases))  # set aliases without duplicates

                # Set OS & OS Version, and OS list
                self.os, self.os_version = (
                    self.__split_tenable_os_and_version(t["operating_systems"][0]) if len(t.get("operating_systems", [])) > 0 else (None, None)
                )
                self.os_list = [os for os in t.get("operating_systems", []) if os]  # filters out empty values

                # Replace tags
                self.tags.clear()
                # Add new tags
                for tag in self.tenable_data.get("tags", []):
                    self.add_tag(tag=tag["value"], category=tag["key"])
                # For web apps, add a web app tag if it's not present
                if "webapp" in tenable_data.get("types", []) and not self.has_tag(tag="Web App", category="Devices"):
                    self.add_tag(tag="Web App", category="Devices")

        # Updates vulnerability data if any
        for vuln in vuln_data:
            self.add_or_update_vuln(vuln)

        # Refresh vulnerability stats to match the latest changes if any
        self.__refresh_vuln_stats()

        self.save()

    def add_or_update_vuln(self, vuln: dict, refresh_stats=False) -> None:
        """
        Creates or updates a vulnerability linked to this asset via a tenable api vuln dict.
        Note, this method does not automatically update any total vuln stats.
        You can optionally set refresh_stats to True in order to have total_vulns, total_active_vulns, and total_critical_vulns updated to match any changes.
        """

        finding_id = f"{vuln["Id"]}_{self.tenable_id}" if self.is_container_image() else vuln["finding_id"]
        new_vuln, created = Vulnerability.objects.get_or_create(
            finding_id=finding_id, defaults={"asset": self, "raw_vuln_data": vuln}
        )
        if created:
            new_vuln.update_from_raw_vuln_data()
        else:
            new_vuln.update_from_raw_vuln_data(raw_vuln_data=vuln)

        if refresh_stats:
            self.__refresh_vuln_stats()

    def remove_vuln(self, finding_id: str, refresh_stats: bool = False) -> None:
        """
        Deletes an associated vulnerability.
        You can optionally set refresh_stats to True in order to have total_vulns, total_active_vulns, and total_critical_vulns updated to match any changes.
        """
        vuln = self.vulns.filter(finding_id=finding_id)
        if vuln.exists():
            vuln[0].delete()
            if refresh_stats:
                self.__refresh_vuln_stats()

    def has_vuln(self, finding_id: str) -> bool:
        """
        Checks if an asset has a specific vulnerability
        """
        return self.get_vulns().filter(finding_id=finding_id).exists()

    def get_vulns(
        self, severity: int | None = None, severity_exclude_list: list[int] | None = None
    ) -> models.query.QuerySet[Vulnerability]:
        """
        Returns a queryset of all vulnerabilities for this asset.
        Severity can be optionally specified to return vulns prefiltered for that specific severity.
        Severity exclude list can be specified to exclude different severity levels from the search.
        By default, this call excludes info level vulnerabilities.
        """
        # Filter for active vulns
        vulns = self.vulns.all()

        # filter for specified severity
        if severity is not None:
            vulns = vulns.filter(severity=severity)

        # Filter out excluded severities
        if severity_exclude_list is not None:
            vulns = vulns.exclude(severity__in=severity_exclude_list)

        return vulns

    def get_active_vulns(
        self, severity: int | None = None, severity_exclude_list: list[int] | None = [Severity.INFO]
    ) -> models.query.QuerySet[Vulnerability]:
        """
        Returns a queryset of all vulnerabilities for this asset that don't have a 'fixed' state or 'accepted' severity mod type.
        Severity can be optionally specified to return vulns prefiltered for that specific severity.
        Severity exclude list can be specified to exclude different severity levels from the search
        This call excludes info level vulnerabilities.
        """
        # Filter for active vulns
        vulns = (
            self.vulns.exclude(state=State.FIXED).exclude(severity_modification_type=SeverityMT.ACCEPTED).exclude(severity=Severity.INFO)
        )

        # filter for specified severity
        if severity is not None:
            vulns = vulns.filter(severity=severity)

        # Filter out excluded severities
        if severity_exclude_list is not None:
            vulns = vulns.exclude(severity__in=severity_exclude_list)

        return vulns

    def add_tag(self, tag: str, category: str) -> None:
        """
        Adds a tag to an asset. If the tag and/or category doesn't exist, they're created.
        """
        if not self.has_tag(tag, category):
            found_category, _ = AssetTagCategory.objects.get_or_create(name=category)
            found_tag, _ = AssetTag.objects.get_or_create(
                name=tag,
                category=found_category,
            )
            self.tags.add(found_tag)

    def remove_tag(self, tag: str, category: str) -> None:
        """
        Removes a specific tag from an asset.
        """
        if self.has_tag(tag=tag, category=category):
            self.tags.remove(self.tags.get(name=tag, category__name=category))

    def has_tag(self, tag: str, category: str) -> bool:
        """
        Checks if an asset has a tag.
        """
        return self.tags.filter(name=tag, category__name=category).exists()

    def __assign_repository_from_tenable_data(self):
        """
        Gets or creates a repository from internal tenable data.
        Separated into it's own method for testing ease.
        """
        if self.tenable_data.get("ImageLabels"):
            # Retrieve all image labels that match the required label key names
            labels = {
                x["Key"]:x["Value"] for x in self.tenable_data["ImageLabels"]
                if x["Key"] in settings.CODE_REPOSITORY_IMAGE_LABELS
            }
            # If any matching labels were found, use the repository model to get_or_create the highest priority repo url
            if len(labels)>0:
                for repo_label in settings.CODE_REPOSITORY_IMAGE_LABELS:
                    repo_url = labels.get(repo_label)
                    if repo_url:
                        # Only automatically created a repo record if it's an org repo
                        if any(repo_url.startswith(prefix) for prefix in settings.ORGANISATION_REPOSITORY_PREFIXES):
                            self.repository, _ = Repository.objects.get_or_create(url=repo_url)
                        else:
                            code_repos = Repository.objects.filter(url=repo_url)
                            self.repository = code_repos.first() if code_repos.exists() else None

                        self.__sync_systems_from_repository()
                        # Exit loop early to preserve label priority
                        break

    def __sync_systems_from_repository(self):
        """utility method to append any it system from a linked repo"""
        if self.repository and self.repository.it_system:
            self.systems.add(self.repository.it_system)

    def __split_tenable_os_and_version(self, os_string: str) -> tuple[str | None, str | None]:
        """
        Converts a tenable OS string into an OS & version number.
        Returns a tuple of (OS <string>, version number <string>)
        """
        os, version = (None, None)
        if os_string:
            version_regex = r"\d+\.\d+(?:\.\d+)?"  # Looks for Major.Minor or Major.Minor.Patch
            if "Debian GNU/Linux" in os_string:
                version_regex = r"\d{1,2}"  # Looks only for Major
            match = re.search(version_regex, os_string)
            if match:
                os = re.split(version_regex, os_string)[0].strip()
                version = match.group().strip()
            elif "Build" in os_string:
                os = os_string.split("Build")[0].strip()
            elif os_string is not None or "":
                os = os_string
        return os, version

    def __get_tag_category_string(self, category: str) -> str:
        """
        Gets a display string for all attached tags within a category
        """
        tags = [tag.name for tag in self.tags.filter(category__name__iexact=category)]
        return ", ".join(tags)

    def __refresh_vuln_stats(self) -> None:
        """
        Refreshes total_vulns, total_active_vulns, and total_critical_vulns.
        """
        total_vulns = self.vulns.all()
        active_vulns = (
            total_vulns.exclude(state=State.FIXED).exclude(severity_modification_type=SeverityMT.ACCEPTED).exclude(severity=Severity.INFO)
        )

        self.total_vulns = total_vulns.count()
        self.total_active_vulns = active_vulns.count()
        self.total_critical_vulns = active_vulns.filter(severity=Severity.CRITICAL).count()

    def __str__(self) -> str:
        """
        Overrides the default __str__ method.
        """
        return str(self.name)


class Vulnerability(models.Model):
    """
    Represents a vulnerability with a given asset.
    """

    class Meta:
        verbose_name = "Vulnerability"
        verbose_name_plural = "Vulnerabilities"
        indexes = [
            models.Index(fields=["-last_found", "-severity"]),  # Admin & API default view
            models.Index(fields=["-last_found"]),
        ]

    # Choices for fields
    SEVERITY_CHOICES = {
        Severity.INFO: "Info",
        Severity.LOW: "Low",
        Severity.MEDIUM: "Medium",
        Severity.HIGH: "High",
        Severity.CRITICAL: "Critical",
    }
    SEVERITY_MOD_TYPE_CHOICES = {SeverityMT.NONE: "None", SeverityMT.RECASTED: "Recasted", SeverityMT.ACCEPTED: "Accepted"}
    STATE_CHOICES = {State.OPEN: "Open", State.REOPENED: "Reopened", State.FIXED: "Fixed"}

    asset = models.ForeignKey(Asset, related_name="vulns", verbose_name="Asset", on_delete=models.CASCADE)
    output = models.TextField(null=True, blank=True, verbose_name="Output")
    plugin = models.JSONField(verbose_name="Plugin", default=dict)
    port = models.JSONField(verbose_name="Port", default=dict)
    recast_reason = models.TextField(null=True, blank=True, verbose_name="Recast Reason")
    recast_rule_uuid = models.CharField(max_length=255, null=True, blank=True, verbose_name="Recast Rule UUID")
    scan = models.JSONField(verbose_name="Scan", default=dict)
    severity = models.PositiveSmallIntegerField(choices=SEVERITY_CHOICES, verbose_name="Severity", null=True, blank=True)
    severity_default = models.PositiveSmallIntegerField(choices=SEVERITY_CHOICES, verbose_name="Default Severity", null=True, blank=True)
    severity_modification_type = models.CharField(
        max_length=1, choices=SEVERITY_MOD_TYPE_CHOICES, null=True, blank=True, verbose_name="Severity Modification Type"
    )
    first_found = models.DateTimeField(null=True, blank=True, verbose_name="First Found")
    last_fixed = models.DateTimeField(null=True, blank=True, verbose_name="Last Fixed")
    last_found = models.DateTimeField(null=True, blank=True, verbose_name="Last Found")
    indexed = models.DateTimeField(null=True, blank=True, verbose_name="Indexed")
    state = models.CharField(max_length=1, choices=STATE_CHOICES, verbose_name="State", null=True, blank=True)
    source = models.CharField(max_length=255, null=True, blank=True, verbose_name="Source")
    finding_id = models.CharField(max_length=255, unique=True, verbose_name="Finding Id", help_text="The tenable ID for this finding")
    resurfaced_date = models.DateField(null=True, blank=True, verbose_name="Resurfaced Date")
    time_taken_to_fix = models.IntegerField(null=True, blank=True, verbose_name="Time taken to fix (seconds)")
    software_vulns = models.JSONField(verbose_name="Software Vulns", default=list)
    raw_vuln_data = models.JSONField(verbose_name="Raw Vuln Data", default=dict)

    def update_from_raw_vuln_data(self, raw_vuln_data: dict | None = None) -> None:
        """
        Updates all fields using raw tenable vulnerability data.
        If not passed in, the vulnerability's internal raw_vuln_data field is used instead.
        """
        if raw_vuln_data is not None:
            self.raw_vuln_data = raw_vuln_data
        
        if self.raw_vuln_data:
            # Base Case - Standard vuln
            if not self.asset.is_container_image():
                    data = self.raw_vuln_data
                    self.output = data.get("output")
                    self.plugin = data.get("plugin", {})
                    self.port = data.get("port", {})
                    self.recast_reason = data.get("recast_reason")
                    self.recast_rule_uuid = data.get("recast_rule_uuid")
                    self.scan = data.get("scan", {})
                    self.severity = data.get("severity_id")
                    self.severity_default = data.get("severity_default_id")
                    self.severity_modification_type = (
                        data["severity_modification_type"][0].upper() if data.get("severity_modification_type") else None
                    )
                    self.first_found = convert_iso(data.get("first_found"))
                    self.last_fixed = convert_iso(data.get("last_fixed"))
                    self.last_found = convert_iso(data.get("last_found"))
                    self.indexed = data.get("indexed")
                    self.state = data["state"][0].upper() if data.get("state") else None
                    self.source = data.get("source")
                    self.resurfaced_date = convert_iso(data.get("resurfaced_date"))
                    self.time_taken_to_fix = data.get("time_taken_to_fix")
                    self.software_vulns = data.get("software_vulns", [])
            # Container Image vulns - Adapted to match the base case
            else:
                data = self.raw_vuln_data
                # Severity, SeverityMT, and State
                self.severity = Severity.LOOKUP.get(data["Severity"].upper(),Severity.INFO)
                self.severity_default = self.severity
                self.severity_modification_type = SeverityMT.NONE if data["Status"] != "Ignored" else SeverityMT.ACCEPTED
                if data["Status"] == "Closed":
                    self.state = State.FIXED
                elif data["SubStatus"] == "Reopened":
                    self.state = State.REOPENED
                else:
                    self.state = State.OPEN
                # Output 
                self.output = data["Description"]
                # Faux plugin based on policy and remediation data
                self.plugin = {
                    "id": data["Policy"]["Id"],
                    "name": data["Policy"]["Name"],
                    "description":data["Policy"]["Description"],
                    "synopsis":data["Policy"]["Name"],
                    "solution":data["Remediation"]["Console"]["Steps"],
                    "family": data["Policy"]["Category"],
                    "cve": data["Vulnerabilities"],
                    "has_patch": True,
                }
                # Date-time data
                self.first_found = convert_iso(data["CreationTime"])
                self.last_fixed = convert_iso(data["StatusUpdateTime"]) if self.state == State.FIXED else None
                self.last_found = convert_iso(data["VulnerabilityScanTime"])
                self.resurfaced_date = convert_iso(data["StatusUpdateTime"]) if self.state == State.REOPENED else None
            self.save()

    @property
    def asset_name(self) -> str:
        return self.asset.name

    @property
    def cve(self) -> str | None:
        return ", ".join(self.plugin["cve"]) if self.plugin.get("cve") else None

    @property
    def cvss3_base_score(self) -> float | None:
        return self.plugin.get("cvss3_base_score")

    @property
    def exploitability_ease(self) -> str | None:
        return self.plugin.get("exploitability_ease")

    @property
    def exploited_by_malware(self) -> bool | None:
        return self.plugin.get("exploited_by_malware")

    @property
    def exploited_by_nessus(self) -> bool | None:
        return self.plugin.get("exploited_by_nessus")

    @property
    def ipv4_addresses(self) -> list:
        return self.asset.ipv4s

    @property
    def operating_systems(self) -> list:
        return self.asset.operating_systems

    @property
    def has_patch(self) -> bool | None:
        return self.plugin.get("has_patch")

    @property
    def patch_publication_date(self) -> date | None:
        return convert_iso(self.plugin["patch_publication_date"]).date() if self.plugin.get("patch_publication_date") else None

    @property
    def plugin_description(self) -> str | None:
        return self.plugin.get("description")

    @property
    def plugin_family(self) -> str | None:
        return self.plugin.get("family")

    @property
    def plugin_id(self) -> str | None:
        return self.plugin.get("id")

    @property
    def plugin_name(self) -> str | None:
        return self.plugin.get("name")

    @property
    def plugin_output(self) -> str | None:
        return self.plugin.get("synopsis")

    @property
    def solution(self) -> str | None:
        return self.plugin.get("solution")

    @property
    def vuln_age(self) -> str | None:
        """
        Retrieves a plain text representation of the vulnerability's age
        """
        if self.plugin.get("vpr") and self.plugin["vpr"].get("drivers"):
            age_dict = self.plugin["vpr"]["drivers"].get("age_of_vuln")
            if age_dict.get("lower_bound", 0) >= 730:
                age_str = "More than 730 days"
            else:
                age_str = f"{age_dict.get('lower_bound', '?')}-{age_dict.get('upper_bound', '?')} days"
            return age_str

    @property
    def age_in_days(self) -> int | None:
        return (now() - self.first_found).days if self.first_found else None

    @property
    def workaround(self) -> str | None:
        return self.plugin.get("workaround")

    @property
    def summary(self) -> str:
        """
        Returns a plain-text summary of the vulnerability
        """
        return f"""
Asset: {self.asset_name}
Systems: {self.asset.associated_systems}
Projects: {self.asset.associated_projects}

Severity: {self.get_severity_display()}
State: {self.get_state_display()}
Severity Modification Type: {self.get_severity_modification_type_display()}
First Found: {self.first_found.strftime("%d/%m/%Y, %H:%M") if self.first_found else ""}
Last Found: {self.last_found.strftime("%d/%m/%Y, %H:%M") if self.last_found else ""}
Age: {self.age_in_days} days

{self.plugin_name}

Plugin Output: 
{self.plugin_output}

Solution: 
{self.solution}

"""

    @property
    def html_summary(self) -> str:
        """
        Returns an HTML formatted summary of the vulnerability.
        All values are escaped by format_html; plugin text keeps its line
        breaks via linebreaksbr.
        """
        return format_html(
            """<h3>{}</h3><br>
<b>Systems:</b> {}<br>
<b>Projects:</b> {}<br>
<br><hr><br>
<b>Severity:</b> {}<br>
<b>State:</b> {}<br>
<b>Severity Modification Type:</b> {}<br>
<b>First found:</b> {}<br>
<b>Last Found:</b> {}<br>
<b>Age:</b> {} days<br><br><hr><br>
<b>{}</b><br><br>
<b>Plugin Output:</b><br>{}<br><br>
<b>Solution:</b><br>{}<br>""",
            self.asset_name,
            self.asset.associated_systems,
            self.asset.associated_projects,
            self.get_severity_display(),
            self.get_state_display(),
            self.get_severity_modification_type_display(),
            self.first_found.strftime("%d/%m/%Y, %H:%M") if self.first_found else "",
            self.last_found.strftime("%d/%m/%Y, %H:%M") if self.last_found else "",
            self.age_in_days,
            self.plugin_name,
            linebreaksbr(self.plugin_output or ""),
            linebreaksbr(self.solution or ""),
        )

    def __str__(self):
        return self.plugin_name or "-"


class Repository(models.Model):
    """
    Represents a managed code repository owned by the organisation,
    allowing code maintenance and security advisories to be related to IT systems.
    """

    url = models.URLField(unique=True, verbose_name="URL", help_text="Code repository URL (https/ssh)")
    it_system = models.ForeignKey(
        ITSystemRecord,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="IT system",
        help_text="IT system associated with this code repository",
    )
    modified = models.DateTimeField(auto_now=True, editable=False)

    class Meta:
        verbose_name_plural = "repositories"

    def __str__(self) -> str:
        return f"{self.it_system}: {self.url}"

    def sync_dependabot_alerts(self, github_client: Github | None = None) -> list[RepositoryAdvisory]:
        """Synchronise open GitHub Dependabot alerts for this repository."""
        from assets.utils import sync_github_repo_dependabot_alerts

        return sync_github_repo_dependabot_alerts(self, github_client=github_client)

    def advisory_severity_counts(self) -> str | None:
        """Return a human-readable count of related advisories by severity, or None if no advisories exist."""
        advisories = self.repositoryadvisory_set.all()
        if not advisories.exists():
            return None

        counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "unknown": 0}
        for advisory in advisories:
            severity = (advisory.severity or "unknown").strip().lower()
            if severity in counts:
                counts[severity] += 1
            else:
                counts["unknown"] += 1
        parts = [f"{count} {name}" for name, count in counts.items() if count]
        return ", ".join(parts) if parts else "0 unknown"


class RepositoryAdvisory(models.Model):
    """
    Represents a security advisory raised against a code repository. Not intended to be user-editable.
    """

    repository = models.ForeignKey(Repository, on_delete=models.CASCADE, editable=False)
    guid = models.CharField(max_length=64, unique=True, editable=False)
    data = JSONField(default=dict, editable=False)
    severity = models.CharField(max_length=64, null=True, blank=True, editable=False, db_index=True)

    class Meta:
        verbose_name_plural = "repository advisories"

    def flatten_advisory(self):
        """Flatten the advisory schema to a simple dict for reporting/export purposes."""
        return {
            "it_system": str(self.repository.it_system),
            "repository": self.repository.url,
            "alert_number": self.data["number"],
            "state": self.data["state"],
            "package": self.data["dependency"]["package"]["name"],
            "ecosystem": self.data["dependency"]["package"]["ecosystem"],
            "manifest_path": self.data["dependency"]["manifest_path"],
            "scope": self.data["dependency"]["scope"],
            "ghsa_id": self.data["security_advisory"]["ghsa_id"],
            "cve_id": self.data["security_advisory"]["cve_id"],
            "severity": self.data["security_advisory"]["severity"],
            "summary": self.data["security_advisory"]["summary"],
            "vulnerable_version_range": self.data["security_vulnerability"]["vulnerable_version_range"],
            "first_patched_version": self.data["security_vulnerability"]["first_patched_version"]["identifier"],
            "created_at": self.data["created_at"],
            "fixed_at": self.data["fixed_at"],
            "html_url": self.data["html_url"],
        }


# Helper function for assets and vulns
# Would be in utils if this wouldn't cause a circular dependancy issue.
def convert_iso(iso_date: str | None) -> datetime | None:
    """
    Returns the datetime conversion of the given iso formattd string iso_date, otherwise if iso_date is None it returns None.
    """
    return datetime.fromisoformat(iso_date).astimezone(settings.TZ) if iso_date else None
