import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('calculators', '0001_initial'),
        ('pricing', '0001_initial'),
        ('workspace', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='TalkingFlyerProductionRequirements',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('session_key', models.CharField(blank=True, max_length=40)),
                ('script_review_required', models.BooleanField(default=False)),
                ('confirmed', models.BooleanField(default=False)),
                ('breakdown', models.JSONField(blank=True, default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('estimate', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='talking_flyer_requirements', to='pricing.costestimate')),
                ('owner', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='talking_flyer_requirements', to=settings.AUTH_USER_MODEL)),
                ('project', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='talking_flyer_requirements', to='workspace.project')),
            ],
            options={'ordering': ('-updated_at', '-created_at')},
        ),
        migrations.CreateModel(
            name='FlyerScene',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('name', models.CharField(max_length=160)), ('description', models.TextField(blank=True)),
                ('location', models.CharField(blank=True, max_length=200)), ('setting_type', models.CharField(default='other', max_length=24)),
                ('notes', models.TextField(blank=True)),
                ('requirements', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='scenes', to='calculators.talkingflyerproductionrequirements')),
            ],
        ),
        migrations.CreateModel(
            name='FlyerVoice',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('name', models.CharField(blank=True, max_length=160)),
                ('kind', models.CharField(choices=[('narration', 'Main narration'), ('character-dialogue', 'Character dialogue')], default='character-dialogue', max_length=24)),
                ('method', models.CharField(default='new_tts', max_length=24)), ('description', models.TextField(blank=True)),
                ('language', models.CharField(blank=True, max_length=80)), ('accent', models.CharField(blank=True, max_length=80)),
                ('notes', models.TextField(blank=True)),
                ('requirements', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='voices', to='calculators.talkingflyerproductionrequirements')),
            ],
        ),
        migrations.CreateModel(
            name='FlyerCharacter',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('name', models.CharField(max_length=160)), ('character_type', models.CharField(default='human', max_length=24)),
                ('description', models.TextField(blank=True)), ('speaks', models.BooleanField(default=False)),
                ('dialogue_reference', models.TextField(blank=True)), ('appearance_notes', models.TextField(blank=True)),
                ('existing_asset', models.BooleanField(default=False)),
                ('requirements', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='characters', to='calculators.talkingflyerproductionrequirements')),
                ('voice', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='characters', to='calculators.flyervoice')),
                ('scenes', models.ManyToManyField(blank=True, related_name='characters', to='calculators.flyerscene')),
            ],
        ),
        migrations.CreateModel(
            name='FlyerVisualAsset',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('name', models.CharField(max_length=160)), ('category', models.CharField(default='other', max_length=48)),
                ('description', models.TextField(blank=True)), ('exists_already', models.BooleanField(default=False)),
                ('shared', models.BooleanField(default=True)), ('product_reference', models.CharField(blank=True, max_length=160)),
                ('consistency_notes', models.TextField(blank=True)), ('notes', models.TextField(blank=True)),
                ('character', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='visual_assets', to='calculators.flyercharacter')),
                ('requirements', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='assets', to='calculators.talkingflyerproductionrequirements')),
                ('scenes', models.ManyToManyField(blank=True, related_name='assets', to='calculators.flyerscene')),
                ('variation_of', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='variations', to='calculators.flyervisualasset')),
            ],
        ),
        migrations.CreateModel(
            name='FlyerAudioRequirement',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('name', models.CharField(max_length=160)), ('kind', models.CharField(default='music', max_length=24)),
                ('description', models.TextField(blank=True)), ('exists_already', models.BooleanField(default=False)),
                ('duration_seconds', models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True)), ('notes', models.TextField(blank=True)),
                ('requirements', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='audio_requirements', to='calculators.talkingflyerproductionrequirements')),
                ('scenes', models.ManyToManyField(blank=True, related_name='audio_requirements', to='calculators.flyerscene')),
            ],
        ),
    ]
