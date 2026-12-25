import os
from django.core.management.base import BaseCommand
from api.models import User, Restaurant, Rider

class Command(BaseCommand):
    help = "Create demo logins (safe to run many times)."
    def handle(self, *args, **options):
        for role in ("customer","restaurant","rider"):
            user, new = User.objects.get_or_create(username="demo_"+role, defaults={"role":role})
            if new: user.set_password("DemoPass123"); user.save()
            if role=="restaurant": Restaurant.objects.get_or_create(user=user, defaults={"name":"Demo Kitchen"})
            if role=="rider": Rider.objects.get_or_create(user=user)
        password = os.getenv("ADMIN_PASSWORD")
        if password and not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", password=password, role="admin")
        self.stdout.write("Demo users ready")
