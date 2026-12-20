from django.db import models


class OpenAICall(models.Model):
    purpose = models.CharField(max_length=32)
    blocked = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["purpose", "created_at"], name="openai_call_purpose_at"),
        ]
