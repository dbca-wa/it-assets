import logging

from django.core.management.base import BaseCommand

from assets.tenable_requests import tenable_export_images, tenable_export_image_vulns


class Command(BaseCommand):
    help = ""

    logger = logging.getLogger("assets")

    def handle(self, *args, **options):
        """
        """
        entities = tenable_export_images()
        # nodes = tenable_export_image_vulns()
        # for node in nodes:
        #     print(node)
        # self.print_types(entities)
        # self.print_fields(entities)

    def print_fields(self,ent:list):
        for e in ent:
            print(f"""
            Image - {e["Name"]}
            - id: {e["Id"]}
            - accountType {e["AccountType"]}
            - type: {e["Type"]}
            - AccountId: {e["AccountId"]}
            - AccountName: {e["AccountName"]}
            - Digest: {e["Digest"]}
            - Labels: {e["Labels"]}
            - ImageLabels: {e["ImageLabels"]}
            - Tags: {e["Tags"]}
            - ImageTags: {e["ImageTags"]}
            - OperatingSystem: {e["OperatingSystem"]}
            - OperatingSystemType: {e["OperatingSystemType"]}
            - VirtualMachines: {e["VirtualMachines"]}
            """)
            print(e)


    def print_types(self,ent: list):
        types = {}
        for x in ent:
            x_type = x.get("Type")
            if x_type:
                if x_type in types:
                    types[x_type] = types[x_type] + 1
                else:
                    types[x_type] = 1
        
        for key,val in types.items():
            print(f"{key}: {val}")

