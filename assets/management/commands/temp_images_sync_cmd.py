import logging

from django.core.management.base import BaseCommand

from assets.tenable_requests import get_tenable_images


class Command(BaseCommand):
    help = ""

    logger = logging.getLogger("assets")

    def handle(self, *args, **options):
        """
        """
        entities = get_tenable_images()
        # self.print_types(entities)
        for e in entities:
            print(e)


    def print_types(self,entities: list):
        types = {}
        for x in entities:
            x_type = x.get("Type")
            if x_type:
                if x_type in types:
                    types[x_type] = types[x_type] + 1
                else:
                    types[x_type] = 1
        
        for key,val in types.items():
            print(f"{key}: {val}")

