from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """A person who can sign in and manage a business's inventory.

    Matches the USERS entity in the ERD (user_id, name, email, password, role),
    plus a link to the business the user works for.
    """

    class Role(models.TextChoices):
        ADMIN = "admin", "Administrator"
        STAFF = "staff", "Staff"

    full_name = models.CharField("name", max_length=150)
    email = models.EmailField("email address", unique=True)
    phone = models.CharField(max_length=20, blank=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.ADMIN)
    business = models.ForeignKey(
        "businesses.Business",
        on_delete=models.CASCADE,
        related_name="members",
        null=True,
        blank=True,
        help_text="The business this user belongs to.",
    )

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return self.full_name or self.email or self.username

    def get_full_name(self):
        return self.full_name or super().get_full_name()

    @property
    def is_business_admin(self):
        return self.role == self.Role.ADMIN
