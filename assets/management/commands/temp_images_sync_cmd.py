import logging

from django.core.management.base import BaseCommand

from assets.tenable_requests import tenable_export_images, tenable_export_image_vulns


class Command(BaseCommand):
    help = ""

    logger = logging.getLogger("assets")

    def handle(self, *args, **options):
        """
        """
        # entities = tenable_export_images()
        nodes = tenable_export_image_vulns()
        self.print_fields(nodes)

    def print_fields(self,ent:list):
        for item in ent.items():
            print("\n")
            for key,val in item:
                print(f"- {key}: {val}")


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

