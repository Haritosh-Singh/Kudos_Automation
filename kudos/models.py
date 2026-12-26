from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import F, Q


class User(AbstractUser):
    team = models.CharField(max_length=100)

    class Meta(AbstractUser.Meta):
        permissions = [("moderate", "Moderate kudos")]

    @property
    def label(self):
        return self.get_full_name() or self.username


class Kudos(models.Model):
    sender = models.ForeignKey(User, models.PROTECT, related_name="sent")
    recipient = models.ForeignKey(User, models.PROTECT, related_name="received")
    message = models.CharField(max_length=500, null=True)
    request_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)
    is_visible = models.BooleanField(default=True)
    deleted_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["sender", "request_id"], name="one_request"
            ),
            models.CheckConstraint(
                condition=~Q(sender=F("recipient")), name="other_employee"
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        deleted_at__isnull=True,
                        message__isnull=False,
                        message__regex=r"\S",
                    )
                    | Q(
                        deleted_at__isnull=False, message__isnull=True, is_visible=False
                    )
                ),
                name="valid_content",
            ),
        ]
        indexes = [
            models.Index(
                fields=["-created_at", "-id"],
                condition=Q(is_visible=True, deleted_at=None),
                name="feed",
            ),
            models.Index(fields=["sender", "-created_at"], name="recent_by_sender"),
        ]


class ModerationEvent(models.Model):
    kudos = models.ForeignKey(Kudos, models.PROTECT, related_name="events")
    moderated_by = models.ForeignKey(User, models.PROTECT)
    moderated_at = models.DateTimeField(auto_now_add=True)
    action = models.CharField(
        max_length=7, choices=[(a, a) for a in ("hide", "restore", "delete")]
    )
    reason_for_moderation = models.CharField(max_length=250)
