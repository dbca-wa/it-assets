import json
from datetime import date, datetime

from django.shortcuts import render
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.views.generic import ListView, View
from django.db.models import Q
from django.conf import settings
from django.http import HttpResponse, JsonResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_control
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.models import Permission


from django.core.exceptions import ObjectDoesNotExist
from django.db.utils import IntegrityError

from itassets.utils import get_next_pages, get_previous_pages
from .models import ITSystemRecord, Status, Division, Seasonality, Availability, Sensitivity, SystemType, DepartmentUser
from .utils import export_csv, import_csv, get_or_none, replace_contact, edit_record_from_dict, get_unique_users, export_quarterly_csv, export_projects_csv


class ITSystemsRegister(LoginRequiredMixin, ListView):
    """A custom user facing view to display the IT Systems Register"""

    template_name = "itsystems/it_systems_register.html"
    model = ITSystemRecord
    paginate_by = 50

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Passes in site data for the headers
        context["site_title"] = "Office of Information Management"
        context["site_acronym"] = "OIM"
        context["page_title"] = "IT Systems Register"

        # Filter out decommisioned and (if required) drafts
        excluded = ["Decommissioned"]
        if "show_drafts" not in self.request.GET:
            excluded.append("Draft")

        # Passes search fields back to template, defaulting to Name, Desc, and contacts if nothing is selected.
        search_field_selected = False
        if "SIDN" in self.request.GET:
            context["SIDN"] = True
            search_field_selected = True
        if "Desc" in self.request.GET:
            context["Desc"] = True
            search_field_selected = True
        if "BSO" in self.request.GET:
            context["BSO"] = True
            search_field_selected = True
        if "SO" in self.request.GET:
            context["SO"] = True
            search_field_selected = True
        if "TC" in self.request.GET:
            context["TC"] = True
            search_field_selected = True
        if "IC" in self.request.GET:
            context["IC"] = True
            search_field_selected = True
        if "DA" in self.request.GET:
            context["DA"] = True
            search_field_selected = True
        if "RaD" in self.request.GET:
            context["RaD"] = True
            search_field_selected = True
        if "UBCS" in self.request.GET:
            context["UBCS"] = True
            search_field_selected = True
        if not search_field_selected:
            context["SIDN"] = True
            context["Desc"] = True
            context["SO"] = True
            context["BSO"] = True
            context["TC"] = True
            context["IC"] = True

        # Passes in FK field values to populate dropdowns
        context["statuses"] = Status.objects.all().exclude(name__in=excluded).order_by("name")
        context["divisions"] = Division.objects.all().order_by("name")
        context["seasonalities"] = Seasonality.objects.all().order_by("name")
        context["availabilities"] = Availability.objects.all().order_by("name")
        context["sensitivities"] = Sensitivity.objects.all().order_by("name")
        context["system_types"] = SystemType.objects.all().order_by("name")
        context["business_service_owners"] = get_unique_users("business_service_owner", excluded)
        context["system_owners"] = get_unique_users("system_owner", excluded)
        context["technology_custodians"] = get_unique_users("technology_custodian", excluded)
        context["information_custodians"] = get_unique_users("information_custodian", excluded)

        # Pass in any search & filtering data
        if "q" in self.request.GET and self.request.GET["q"]:
            context["query_string"] = self.request.GET["q"]
        if "show_drafts" in self.request.GET:
            context["drafts_filter"] = self.request.GET["show_drafts"]
        if "status" in self.request.GET:
            context["status_filter"] = get_or_none(Status, self.request.GET["status"])
        if "division" in self.request.GET:
            context["division_filter"] = get_or_none(Division, self.request.GET["division"])
        if "seasonality" in self.request.GET:
            context["seasonality_filter"] = get_or_none(Seasonality, self.request.GET["seasonality"])
        if "availability" in self.request.GET:
            context["availability_filter"] = get_or_none(Availability, self.request.GET["availability"])
        if "vital_records" in self.request.GET:
            context["vital_records_filter"] = self.request.GET["vital_records"]
        if "sensitivity" in self.request.GET:
            context["sensitivity_filter"] = get_or_none(Sensitivity, self.request.GET["sensitivity"])
        if "system_type" in self.request.GET:
            context["system_type_filter"] = get_or_none(SystemType, self.request.GET["system_type"])
        if "business_service_owner" in self.request.GET:
            context["business_service_owner_filter"] = get_or_none(DepartmentUser, self.request.GET["business_service_owner"])
        if "system_owner" in self.request.GET:
            context["system_owner_filter"] = get_or_none(DepartmentUser, self.request.GET["system_owner"])
        if "technology_custodian" in self.request.GET:
            context["technology_custodian_filter"] = get_or_none(DepartmentUser, self.request.GET["technology_custodian"])
        if "information_custodian" in self.request.GET:
            context["information_custodian_filter"] = get_or_none(DepartmentUser, self.request.GET["information_custodian"])

        # Pass in sorting data - defaults to descending system id sorting
        if "order_by" in self.request.GET:
            context["order_by"] = self.request.GET["order_by"]
        else:
            context["order_by"] = "system_id"
        if "asc" in self.request.GET:
            context["asc"] = self.request.GET["asc"]
        else:
            context["asc"] = "false"

        # Passes in pagination data
        context["object_count"] = self.get_queryset().count()
        context["previous_pages"] = get_previous_pages(context["page_obj"])
        context["next_pages"] = get_next_pages(context["page_obj"])
        return context

    def get_queryset(self):
        queryset = ITSystemRecord.objects\
            .select_related(
                "status",
                "division",
                "seasonality",
                "availability",
                "sensitivity",
                "system_type",
                "business_service_owner",
                "system_owner",
                "technology_custodian",
                "information_custodian"
                )\
            .all()

        # Filter out decommisioned and (if required) drafts
        excluded = ["Decommissioned"]
        if "show_drafts" not in self.request.GET:
            excluded.append("Draft")

        # Filters queryset by chosen search values and filter values
        queryset = queryset.exclude(status__name__in=excluded)
        if "status" in self.request.GET:
            queryset = queryset.filter(status=self.request.GET["status"] or None)
        if "division" in self.request.GET:
            queryset = queryset.filter(division=self.request.GET["division"] or None)
        if "seasonality" in self.request.GET:
            queryset = queryset.filter(seasonality=self.request.GET["seasonality"] or None)
        if "availability" in self.request.GET:
            queryset = queryset.filter(availability=self.request.GET["availability"] or None)
        if "vital_records" in self.request.GET:
            queryset = queryset.filter(vital_records=self.request.GET["vital_records"])
        if "sensitivity" in self.request.GET:
            queryset = queryset.filter(sensitivity=self.request.GET["sensitivity"] or None)
        if "system_type" in self.request.GET:
            queryset = queryset.filter(system_type=self.request.GET["system_type"] or None)
        if "business_service_owner" in self.request.GET:
            queryset = queryset.filter(business_service_owner=self.request.GET["business_service_owner"] or None)
        if "system_owner" in self.request.GET:
            queryset = queryset.filter(system_owner=self.request.GET["system_owner"] or None)
        if "technology_custodian" in self.request.GET:
            queryset = queryset.filter(technology_custodian=self.request.GET["technology_custodian"] or None)
        if "information_custodian" in self.request.GET:
            queryset = queryset.filter(information_custodian=self.request.GET["information_custodian"] or None)

        # Searches within ticked search fields
        if "q" in self.request.GET and self.request.GET["q"]:
            query_str = self.request.GET["q"]
            filter_applied = False
            filter_query = Q()
            if self.request.GET.get("SIDN"):
                filter_query = filter_query | Q(system_id__icontains=query_str) | Q(name__icontains=query_str)
                filter_applied = True
            if self.request.GET.get("Desc"):
                filter_query = filter_query | Q(description__icontains=query_str)
                filter_applied = True
            if self.request.GET.get("BSO"):
                filter_query = (
                    filter_query
                    | Q(business_service_owner__email__icontains=query_str)
                    | Q(business_service_owner__name__icontains=query_str)
                )
                filter_applied = True
            if self.request.GET.get("SO"):
                filter_query = filter_query | Q(system_owner__email__icontains=query_str) | Q(system_owner__name__icontains=query_str)
                filter_applied = True
            if self.request.GET.get("TC"):
                filter_query = (
                    filter_query | Q(technology_custodian__email__icontains=query_str) | Q(technology_custodian__name__icontains=query_str)
                )
                filter_applied = True
            if self.request.GET.get("IC"):
                filter_query = (
                    filter_query
                    | Q(information_custodian__email__icontains=query_str)
                    | Q(information_custodian__name__icontains=query_str)
                )
                filter_applied = True
            if self.request.GET.get("DA"):
                filter_query = filter_query | Q(disposal_authority__icontains=query_str)
                filter_applied = True
            if self.request.GET.get("RaD"):
                filter_query = filter_query | Q(retention_and_disposal__icontains=query_str)
                filter_applied = True
            if self.request.GET.get("UBCS"):
                filter_query = filter_query | Q(ubcs__icontains=query_str)
                filter_applied = True

            # Default search filtering
            if not filter_applied:
                # Filter by system id, name, and description
                filter_query = (
                    filter_query | Q(system_id__icontains=query_str) | Q(name__icontains=query_str) | Q(description__icontains=query_str)
                )
                # Filter by System Owner
                filter_query = filter_query | Q(system_owner__email__icontains=query_str) | Q(system_owner__name__icontains=query_str)
                # Filter by Business Service Owner
                filter_query = (
                    filter_query
                    | Q(business_service_owner__email__icontains=query_str)
                    | Q(business_service_owner__name__icontains=query_str)
                )
                # Filter by Technology Custodian
                filter_query = (
                    filter_query | Q(technology_custodian__email__icontains=query_str) | Q(technology_custodian__name__icontains=query_str)
                )
                # Filter by Information Custodian
                filter_query = (
                    filter_query
                    | Q(information_custodian__email__icontains=query_str)
                    | Q(information_custodian__name__icontains=query_str)
                )

            queryset = queryset.filter(filter_query)

        # Sorts records by system ID
        if "order_by" in self.request.GET:
            order_string = self.request.GET["order_by"]
            field = ITSystemRecord._meta.get_field(self.request.GET["order_by"])
            # Sorts FK fields by their name instead of their ID
            if field.is_relation:
                order_string += "__name"
            # determines sort order
            if self.request.GET.get("asc") == "true":
                order_string = "-" + order_string
        else:
            # Defaults to System ID
            order_string = "system_id"
        queryset = queryset.order_by(order_string)

        return queryset


class ExportRegisterAsCSV(LoginRequiredMixin, View):
    """A custom view to return a representation of the IT Systems Register as a csv"""

    def get(self, request, *args, **kwargs):
        # Creates a http response to hold the CSV
        attachment_header = (
            'attachment; filename="it_systems_register_'
            + str(date.today().isoformat())
            + "_"
            + str(datetime.now().strftime("%H%M"))
            + '.csv"'
        )
        response = HttpResponse(content_type="text/csv", headers={"Content-Disposition": attachment_header})
        # Writes register to the response as a CSV
        export_csv(response)
        return response

class ExportQuarterlyAsCSV(LoginRequiredMixin, View):
    """A custom view to return a representation of the IT Systems Register as a csv"""

    def get(self, request, *args, **kwargs):
        # Creates a http response to hold the CSV
        attachment_header = (
            'attachment; filename="quarterly_export_'
            + str(date.today().isoformat())
            + "_"
            + str(datetime.now().strftime("%H%M"))
            + '.csv"'
        )
        response = HttpResponse(content_type="text/csv", headers={"Content-Disposition": attachment_header})
        # Writes register to the response as a CSV
        export_quarterly_csv(response)
        return response


class ExportProjectsAsCSV(LoginRequiredMixin, View):
    """A custom view to return a representation of the IT Systems Register as a csv"""

    def get(self, request, *args, **kwargs):
        # Creates a http response to hold the CSV
        attachment_header = (
            'attachment; filename="projects_'
            + str(date.today().isoformat())
            + "_"
            + str(datetime.now().strftime("%H%M"))
            + '.csv"'
        )
        response = HttpResponse(content_type="text/csv", headers={"Content-Disposition": attachment_header})
        # Writes register to the response as a CSV
        export_projects_csv(response)
        return response

class ImportRegisterChangesFromCSV(LoginRequiredMixin, PermissionRequiredMixin, View):
    """A custom view to allow the user to import changes to the IT Systems Register via a csv"""

    # Permissions locked to people that can already edit the register
    permission_required = ["itsystems.change_itsystemrecord", "itsystems.add_itsystemrecord"]

    # Displays the initial file upload form
    def get(self, request, *args, **kwargs):
        response = render(request, "admin/itsystems/itsystemrecord/upload_csv.html")
        return response

    # Processes CSV and displays results to the user
    # If the import is successful it displays the results, otherwise it displays an error message in the file upload form
    def post(self, request, *args, **kwargs):
        # Imports CSV, returning results
        results = import_csv(request)

        if results["validation"]["valid"]:
            # Displays results
            response = render(request, "admin/itsystems/itsystemrecord/results.html", context=results)
        else:
            # Displays error message
            response = render(request, "admin/itsystems/itsystemrecord/upload_csv.html", context=results["validation"])
        return response


# The below view is CSRF exempt as it's intended to be used by Freshservice without state.
# The only possible malicious security implications is making edits of the register, which can all be rolled back with django-reversions.
# Improvements to this are still being investigated.
@method_decorator(csrf_exempt, name="dispatch")
class ITSystemRecordAPIResource(View):
    """An API view that returns JSON of the IT System Register"""

    def has_permissions(self, user):
        perm = Permission.objects.get(codename="change_itsystemrecord")
        has_perms = False
        if perm in user.user_permissions.all():
            has_perms = True
        return has_perms

    @method_decorator(cache_control(max_age=settings.API_RESPONSE_CACHE_SECONDS, private=True))
    def get(self, request, *args, **kwargs):
        response = None

        # Queryset filtering.
        if "system_id" in kwargs and kwargs["system_id"]:
            try:
                record = ITSystemRecord.objects.get(system_id=kwargs["system_id"])
                register = record.to_dict()
            except ITSystemRecord.DoesNotExist:
                register = None
        else:
            queryset = (
                ITSystemRecord.objects\
                .select_related(
                    "status",
                    "division",
                    "seasonality",
                    "availability",
                    "sensitivity",
                    "system_type",
                    "business_service_owner",
                    "system_owner",
                    "technology_custodian",
                    "information_custodian"
                    )\
                .order_by("system_id")\
                .all()
            )
            register = [record.to_dict() for record in queryset]

        response = JsonResponse(register, safe=False)

        return response

    def post(self, request, *args, **kwargs):
        """An API view that allows users to update a record or a contact"""

        response = None

        if self.has_permissions(request.user):
            if "system_id" in kwargs and kwargs["system_id"]:
                # Updates record in kwargs with inputted json package
                try:
                    old_record = ITSystemRecord.objects.get(system_id=kwargs["system_id"])
                    data = dict(json.loads(request.body))
                    changes = edit_record_from_dict(record=old_record, dict=data, user=request.user)
                    response = JsonResponse(data=changes, safe=False)

                except ITSystemRecord.DoesNotExist:
                    response = HttpResponseBadRequest("Can't find system " + kwargs["system_id"])
                except json.JSONDecodeError:
                    response = HttpResponseBadRequest("JSON data is invalid")
                except ObjectDoesNotExist as e:
                    response = HttpResponseBadRequest("Invalid field value in choice field - " + str(e))
                except KeyError as e:
                    response = HttpResponseBadRequest("JSON data is missing required values - " + str(e))
                except IntegrityError as e:
                    response = HttpResponseBadRequest("Empty value in mandatory choice field - " + str(e))
                except Exception as e:
                    response = HttpResponseBadRequest("Unexpected error - " + str(e))
            else:
                # replaces old contact with new contact specified in json package.
                try:
                    data = dict(json.loads(request.body))
                    changes = replace_contact(old_contact=data["old_contact"], new_contact=data["new_contact"], user=request.user)
                    response = JsonResponse(changes, safe=False)
                except json.JSONDecodeError:
                    response = HttpResponseBadRequest("JSON data is invalid")
                except KeyError as e:
                    response = HttpResponseBadRequest("JSON data is missing required values - " + str(e))
                except ObjectDoesNotExist as e:
                    response = HttpResponseBadRequest("Invalid user email - " + str(e))
                except Exception as e:
                    response = HttpResponseBadRequest("Unexpected error - " + str(e))
        else:
            response = HttpResponseForbidden("You do not have permission to edit this resource")

        return response
