from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.pricing.models import CostEstimate, ProviderOffering
from apps.video_registry.models import Provider, VideoModel
from apps.workspace.models import Project


class LocalCatalogueImportTests(TestCase):
    def test_import_merges_catalogue_without_overwriting_existing_rows_or_user_data(self):
        provider = Provider.objects.create(name='Existing OpenAI name', slug='openai')
        call_command('import_local_catalogue', stdout=StringIO())

        provider.refresh_from_db()
        self.assertEqual(provider.name, 'Existing OpenAI name')
        self.assertTrue(ProviderOffering.objects.filter(provider=provider, slug='chatgpt').exists())
        video_model = VideoModel.objects.get(provider=provider, slug='gpt-5-mini')
        self.assertTrue(video_model.offerings.exists())
        catalogue = self.client.get(
            reverse('pricing:stage-catalogue'),
            {'calculator_type': 'video_generation', 'stage_id': 'video_generation_animation'},
        )
        self.assertEqual(catalogue.status_code, 200)
        self.assertTrue(catalogue.json()['models'])
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(Project.objects.count(), 0)
        self.assertEqual(CostEstimate.objects.count(), 0)

        counts = (Provider.objects.count(), ProviderOffering.objects.count(), VideoModel.objects.count())
        call_command('import_local_catalogue', stdout=StringIO())
        self.assertEqual(
            (Provider.objects.count(), ProviderOffering.objects.count(), VideoModel.objects.count()),
            counts,
        )

    def test_missing_fixture_is_reported(self):
        with patch('apps.pricing.management.commands.import_local_catalogue.FIXTURE_PATH') as fixture_path:
            fixture_path.read_text.side_effect = OSError('fixture unavailable')
            with self.assertRaisesRegex(CommandError, 'Could not read the local catalogue fixture'):
                call_command('import_local_catalogue', stdout=StringIO())
