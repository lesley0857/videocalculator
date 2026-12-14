"""
Calculation history and session models.
"""
import uuid
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _
from apps.products.models import Product


class CalculationRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='calculations',
        null=True,
        blank=True,
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name='calculations',
    )
    inputs = models.JSONField(_('inputs payload'), default=dict)
    results = models.JSONField(_('results payload'), default=dict)
    created_at = models.DateTimeField(_('calculated at'), auto_now_add=True)

    class Meta:
        verbose_name = _('calculation record')
        verbose_name_plural = _('calculation records')
        ordering = ['-created_at']

    def __str__(self):
        return f"Calculation {self.id} ({self.product.name})"


class TalkingFlyerProductionRequirements(models.Model):
    """Manual, user-confirmed production breakdown for a Talking Flyer draft or estimate."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='talking_flyer_requirements',
        null=True,
        blank=True,
    )
    project = models.ForeignKey(
        'workspace.Project',
        on_delete=models.PROTECT,
        related_name='talking_flyer_requirements',
        null=True,
        blank=True,
    )
    estimate = models.ForeignKey(
        'pricing.CostEstimate',
        on_delete=models.PROTECT,
        related_name='talking_flyer_requirements',
        null=True,
        blank=True,
    )
    session_key = models.CharField(max_length=40, blank=True)
    script_review_required = models.BooleanField(default=False)
    confirmed = models.BooleanField(default=False)
    breakdown = models.JSONField(default=dict, blank=True)
    catalogue_selections = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-updated_at', '-created_at')

    def clean(self):
        super().clean()
        if self.owner_id and self.project_id and self.project.owner_id != self.owner_id:
            raise ValidationError(_('The project must belong to the requirements owner'))
        if self.owner_id and self.estimate_id and self.estimate.owner_id != self.owner_id:
            raise ValidationError(_('The estimate must belong to the requirements owner'))
        if self.project_id and self.estimate_id and self.estimate.project_id != self.project_id:
            raise ValidationError(_('The estimate must belong to the selected project'))

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class FlyerCharacter(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requirements = models.ForeignKey(TalkingFlyerProductionRequirements, on_delete=models.CASCADE, related_name='characters')
    name = models.CharField(max_length=160)
    character_type = models.CharField(max_length=24, default='human')
    description = models.TextField(blank=True)
    speaks = models.BooleanField(default=False)
    dialogue_reference = models.TextField(blank=True)
    appearance_notes = models.TextField(blank=True)
    existing_asset = models.BooleanField(default=False)
    scenes = models.ManyToManyField('FlyerScene', blank=True, related_name='characters')
    voice = models.ForeignKey('FlyerVoice', null=True, blank=True, on_delete=models.SET_NULL, related_name='characters')

    def __str__(self): return self.name


class FlyerScene(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requirements = models.ForeignKey(TalkingFlyerProductionRequirements, on_delete=models.CASCADE, related_name='scenes')
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    location = models.CharField(max_length=200, blank=True)
    setting_type = models.CharField(max_length=24, default='other')
    notes = models.TextField(blank=True)

    def __str__(self): return self.name


class FlyerVoice(models.Model):
    class Kind(models.TextChoices):
        NARRATION = 'narration', 'Main narration'
        DIALOGUE = 'character-dialogue', 'Character dialogue'
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requirements = models.ForeignKey(TalkingFlyerProductionRequirements, on_delete=models.CASCADE, related_name='voices')
    name = models.CharField(max_length=160, blank=True)
    kind = models.CharField(max_length=24, choices=Kind.choices, default=Kind.DIALOGUE)
    method = models.CharField(max_length=24, default='new_tts')
    description = models.TextField(blank=True)
    language = models.CharField(max_length=80, blank=True)
    accent = models.CharField(max_length=80, blank=True)
    notes = models.TextField(blank=True)


class FlyerVisualAsset(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requirements = models.ForeignKey(TalkingFlyerProductionRequirements, on_delete=models.CASCADE, related_name='assets')
    name = models.CharField(max_length=160)
    category = models.CharField(max_length=48, default='other')
    description = models.TextField(blank=True)
    exists_already = models.BooleanField(default=False)
    shared = models.BooleanField(default=True)
    character = models.ForeignKey(FlyerCharacter, null=True, blank=True, on_delete=models.SET_NULL, related_name='visual_assets')
    product_reference = models.CharField(max_length=160, blank=True)
    scenes = models.ManyToManyField(FlyerScene, blank=True, related_name='assets')
    consistency_notes = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    variation_of = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='variations')


class FlyerAudioRequirement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requirements = models.ForeignKey(TalkingFlyerProductionRequirements, on_delete=models.CASCADE, related_name='audio_requirements')
    name = models.CharField(max_length=160)
    kind = models.CharField(max_length=24, default='music')
    description = models.TextField(blank=True)
    exists_already = models.BooleanField(default=False)
    duration_seconds = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    scenes = models.ManyToManyField(FlyerScene, blank=True, related_name='audio_requirements')
    notes = models.TextField(blank=True)

