from django.core.management.base import BaseCommand, CommandError

from pos.models import User


class Command(BaseCommand):
    help = "Set the 4-digit approval PIN for an owner account: set_owner_pin <username> <pin>"

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("pin")

    def handle(self, *args, **opts):
        try:
            user = User.objects.get(username=opts["username"])
        except User.DoesNotExist:
            raise CommandError("No such user.")
        if not user.is_owner:
            raise CommandError("That user is not an OWNER. Change the role in the admin first.")
        user.set_owner_pin(opts["pin"])
        user.save(update_fields=["owner_pin_hash"])
        self.stdout.write(self.style.SUCCESS(f"PIN updated for {user.username}."))
