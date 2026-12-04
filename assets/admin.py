import json
from datetime import timedelta

from django.contrib import admin, messages
from django.http import HttpResponse
from django.urls import reverse
from django.utils.html import format_html
from django.utils.timezone import localtime as now
from django.utils.translation import gettext_lazy as _, ngettext

from assets.enum_library import Severity, SeverityMT, State
from assets.exports import export_asset_vulns, export_vulns
from assets.models import Asset, AssetTag, AssetTagCategory, Repository, Vulnerability, Project
from itassets.admin_filters import DROPDOWN_TEMPLATE, DropdownFilterAllValues, DropdownFilterRelatedOnly
from itsystems.models import ITSystemRecord


class AssetTagInline(admin.TabularInline):
    """
    Used to dispay tag values inside the tag category admin page.
    Allows for tags and tag categories to be displayed heirarchically.
    """

    model = AssetTag
    extra = 0
    readonly_fields = ("total_assets",)
    fields = ("name", "total_assets")

    @admin.display(description="Total Tagged Assets")
    def total_assets(self, obj):
        """
        Provides a count of all assets with this tag, and includes a hyperlink to the pre-filtered admin asset page for this tag.
        """
        num_assets = obj.number_of_tagged_assets()
        # Links to the 'assets' admin page, filtered for assets containing that exact tag value
        url = reverse("service_desk_admin:assets_asset_changelist", query={f"{obj.category.name.lower()}_tag": obj.pk})
        return format_html('<a href="{}">{}</a>', url, num_assets)


@admin.register(AssetTagCategory)
class AssetTagCategoryAdmin(admin.ModelAdmin):
    """
    Provides an admin interface for users to review tags and minor tag statistics.
    Uses an inline asset tag field to allow for a heirarchical structure.
    """

    search_fields = ("name",)
    readonly_fields = ("total_tags", "total_tagged_assets")
    list_display = ("category", "total_tags", "total_tagged_assets")
    inlines = [
        AssetTagInline,
    ]

    readonly_fields = ("total_tags",)
    fields = ("name", "total_tags")

    @admin.display(description="Category")
    def category(self, obj):
        return obj.name

    @admin.display(description="Total Tags")
    def total_tags(self, obj):
        """
        Provides a count of all tag values for this tag category.
        """
        return obj.number_of_values()

    @admin.display(description="Total Tagged Assets")
    def total_tagged_assets(self, obj):
        """
        Provides a count of all assets tagged with this category, and provides a link to a pre-filtered admin asset page for this tag category.
        """
        total_assets = Asset.objects.filter(tags__category=obj).distinct().count()
        # Links to the 'assets' admin page, filtered for any asset that contains tags of that category
        url = reverse("service_desk_admin:assets_asset_changelist", query={f"{obj.name.lower()}_tag": "any"})
        return format_html('<a href="{}">{}</a>', url, total_assets)


@admin.register(AssetTag)
class AssetTagAdmin(admin.ModelAdmin):
    """
    Registers the tag model with django admin so it can be used in autocomplete fields, but hides it from users.
    """

    def get_model_perms(self, request):
        return {}

    search_fields = ("name", "category__name")


@admin.register(Vulnerability)
class VulnerabilityAdmin(admin.ModelAdmin):
    # ==========================================
    #       Custom Filter classes & Config
    # ==========================================
    class ITSystemRegisterFilter(admin.SimpleListFilter):
        """
        Related only filter for IT systems, but includse a "Not Empty" option, which filters out empty options.
        Only shows IT Systems that have vulnerable assets
        """

        template = DROPDOWN_TEMPLATE
        title = "IT System"
        parameter_name = "asset_systems"

        def lookups(self, request, model_admin):
            filter_list = [("any", "Not Empty")]
            for sys in (
                ITSystemRecord.objects.exclude(related_assets=None)
                .filter(related_assets__total_vulns__gt=0)
                .distinct()
                .order_by("system_id")
            ):
                filter_list.append((sys.pk, _(str(sys))))

            filter_list.append(("none", "-"))

            return filter_list

        def queryset(self, request, queryset):
            if self.value() == "any":
                return queryset.filter(asset__systems__isnull=False).distinct()
            if self.value() == "none":
                return queryset.filter(asset__systems__isnull=True)
            elif self.value() is not None:
                return queryset.filter(asset__systems__pk__iexact=self.value()).distinct()

    class ProjectFilter(admin.SimpleListFilter):
        """
        Related only filter for projects, but includse a "Not Empty" option, which filters out empty options.
        Only shows projects that have vulnerable assets
        """

        template = DROPDOWN_TEMPLATE
        title = "Projects"
        parameter_name = "asset_projects"

        def lookups(self, request, model_admin):
            filter_list = [("any", "Not Empty")]
            for proj in (
                Project.objects.prefetch_related("systems", "systems__related_assets")
                .filter(systems__related_assets__isnull=False)
                .filter(systems__related_assets__total_vulns__gt=0)
                .distinct()
                .order_by("id")
            ):
                filter_list.append((proj.pk, _(str(proj))))

            filter_list.append(("none", "-"))

            return filter_list

        def queryset(self, request, queryset):
            if self.value() == "any":
                return queryset.filter(asset__systems__related_projects__isnull=False).distinct()
            if self.value() == "none":
                return queryset.filter(asset__systems__related_projects__isnull=True)
            elif self.value() is not None:
                return queryset.filter(asset__systems__related_projects__pk__iexact=self.value()).distinct()

    class StateFilter(admin.SimpleListFilter):
        """
        Standard State filter but adds in the option to exclude "Fixed".
        """

        template = DROPDOWN_TEMPLATE
        title = "State"
        parameter_name = "state"

        def lookups(self, request, model_admin):
            filter_list = [
                ("NF", "Not Fixed"),
            ]
            for key, val in Vulnerability.STATE_CHOICES.items():
                filter_list.append((key, _(val)))

            return filter_list

        def queryset(self, request, queryset):
            if self.value() == "NF":
                return queryset.exclude(state=State.FIXED)
            elif self.value() is not None:
                return queryset.filter(state=self.value())

    class HasPatchFilter(admin.SimpleListFilter):
        """
        Filters vulns by whether or not they have a patch
        """

        template = DROPDOWN_TEMPLATE
        title = "Has Patch"
        parameter_name = "has_patch"

        def lookups(self, request, model_admin):
            return [
                ("T", "True"),
                ("F", "False"),
            ]

        def queryset(self, request, queryset):
            if self.value() == "T":
                return queryset.filter(plugin__contains={"has_patch": True})
            elif self.value() == "F":
                return queryset.filter(plugin__contains={"has_patch": False})

    class SeverityFilter(admin.SimpleListFilter):
        """
        Standard Severity filter but adds some range options.
        """

        template = DROPDOWN_TEMPLATE
        title = "Severity"
        parameter_name = "severity"

        def lookups(self, request, model_admin):
            filter_list = [
                (f"GT_{Severity.INFO}", ">= Low"),
                (f"GT_{Severity.LOW}", ">= Medium"),
                (f"GT_{Severity.MEDIUM}", ">= High"),
            ]
            for key, val in Vulnerability.SEVERITY_CHOICES.items():
                filter_list.append((key, _(val)))

            return filter_list

        def queryset(self, request, queryset):
            if self.value() is not None:
                if self.value().startswith("GT_"):
                    return queryset.filter(severity__gt=self.value()[3:])
                else:
                    return queryset.filter(severity=self.value())

    class SeverityModTypeFilter(admin.SimpleListFilter):
        """
        Standard Severity Modification Type filter but adds in the option to exclude "Accepted".
        """

        template = DROPDOWN_TEMPLATE
        title = "Severity Modification Type"
        parameter_name = "severity_modification_type"

        def lookups(self, request, model_admin):
            filter_list = [("NA", "Not Accepted")]
            for key, val in Vulnerability.SEVERITY_MOD_TYPE_CHOICES.items():
                filter_list.append((key, _(val)))

            return filter_list

        def queryset(self, request, queryset):
            if self.value() == "NA":
                return queryset.exclude(severity_modification_type=SeverityMT.ACCEPTED)
            elif self.value() is not None:
                return queryset.filter(severity_modification_type=self.value())

    class AssetTypeFilter(admin.SimpleListFilter):
        """
        Allows vuln filtering by asset type tag
        """

        title = "Asset Type"
        parameter_name = "asset_type"
        template = DROPDOWN_TEMPLATE

        def lookups(self, request, model_admin):
            filter_list = [("any", "Not Empty")]
            d_types = AssetTag.objects.filter(category__name="Devices").order_by("name")
            for dt in d_types:
                filter_list.append((dt.pk, _(dt.name)))
            filter_list.append(("none", "-"))

            return filter_list

        def queryset(self, request, queryset):
            if self.value() is not None:
                if self.value() == "any":
                    return queryset.filter(asset__tags__category__name="Devices").distinct()
                elif self.value() == "none":
                    return queryset.exclude(asset__tags__category__name="Devices")
                else:
                    return queryset.filter(asset__tags__id__exact=self.value()).distinct()

    class LastFoundFilter(admin.SimpleListFilter):
        """
        A custom filter that allows users to filters by last_found within set week-by-week ranges
        """

        template = DROPDOWN_TEMPLATE
        title = "Last Found"
        parameter_name = "last_found"

        def lookups(self, request, model_admin):
            filter_list = [
                ("1", "0-1 Weeks Ago"),
                ("2", "1-2 Weeks Ago"),
                ("3", "2-3 Weeks Ago"),
                ("4", "3-4 Weeks Ago"),
                ("<4", "<4 Weeks Ago"),
                (">=4", ">=4 Weeks Ago"),
            ]

            return filter_list

        def queryset(self, request, queryset):
            match self.value():
                case "1":
                    return queryset.filter(last_found__date__range=(now() - timedelta(weeks=1), now()))
                case "2":
                    return queryset.filter(last_found__date__range=(now() - timedelta(weeks=2), now() - timedelta(weeks=1)))
                case "3":
                    return queryset.filter(last_found__date__range=(now() - timedelta(weeks=3), now() - timedelta(weeks=2)))
                case "4":
                    return queryset.filter(last_found__date__range=(now() - timedelta(weeks=4), now() - timedelta(weeks=3)))
                case "<4":
                    return queryset.filter(last_found__gt=now() - timedelta(weeks=4))
                case ">=4":
                    return queryset.filter(last_found__lte=now() - timedelta(weeks=4))
                case _:
                    return queryset

    # Set filters
    list_filter = (
        ITSystemRegisterFilter,
        ("asset", DropdownFilterRelatedOnly),
        AssetTypeFilter,
        StateFilter,
        SeverityFilter,
        SeverityModTypeFilter,
        HasPatchFilter,
        LastFoundFilter,
    )

    # =================================
    #       Export actions & Config
    # =================================

    @admin.action(permissions=["view"], description="Export Vulns - Technical")
    def vulns_as_csv_technical(self, request, queryset):
        """
        Admin action that exports all selected vulnerabilities as a csv
        """
        return export_vulns_action(queryset=queryset)

    @admin.action(permissions=["view"], description="Export Vulns - Simple")
    def vulns_as_csv_simple(self, request, queryset):
        """
        Admin action that exports all selected vulnerabilities as a csv, but is simplified for tech custodians
        """
        return export_vulns_action(queryset=queryset, simple=True)

    # Set actions
    actions = [vulns_as_csv_simple, vulns_as_csv_technical]

    # ==================================
    #           Custom fields
    # ==================================
    @admin.display(description="IT Systems", ordering="asset__systems__name")
    def systems(self, obj):
        return obj.asset.associated_systems

    @admin.display(description="Projects", ordering="asset__systems__related_projects__id")
    def projects(self, obj):
        return obj.asset.associated_projects

    @admin.display(description="Age in days", ordering="first_found")
    def age(self, obj):
        return obj.age_in_days

    @admin.display(description="Summary")
    def summarise(self, obj):
        return obj.html_summary

    def plugin_pprint(self, obj=None):
        if obj and obj.plugin:
            return pprint_json(data=obj.plugin)

    def port_pprint(self, obj=None):
        if obj and obj.port:
            return pprint_json(data=obj.port)

    def scan_pprint(self, obj=None):
        if obj and obj.scan:
            return pprint_json(data=obj.scan)

    def software_vulns_pprint(self, obj=None):
        if obj and obj.software_vulns:
            return pprint_json(data=obj.software_vulns)

    def vpr_pprint(self, obj=None):
        if obj and obj.plugin and obj.plugin.get("vpr"):
            return pprint_json(data=obj.plugin["vpr"])

    plugin_pprint.short_description = "Plugin"
    port_pprint.short_description = "Port"
    scan_pprint.short_description = "Scan"
    software_vulns_pprint.short_description = "Software Vulnerabilities"
    vpr_pprint.short_description = "VPR"

    # ==========================================
    #       Admin list & change view config
    # ==========================================

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.prefetch_related("asset", "asset__systems", "asset__tags").prefetch_related("asset__systems")

    search_fields = (
        "asset__name",
        "finding_id",
        "plugin__name",
        "plugin__family",
    )

    search_help_text = "Search by finding ID, plugin name, plugin family, or asset name"

    list_display = ("plugin_name", "asset__name", "systems", "severity", "state", "severity_modification_type", "last_found", "age")

    ordering = (
        "-last_found",
        "-severity",
    )

    readonly_fields = (
        "age",
        "summarise",
        "finding_id",
        "state",
        "severity",
        "severity_modification_type",
        "output",
        "first_found",
        "last_found",
        "last_fixed",
        "indexed",
        "source",
        "resurfaced_date",
        "time_taken_to_fix",
        "asset",
        "ipv4_addresses",
        "operating_systems",
        "plugin_id",
        "plugin_name",
        "vuln_age",
        "plugin_family",
        "plugin_description",
        "plugin_output",
        "exploitability_ease",
        "exploited_by_malware",
        "exploited_by_nessus",
        "cvss3_base_score",
        "cve",
        "has_patch",
        "patch_publication_date",
        "solution",
        "workaround",
        "plugin_pprint",
        "port_pprint",
        "scan_pprint",
        "software_vulns_pprint",
        "systems",
        "projects",
    )

    fieldsets = (
        (
            None,
            {
                "fields": ("summarise",),
            },
        ),
        (
            "General",
            {
                "fields": (
                    "finding_id",
                    "state",
                    "severity",
                    "severity_modification_type",
                    "output",
                    "first_found",
                    "last_found",
                    "age",
                    "last_fixed",
                    "indexed",
                    "source",
                    "resurfaced_date",
                    "time_taken_to_fix",
                ),
            },
        ),
        (
            "Asset",
            {
                "fields": (
                    "asset",
                    "systems",
                    "projects",
                    "ipv4_addresses",
                    "operating_systems",
                ),
            },
        ),
        (
            "Plugin",
            {
                "fields": (
                    "plugin_id",
                    "plugin_name",
                    "plugin_family",
                    "vuln_age",
                    "plugin_output",
                    "plugin_description",
                    "solution",
                    "has_patch",
                    "patch_publication_date",
                    "exploitability_ease",
                    "exploited_by_malware",
                    "exploited_by_nessus",
                    "cvss3_base_score",
                    "cve",
                    "workaround",
                ),
            },
        ),
        (
            "Raw Data",
            {
                "classes": ["collapse"],
                "fields": (
                    "plugin_pprint",
                    "port_pprint",
                    "scan_pprint",
                    "software_vulns_pprint",
                ),
            },
        ),
    )


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    # ==========================================
    #       Custom Filter classes & Config
    # ==========================================
    class StatusFilter(admin.SimpleListFilter):
        """
        Provides a filter on status that defaults to active
        """

        template = DROPDOWN_TEMPLATE
        title = "Status"
        parameter_name = "status"

        def lookups(self, request, model_admin):
            return [
                (None, _("Active")),
                ("decom", _("Decommissioned")),
                ("all", _("All")),
            ]

        def choices(self, cl):
            """
            Sets the default choice to the first, ensuring that 'Active' is the default.
            """
            for lookup, title in self.lookup_choices:
                yield {
                    "selected": self.value() == lookup,
                    "query_string": cl.get_query_string(
                        {
                            self.parameter_name: lookup,
                        },
                        [],
                    ),
                    "display": title,
                }

        def queryset(self, request, queryset):
            match self.value():
                case "decom":
                    return queryset.filter(effective_to__isnull=False)
                case "all":
                    return queryset
                case None:
                    return queryset.filter(effective_to=None)

    class ITSystemRegisterFilter(admin.SimpleListFilter):
        """
        Related only filter for IT systems, but includse a "Not Empty" option, which filters out empty options
        """

        template = DROPDOWN_TEMPLATE
        title = "IT System"
        parameter_name = "systems"

        def lookups(self, request, model_admin):
            filter_list = [("any", "Not Empty")]
            for sys in (
                ITSystemRecord.objects.prefetch_related("related_assets").exclude(related_assets=None).distinct().order_by("system_id")
            ):
                filter_list.append((sys.pk, _(str(sys))))

            filter_list.append(("none", "-"))

            return filter_list

        def queryset(self, request, queryset):
            if self.value() is not None:
                if self.value() == "any":
                    return queryset.filter(systems__isnull=False).distinct()
                elif self.value() == "none":
                    return queryset.filter(systems__isnull=True)
                else:
                    return queryset.filter(systems__pk__iexact=self.value()).distinct()

    class ProjectFilter(admin.SimpleListFilter):
        """
        Related only filter for Projects, but includse a "Not Empty" option, which filters out empty options
        """

        template = DROPDOWN_TEMPLATE
        title = "Projects"
        parameter_name = "projects"

        def lookups(self, request, model_admin):
            filter_list = [("any", "Not Empty")]
            for proj in (
                Project.objects.prefetch_related("systems", "systems__related_assets")
                .filter(systems__related_assets__isnull=False)
                .distinct()
                .order_by("id")
            ):
                filter_list.append((proj.pk, _(str(proj))))

            filter_list.append(("none", "-"))

            return filter_list

        def queryset(self, request, queryset):
            if self.value() is not None:
                if self.value() == "any":
                    return queryset.filter(systems__related_projects__isnull=False).distinct()
                elif self.value() == "none":
                    return queryset.filter(systems__related_projects__isnull=True)
                else:
                    return queryset.filter(systems__related_projects__pk__iexact=self.value()).distinct()

    class HasVulnsFilter(admin.SimpleListFilter):
        """
        A custom filter that allows users to filters by whether or not the asset has vulns
        """

        template = DROPDOWN_TEMPLATE
        title = "Vulnerabilities"
        parameter_name = "vulns"

        def lookups(self, request, model_admin):
            filter_list = [
                ("none", "None"),
                ("has_vulns", "Any"),
                ("has_active_vulns", "Actionable"),
                ("has_critical_vulns", "Actionable Critical"),
            ]

            return filter_list

        def queryset(self, request, queryset):
            match self.value():
                case "none":
                    return queryset.filter(total_vulns=0)
                case "has_vulns":
                    return queryset.exclude(total_vulns=0)
                case "has_active_vulns":
                    return queryset.filter(total_active_vulns__gt=0)
                case "has_critical_vulns":
                    return queryset.filter(total_critical_vulns__gt=0)
                case _:
                    return queryset

    class TagFilterTemplate(admin.SimpleListFilter):
        """
        A custom tag filter template class to allow for filtering on categorized tags.
        Child classes must provide a class string variable for title, parameter_name, and category.
        Includes the additional Empty and Not Empty options
        """

        template = DROPDOWN_TEMPLATE

        def lookups(self, request, model_admin):
            filter_list = []

            tag_category, _c = AssetTagCategory.objects.get_or_create(name=self.category)
            tag_vals = AssetTag.objects.select_related("category").filter(category=tag_category).order_by("name")
            if len(tag_vals) > 1:
                filter_list.append(("any", "Not Empty"))
            for tag in tag_vals:
                filter_list.append((tag.pk, _(tag.name)))
            filter_list.append(("none", "-"))

            return filter_list

        def queryset(self, request, queryset):
            if self.value() is not None:
                if self.value() == "any":
                    return queryset.filter(tags__category__name=self.category).distinct()
                elif self.value() == "none":
                    return queryset.exclude(tags__category__name=self.category)
                else:
                    return queryset.filter(tags__id__exact=self.value()).distinct()

    class LastSeenFilter(admin.SimpleListFilter):
        """
        A custom filter that allows users to filters by last_seen within set week-by-week ranges
        """

        template = DROPDOWN_TEMPLATE
        title = "Last Seen"
        parameter_name = "last_seen"

        def lookups(self, request, model_admin):
            filter_list = [
                ("1", "0-1 Weeks Ago"),
                ("2", "1-2 Weeks Ago"),
                ("3", "2-3 Weeks Ago"),
                ("4", "3-4 Weeks Ago"),
                ("<4", "<4 Weeks Ago"),
                (">=4", ">=4 Weeks Ago"),
            ]

            return filter_list

        def queryset(self, request, queryset):
            match self.value():
                case "1":
                    return queryset.filter(last_seen__date__range=(now() - timedelta(weeks=1), now()))
                case "2":
                    return queryset.filter(last_seen__date__range=(now() - timedelta(weeks=2), now() - timedelta(weeks=1)))
                case "3":
                    return queryset.filter(last_seen__date__range=(now() - timedelta(weeks=3), now() - timedelta(weeks=2)))
                case "4":
                    return queryset.filter(last_seen__date__range=(now() - timedelta(weeks=4), now() - timedelta(weeks=3)))
                case "<4":
                    return queryset.filter(last_seen__gt=now() - timedelta(weeks=4))
                case ">=4":
                    return queryset.filter(last_seen__lte=now() - timedelta(weeks=4))
                case _:
                    return queryset

    class LastSyncedFilter(admin.SimpleListFilter):
        """
        A custom filter that allows users to filters by last_synced
        """

        template = DROPDOWN_TEMPLATE
        title = "Last synced to Tenable"
        parameter_name = "last_synced"

        def lookups(self, request, model_admin):
            filter_list = [
                ("LTE_1", "<=1 Day ago"),
                ("GT_1", ">1 Day ago"),
                ("GT_7", ">7 Days ago"),
                ("GT_30", ">30 Days ago"),
            ]

            return filter_list

        def queryset(self, request, queryset):
            if self.value():
                if self.value().startswith("GT_"):
                    days = int(self.value()[3:])
                    return queryset.filter(last_synced__lt=(now() - timedelta(days=days)))
                elif self.value() == "LTE_1":
                    return queryset.filter(last_synced__date__range=(now() - timedelta(days=1), now()))
                else:
                    return queryset
            else:
                return queryset

    class LastSyncedFilter(admin.SimpleListFilter):
        """
        A custom filter that allows users to filters by last_synced
        """

        template = DROPDOWN_TEMPLATE
        title = "Last synced to Tenable"
        parameter_name = "last_synced"

        def lookups(self, request, model_admin):
            filter_list = [
                ("LTE_1", "<=1 Day ago"),
                ("GT_1", ">1 Day ago"),
                ("GT_7", ">7 Days ago"),
                ("GT_30", ">30 Days ago"),
            ]

            return filter_list

        def queryset(self, request, queryset):
            if self.value():
                if self.value().startswith("GT_"):
                    days = int(self.value()[3:])
                    return queryset.filter(last_synced__lt=(now() - timedelta(days=days)))
                elif self.value() == "LTE_1":
                    return queryset.filter(last_synced__date__range=(now() - timedelta(days=1), now()))
                else:
                    return queryset
            else:
                return queryset

    def get_list_filter(self, request):
        """
        Dynamically creates filter classes from tags found in the db.
        Allows new tag categories to be created without the need to manually maintain the filters.
        """
        self.list_filter = self.list_filter_base + tuple(
            [
                type(
                    f"{cat.name}Filter",
                    (self.TagFilterTemplate,),
                    {"title": f"Tag: {cat.name}", "parameter_name": f"{cat.name.lower()}_tag", "category": cat.name},
                )
                for cat in AssetTagCategory.objects.all().order_by("name")
            ]
        )

        return super().get_list_filter(request)

    def get_queryset(self, request):
        """Retrieves all assets regardless of the state"""
        qs = Asset.all_states.prefetch_related("contacts", "systems", "tags").all()
        ordering = self.get_ordering(request)
        if ordering:
            qs = qs.order_by(*ordering)
        return qs

    # Base filters - Dynamic tag filters are appended to this
    list_filter_base = (ITSystemRegisterFilter, StatusFilter,LastSyncedFilter, HasVulnsFilter, LastSeenFilter,  ("os", DropdownFilterAllValues))

    # =================================
    #       Export actions & Config
    # =================================

    def has_vuln_permission(self, request):
        """Only allows users to use the action if they can view vulns"""
        return request.user.has_perm("assets.view_vulnerability")

    @admin.action(permissions=["vuln"], description="Export actionable Vulns - Technical")
    def asset_export_as_csv_technical(self, request, queryset):
        """Exports all assets with their vulnerabilities as a csv"""
        return export_vulns_action(queryset=queryset, export_mode="A")

    @admin.action(permissions=["vuln"], description="Export actionable critical Vulns - Technical")
    def asset_export_critical_as_csv_technical(self, request, queryset):
        """Exports all assets with their critical vulnerabilities as a csv"""
        return export_vulns_action(queryset=queryset, critical_only=True, export_mode="A")

    @admin.action(permissions=["vuln"], description="Export actionable Vulns - Simple")
    def asset_export_as_csv_simple(self, request, queryset):
        """Exports all assets with their vulnerabilities as a csv, but simplified for tech custodians"""
        return export_vulns_action(queryset=queryset, simple=True, export_mode="A")

    @admin.action(permissions=["vuln"], description="Export actionable critical Vulns - Simple")
    def asset_export_critical_as_csv_simple(self, request, queryset):
        """Exports all assets with their critical vulnerabilities as a csv, but simplified for tech custodians"""
        return export_vulns_action(queryset=queryset, critical_only=True, simple=True, export_mode="A")

    @admin.action(permissions=["delete"], description="Decommission selected assets")
    def decommission_asset(self, request, queryset):
        """
        An alternative 'delete' action that doesn't force by default, resulting in the asset being decomissioned.
        """
        for obj in queryset:
            obj.delete()

        # Notify user of decommission
        decom = queryset.count()
        self.message_user(
            request,
            ngettext(
                "%d asset was successfully decomissioned.",
                "%d assets were successfully decomissioned.",
                decom,
            )
            % decom,
            messages.SUCCESS,
        )

    actions = [
        decommission_asset,
        asset_export_as_csv_simple,
        asset_export_as_csv_technical,
        asset_export_critical_as_csv_simple,
        asset_export_critical_as_csv_technical,
    ]

    # ==================================
    #           Custom fields
    # ==================================

    @admin.display(
        description="Status",
        ordering="effective_to",
    )
    def status(self, obj):
        return obj.status

    @admin.display(
        description="Actionable Vulns",
        ordering="total_active_vulns",
    )
    def active_vulns(self, obj):
        """
        Provides a count of all active vulnerabilities of this asset, and includes a hyperlink to the pre-filtered admin vuln page for these assets.
        """
        num_vulns = obj.total_active_vulns
        # Links to the 'vulnerabilities' admin page, filtered for active vulns of this asset.
        url = reverse(
            "service_desk_admin:assets_vulnerability_changelist",
            query={"asset__id__exact": obj.pk, "severity_modification_type": "NA", "state": "NF"},
        )
        return format_html('<a href="{}">{}</a>', url, num_vulns)

    @admin.display(description="Actionable Critical Vulns", ordering="total_critical_vulns")
    def active_critical_vulns(self, obj):
        """
        Provides a count of all active critical vulnerabilities of this asset, and includes a hyperlink to the pre-filtered admin vuln page for these assets.
        """
        num_vulns = obj.total_critical_vulns
        # Links to the 'vulnerabilities' admin page, filtered for active critical vulns of this asset.
        url = reverse(
            "service_desk_admin:assets_vulnerability_changelist",
            query={"asset__id__exact": obj.pk, "severity_modification_type": "NA", "state": "NF", "severity": Severity.CRITICAL},
        )
        return format_html('<a href="{}">{}</a>', url, num_vulns)

    def tenable_data_pprint(self, obj=None):
        if obj and obj.tenable_data:
            return pprint_json(data=obj.tenable_data)

    tenable_data_pprint.short_description = "Tenable Data"

    # ==========================================
    #       Admin list & change view config
    # ==========================================

    ordering = ("-total_active_vulns", "-total_critical_vulns", "name")

    list_display = (
        "name",
        "custodian",
        "asset_type",
        "status",
        "os",
        "os_version",
        "asset_contacts",
        "associated_systems",
        "display_tags",
        "active_vulns",
        "active_critical_vulns",
        "last_seen",
        "last_synced",
    )

    search_fields = ("name", "description", "notes", "contacts__email", "systems__system_id", "systems__name", "tags__name", "os_list")
    search_help_text = "Search by name, description, notes, OS, contact, IT System, or tag"

    autocomplete_fields = (
        "contacts",
        "systems",
        "tags",
    )

    readonly_fields = (
        "name",
        "asset_type",
        "custodian",
        "os",
        "os_version",
        "first_seen",
        "last_seen",
        "last_modified",
        "tenable_data_pprint",
        "active_vulns",
        "active_critical_vulns",
        "ipv4s",
        "operating_systems",
        "status",
        "associated_projects",
        "last_synced",
    )

    fieldsets = (
        (
            "Overview",
            {
                "fields": (
                    "name",
                    "asset_type",
                    "status",
                    "active_vulns",
                    "active_critical_vulns",
                    "description",
                    "notes",
                    "first_seen",
                    "last_seen",
                ),
            },
        ),
        (
            "Associations",
            {
                "fields": (
                    "custodian",
                    "contacts",
                    "systems",
                    "associated_projects",
                    "tags",
                ),
            },
        ),
        (
            "Technical Info",
            {
                "fields": (
                    "os",
                    "os_version",
                    "ipv4s",
                    "operating_systems",
                ),
            },
        ),
        (
            "IT Assets Meta-Data",
            {
                "fields": (
                    "last_synced",
                    "last_modified",
                ),
            },
        ),
        (
            "Raw Data",
            {
                "classes": ["collapse"],
                "fields": ("tenable_data_pprint",),
            },
        ),
    )


# ==========================================
#           Helper functions
# ==========================================


def pprint_json(data=None):
    """
    JSON pretty print, makes json fields more readable.
    The serialised value is escaped by format_html, so payload content
    (hostnames, plugin output, banners, tags) cannot inject markup.
    """
    if not data:
        return ""
    return format_html("<pre>{}</pre>", json.dumps(data, indent=4, sort_keys=True))


def export_vulns_action(queryset, critical_only: bool = False, simple: bool = False, export_assets=False) -> HttpResponse:
    """
    Helper function for export actions to export vulnerabilities.
    """
    # Set severity exclusions
    if critical_only:
        exclude_list = [Severity.INFO, Severity.LOW, Severity.MEDIUM, Severity.HIGH]
    else:
        exclude_list = [Severity.INFO]

    if export_assets:
        name_prefix = "asset_"
    else:
        name_prefix = ""

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f"attachment; filename={name_prefix}vulns_{now().strftime('%Y-%m-%d_%H%M')}.csv"

    if export_assets:
        return export_asset_vulns(response=response, assets=queryset, severity_exclude_list=exclude_list, simple=simple)
    else:
        return export_vulns(response=response, vulns=queryset, simple=simple)


@admin.register(Repository)
class RepositoryAdmin(admin.ModelAdmin):
    list_display = ("url", "it_system", "advisory_counts", "system_owner", "technology_custodian", "modified")

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # Run sync_dependabot_alerts() on initial creation
        if not change:
            obj.sync_dependabot_alerts()

    @admin.action(permissions=["view"], description="Sync GitHub Dependabot alerts")
    def sync_dependabot_alerts(self, request, queryset):
        """Admin action to sync open Dependabot alerts for the selected repositories."""
        for repository in queryset:
            repository.sync_dependabot_alerts()

        count = queryset.count()
        self.message_user(request, f"Updated GitHub Dependabot alerts for {count} repository(s).")

    actions = [sync_dependabot_alerts]

    def advisory_counts(self, instance):
        return instance.advisory_severity_counts() or ""

    def system_owner(self, instance):
        return instance.it_system.system_owner.name if instance.it_system.system_owner else ""

    def technology_custodian(self, instance):
        return instance.it_system.technology_custodian.name if instance.it_system.technology_custodian else ""
