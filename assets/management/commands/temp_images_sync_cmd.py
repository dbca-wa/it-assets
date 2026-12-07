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
        e_types = {x.get("Type") for x in entities}
        print(f"total: {len(entities)}")
        print(e_types)

