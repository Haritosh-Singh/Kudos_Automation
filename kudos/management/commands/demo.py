import os

from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

from kudos.models import User


class Command(BaseCommand):
    help = "Create three fictional accounts on a fresh development database."

    def handle(self, **options):
        password = os.environ["DEMO_PASSWORD"]
        group, _ = Group.objects.get_or_create(name="Moderators")
        group.permissions.add(
            Permission.objects.get(content_type__app_label="kudos", codename="moderate")
        )
        for name, team in [
            ("Maya Chen", "Design"),
            ("Sam Ortiz", "Engineering"),
            ("Jo Patel", "People"),
        ]:
            first, last = name.split()
            if not User.objects.filter(username=first.lower()).exists():
                user = User.objects.create_user(
                    first.lower(),
                    password=password,
                    first_name=first,
                    last_name=last,
                    team=team,
                )
                if first == "Jo":
                    user.groups.add(group)
