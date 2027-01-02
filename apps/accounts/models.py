import hashlib
import secrets

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    class Role(models.TextChoices):
        CEO = "CEO", "CEO"
        VENDOR_MANAGER = "VENDOR_MANAGER", "Vendor Manager"
        CA = "CA", "CA (Chartered Accountant)"
        SALES = "SALES", "Sales"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.SALES,
        db_index=True,
    )
    phone = models.CharField(max_length=30, blank=True)
    department = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["username"]

    def __str__(self):
        full = self.get_full_name()
        return f"{full or self.username} ({self.get_role_display()})"

    @property
    def is_ceo(self):
        return self.role == self.Role.CEO or self.is_superuser

    @property
    def is_vendor_manager(self):
        return self.role == self.Role.VENDOR_MANAGER

    @property
    def is_ca(self):
        return self.role == self.Role.CA

    @property
    def is_sales(self):
        return self.role == self.Role.SALES

    @property
    def effective_role(self):
        return self.Role.CEO if self.is_superuser else self.role

    def save(self, *args, **kwargs):
        if self._state.adding and self.is_superuser and self.role == self.Role.SALES:
            self.role = self.Role.CEO
        super().save(*args, **kwargs)


class APIToken(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="api_tokens")
    name = models.CharField(max_length=120)
    prefix = models.CharField(max_length=16, db_index=True)
    token_hash = models.CharField(max_length=64, unique=True, db_index=True)
    is_active = models.BooleanField(default=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.prefix}…)"

    @staticmethod
    def hash_token(raw_token: str) -> str:
        return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    @classmethod
    def generate(cls, user: User, name: str, expires_at=None):
        raw_token = f"np_{secrets.token_urlsafe(32)}"
        obj = cls.objects.create(
            user=user,
            name=name,
            prefix=raw_token[:11],
            token_hash=cls.hash_token(raw_token),
            expires_at=expires_at,
        )
        return obj, raw_token

    def is_valid(self) -> bool:
        if not self.is_active or not self.user.is_active:
            return False
        if self.expires_at and self.expires_at <= timezone.now():
            return False
        return True
