"""Seed only first-party, researched catalogue entries without overwriting rows."""
from datetime import date, datetime, timezone
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.db import transaction
from django.db.models import Q

from apps.pricing.models import CreditPackage, ModelPricing, ProductionTool, ProductionToolPricing, SubscriptionPlan
from apps.video_registry.models import (
    AccessRoute, Capability, Evidence, Provider, ProviderOffering, Specialty, VideoModel, Workflow,
)


CHECKED_AT = datetime(2026, 11, 17, 10, 0, tzinfo=timezone.utc)
EFFECTIVE_FROM = datetime(2026, 11, 17, 0, 0, tzinfo=timezone.utc)
RESEARCHED_AT = datetime(2026, 11, 23, 9, 0, tzinfo=timezone.utc)
RESEARCH_EFFECTIVE_FROM = datetime(2026, 11, 23, 0, 0, tzinfo=timezone.utc)
TASK_019C_EFFECTIVE_FROM = datetime(2026, 11, 23, 9, 0, tzinfo=timezone.utc)

SOURCES = {
    'openai_plus': 'https://help.openai.com/en/articles/6950777-what-is-chatgpt-plus',
    'openai_regions': 'https://help.openai.com/en/articles/7947663-chatgpt-supported-countries',
    'anthropic_plans': 'https://support.anthropic.com/en/articles/11049762-choosing-a-claude-ai-plan',
    'anthropic_regions': 'https://www.anthropic.com/legal/supported-regions',
    'google_video': 'https://ai.google.dev/gemini-api/docs/models/gemini-omni-flash',
    'google_pricing': 'https://ai.google.dev/gemini-api/docs/pricing',
    'google_gemini_36_flash': 'https://ai.google.dev/gemini-api/docs/models',
    'google_gemini_36_flash_pricing': 'https://ai.google.dev/gemini-api/docs/pricing',
    'google_regions': 'https://ai.google.dev/gemini-api/docs/available-regions',
    'google_veo_cloud': 'https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/veo/3-1-generate.md',
    'google_cloud_prices': 'https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing',
    'elevenlabs_api': 'https://elevenlabs.io/pricing/api',
    'canva_plans': 'https://www.canva.com/pricing/?countryCode=us&currency=USD',
    'capcut_plans': 'https://www.capcut.com/pricing',
    'capcut_regional': 'https://www.capcut.com/help/how-much-does-capcut-pro-cost',
    'openai_api_prices': 'https://platform.openai.com/pricing/',
    'openai_models': 'https://developers.openai.com/api/docs/models',
    'openai_chatgpt_pricing': 'https://chatgpt.com/pricing/',
    'openai_pro_tiers': 'https://help.openai.com/en/articles/9793128-about-chatgpt-pro-tiers',
    'openai_gpt_image_15': 'https://developers.openai.com/api/docs/models/gpt-image-1.5',
    'anthropic_sonnet_46': 'https://platform.claude.com/docs/en/models/sonnet-4-6/overview',
    'anthropic_models': 'https://platform.claude.com/docs/en/models/overview',
    'anthropic_api_prices': 'https://platform.claude.com/docs/en/about-claude/pricing',
    'anthropic_plans_current': 'https://claude.com/pricing',
    'mistral_small_4': 'https://docs.mistral.ai/models/mistral-small-4-0-26-03',
    'mistral_api_prices': 'https://docs.mistral.ai/inference/pricing?currency=usd',
    'mistral_plans': 'https://mistral.ai/pricing/',
    'runway_api_prices': 'https://docs.dev.runwayml.com/guides/pricing/',
    'runway_api_models': 'https://docs.dev.runwayml.com/guides/models/',
    'google_omni_preview': 'https://ai.google.dev/gemini-api/docs/pricing',
    'google_deprecations': 'https://ai.google.dev/gemini-api/docs/deprecations',
    'google_ai_plans': 'https://one.google.com/about/google-ai-plans/',
    'pexels_license': 'https://www.pexels.com/license/',
    'davinci_resolve': 'https://www.blackmagicdesign.com/products/davinciresolve',
}


class Command(BaseCommand):
    help = 'Import the reviewed first-party provider catalogue; defaults to a rollback-only dry run.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Commit the import (otherwise perform a dry run).')

    def handle(self, *args, **options):
        self.created = 0
        self.updated = 0
        self.unchanged = 0
        self.failed = 0
        self.incomplete = 0
        self.unverified = 0
        try:
            with transaction.atomic():
                self._populate()
                self._correct_future_dated_evidence()
                summary = self._summary()
                if not options['apply']:
                    self.stdout.write('DRY RUN — ' + summary)
                    transaction.set_rollback(True)
                    return
            self.stdout.write(self.style.SUCCESS('APPLIED — ' + summary))
        except Exception as exc:
            self.failed += 1
            raise CommandError(f'Catalogue population rolled back. {self._summary()}; error: {exc}') from exc

    def _get(self, model, key, defaults):
        row, created = model.objects.get_or_create(**key, defaults=defaults)
        self.created += int(created)
        self.unchanged += int(not created)
        if hasattr(row, 'verification_status'):
            self.unverified += int(row.verification_status in ('unverified', 'partially_verified', 'not_verified', 'not_available'))
        if isinstance(row, ModelPricing) and (not row.is_active or row.verification_status == 'not_available'):
            self.incomplete += 1
        return row

    def _summary(self):
        return (f'created={self.created}; updated={self.updated}; skipped={self.unchanged}; failed={self.failed}; '
                f'incomplete={self.incomplete}; unverified={self.unverified}')

    def _specialty(self, slug):
        return Specialty.objects.get(slug=slug)

    def _provider(self, name, slug, category, url, specialties, description):
        row = self._get(Provider, {'slug': slug}, {
            'name': name, 'category': category, 'website_url': url,
            'description': description, 'status': Provider.Status.ACTIVE,
        })
        if not row.specialties.exists():
            row.specialties.add(*(self._specialty(x) for x in specialties))
        return row

    def _offering(self, provider, name, slug, kind, specialties, url, reference, description):
        row = self._get(ProviderOffering, {'provider': provider, 'slug': slug}, {
            'name': name, 'offering_type': kind, 'website_url': url,
            'reference_url': reference, 'description': description,
            'is_active': True,
        })
        if not row.specialties.exists():
            row.specialties.add(*(self._specialty(x) for x in specialties))
        return row

    def _plan(self, provider, offering, name, slug, price, period, source, note, *, included=None,
              active=False, terms=None, effective_from=EFFECTIVE_FROM, checked_at=CHECKED_AT):
        return self._get(SubscriptionPlan, {'provider_offering': offering, 'slug': slug}, {
            'provider': provider, 'name': name, 'subscription_price': Decimal(price),
            'currency': 'USD', 'period': period, 'effective_from': effective_from,
            'is_active': active, 'verification_status': 'officially_documented',
            'source_url': source, 'checked_at': checked_at,
            'evidence_description': f'Official first-party plan page checked {checked_at.date().isoformat()}.',
            'notes': note, 'included_quantity': Decimal(included) if included else None,
            'included_unit': 'characters' if included else '',
            'terms': terms or {},
            'allocation_method': ProductionToolPricing.Allocation.MANUAL if active else '',
        })

    def _record_plan(self, offering, provider, name, slug, price, period, source, note, *, terms=None):
        return self._plan(provider, offering, name, slug, price, period, source, note,
            active=True, terms=terms, effective_from=RESEARCH_EFFECTIVE_FROM, checked_at=RESEARCHED_AT)

    def _note_if_empty(self, offering, note):
        if not offering.notes:
            offering.notes = note
            offering.save(update_fields=['notes', 'updated_at'])

    def _populate(self):
        script = 'scriptwriting-creative-development'
        image = 'image-visual-asset-creation'
        video = 'video-generation-animation'
        voice = 'voice-narration'
        editing = 'editing-finishing'

        openai = self._provider('OpenAI', 'openai', 'AI platform', 'https://openai.com', [script, image],
            'OpenAI provides ChatGPT subscriptions and a separately billed developer API.')
        chatgpt = self._offering(openai, 'ChatGPT', 'chatgpt', ProviderOffering.OfferingType.PRODUCT,
            [script, image], 'https://chatgpt.com', SOURCES['openai_plus'],
            'Consumer application for writing and supported image capabilities; API access is separate.')
        self._plan(openai, chatgpt, 'ChatGPT Plus (US list price)', 'chatgpt-plus-us', '20.00',
            SubscriptionPlan.Period.MONTHLY, SOURCES['openai_plus'],
            'US list price. API usage is billed separately; regional checkout price and taxes must be confirmed. Not exposed as a locally priced plan.', active=False)
        self._offering(openai, 'OpenAI API', 'openai-api', ProviderOffering.OfferingType.API,
            [script, image], 'https://platform.openai.com', 'https://platform.openai.com/pricing/',
            'Developer API. Token-based text/image pricing is researched but not expressible by the existing video-generation pricing contract.')

        anthropic = self._provider('Anthropic', 'anthropic', 'AI platform', 'https://www.anthropic.com', [script],
            'Anthropic provides Claude consumer plans and a separately billed developer platform.')
        claude = self._offering(anthropic, 'Claude', 'claude', ProviderOffering.OfferingType.PRODUCT,
            [script], 'https://claude.ai', SOURCES['anthropic_plans'],
            'Consumer assistant for writing and creative development; API access is separate.')
        self._plan(anthropic, claude, 'Claude Pro (US list price)', 'claude-pro-us', '20.00',
            SubscriptionPlan.Period.MONTHLY, SOURCES['anthropic_plans'],
            'US monthly list price. Local billing varies by region. Nigeria is listed in the current supported-regions policy. API usage is separate.', active=False)
        claude_api = self._offering(anthropic, 'Claude API', 'claude-api', ProviderOffering.OfferingType.API,
            [script], 'https://platform.claude.com', 'https://platform.claude.com/docs/en/about-claude/pricing',
            'Developer API. Token-based input/output billing is not representable in the existing project calculator contract.')
        self._get(ProductionTool, {'slug': 'claude-api-scriptwriting'}, {
            'provider': anthropic, 'offering': claude_api, 'name': 'Claude API Scriptwriting',
            'kind': ProductionTool.Kind.METERED_SERVICE, 'activities': ['script'],
            'production_stages': ['script_creative_development'],
            'description': 'Claude API can assist with scripts. Token usage and cost depend on prompt/output volume; use a manual cost assumption because this calculator does not derive script token counts.'})

        google = self._provider('Google', 'google', 'Cloud and AI platform', 'https://ai.google.dev', [video],
            'Gemini API and Gemini Enterprise Agent Platform provide distinct video model access routes.')
        gemini_api = self._offering(google, 'Gemini API', 'gemini-api', ProviderOffering.OfferingType.API,
            [video], 'https://ai.google.dev/gemini-api', SOURCES['google_video'],
            'Developer API offering. Nigeria appears in the current published Gemini API supported-region list.')
        omni = self._get(VideoModel, {'provider': google, 'slug': 'gemini-omni-flash', 'version': 'gemini-omni-1.1-flash'}, {
            'name': 'Gemini Omni Flash', 'family': 'Gemini Omni Flash',
            'description': 'Stable Gemini API model for conversational video generation and editing.',
            'documentation_url': SOURCES['google_video'], 'api_documentation_url': SOURCES['google_video'],
            'release_date': date(2026, 8, 1), 'status': VideoModel.Status.ACTIVE,
            'verification_status': VideoModel.Verification.VERIFIED,
        })
        omni.offerings.add(gemini_api)
        video_workflow = Workflow.objects.get(slug='text-to-video')
        omni.workflows.add(video_workflow)
        api_route = self._get(AccessRoute, {'offering': gemini_api, 'name': 'Gemini API pay-as-you-go'}, {
            'route_type': AccessRoute.RouteType.API, 'pricing_method': AccessRoute.PricingMethod.PER_SECOND,
            'description': 'Paid Gemini API route; use account-specific quotas and billing terms.', 'is_active': True,
        })
        api_route.video_models.add(omni)
        capabilities = [
            ('text_to_video', 'Text to video', Capability.Status.SUPPORTED, Capability.InputType.FLAG, 'supported', [], '', None, None),
            ('image_to_video', 'Image to video', Capability.Status.SUPPORTED, Capability.InputType.FLAG, 'supported', [], '', None, None),
            ('video_extension', 'Video extension and editing', Capability.Status.SUPPORTED, Capability.InputType.FLAG, 'supported', [], '', None, None),
            ('native_audio', 'Native audio', Capability.Status.SUPPORTED, Capability.InputType.FLAG, 'supported', [], '', None, None),
            ('generation_duration_seconds', 'Output video duration', Capability.Status.SUPPORTED, Capability.InputType.NUMBER, '', [], 'seconds', Decimal('3'), Decimal('10')),
            ('resolution', 'Output resolution', Capability.Status.SUPPORTED, Capability.InputType.SELECT, '', ['360p', '720p', '1080p', '4K'], '', None, None),
            ('frame_rate', 'Output frame rate', Capability.Status.SUPPORTED, Capability.InputType.SELECT, '', ['24'], 'fps', None, None),
        ]
        for key, label, status, input_type, value, allowed, unit, minv, maxv in capabilities:
            capability = self._get(Capability, {'model': omni, 'workflow': video_workflow, 'key': key}, {
                'label': label, 'status': status, 'input_type': input_type, 'value': value,
                'allowed_values': allowed, 'unit': unit, 'minimum_value': minv, 'maximum_value': maxv,
            })
            self._get(Evidence, {'model': omni, 'capability': capability, 'source_url': SOURCES['google_video']}, {
                'classification': Evidence.Classification.OFFICIAL, 'status': Evidence.Status.CURRENT,
                'source_title': 'Gemini Omni Flash model documentation', 'verified_at': CHECKED_AT,
                'verified_by': 'Task 012 research', 'notes': 'Checked against first-party model and video documentation on 2026-11-17.',
            })
        # Google's published video-output rate is derived from 17.50 USD / million
        # output tokens at 5,792 tokens/second (0.10136 USD/second). The endpoint
        # also bills input tokens, which this app cannot represent, so keep this
        # research row inactive to prevent a false complete estimate.
        self._get(ModelPricing, {'video_model': omni, 'workflow': video_workflow, 'access_route': api_route,
                                 'method': ModelPricing.Method.PER_SECOND, 'configuration': {},
                                 'effective_from': EFFECTIVE_FROM}, {
            'rate': Decimal('0.10136000'), 'unit': ModelPricing.Unit.SECOND, 'currency': 'USD',
            'is_active': False, 'verification_status': 'calculated_or_derived',
            'source_url': SOURCES['google_pricing'], 'checked_at': CHECKED_AT,
            'evidence_description': 'Derived: $17.50 / 1,000,000 video output tokens × 5,792 tokens/second = $0.10136/video second.',
            'administrative_notes': 'Inactive because input text/image/audio token charges are additional and the calculator cannot represent them. Do not enable until the cost contract supports those inputs.',
        })

        # Google Cloud Veo uses a distinct fixed-quota route and US-central1
        # endpoint; keep that route explicit instead of conflating it with the
        # Gemini Developer API. Its price is per output generation count.
        cloud = self._offering(google, 'Gemini Enterprise Agent Platform', 'gemini-enterprise-agent-platform',
            ProviderOffering.OfferingType.API, [video], 'https://cloud.google.com/vertex-ai',
            SOURCES['google_veo_cloud'], 'Google Cloud video model access; these Veo endpoints are in us-central1 and use the documented fixed-quota route.')
        workflows = [Workflow.objects.get(slug='text-to-video'), Workflow.objects.get(slug='image-to-video')]
        for name, slug, version, resolution_values, rates in (
            ('Veo 3.1', 'veo-3-1', 'veo-3.1-generate-001', ['720p', '1080p', '4k'], {
                ('native_audio', '720p'): '0.40', ('native_audio', '1080p'): '0.40', ('native_audio', '4k'): '0.60',
                ('video_only', '720p'): '0.20', ('video_only', '1080p'): '0.20', ('video_only', '4k'): '0.40',
            }),
            ('Veo 3.1 Fast', 'veo-3-1-fast', 'veo-3.1-fast-generate-001', ['720p', '1080p'], {
                ('native_audio', '720p'): '0.10', ('native_audio', '1080p'): '0.12',
                ('video_only', '720p'): '0.08', ('video_only', '1080p'): '0.10',
            }),
        ):
            model = self._get(VideoModel, {'provider': google, 'slug': slug, 'version': version}, {
                'name': name, 'family': 'Veo 3.1',
                'description': 'Google Cloud Veo video generation; exact capabilities and output configuration are evidence-backed.',
                'documentation_url': SOURCES['google_veo_cloud'], 'api_documentation_url': SOURCES['google_veo_cloud'],
                'release_date': date(2025, 11, 17), 'status': VideoModel.Status.ACTIVE,
                'verification_status': VideoModel.Verification.VERIFIED,
            })
            model.offerings.add(cloud)
            model.workflows.add(*workflows)
            route = self._get(AccessRoute, {'offering': cloud, 'name': f'{name} us-central1 fixed-quota API'}, {
                'route_type': AccessRoute.RouteType.API, 'pricing_method': AccessRoute.PricingMethod.PER_USE,
                'description': 'Use the us-central1 endpoint with the published fixed-quota access mode and an active Cloud Billing account.',
                'notes': 'Price is per generated output count. Cloud account eligibility, quota, billing currency, and Nigerian VAT are account-specific.',
                'is_active': True,
            })
            route.video_models.add(model)
            verified_values = [
                ('text_to_video', 'Text to video', Capability.InputType.FLAG, 'supported', [], '', None, None),
                ('image_to_video', 'Image to video', Capability.InputType.FLAG, 'supported', [], '', None, None),
                ('native_audio', 'Native generated audio', Capability.InputType.FLAG, 'supported', [], '', None, None),
                ('video_only', 'Video only (without generated audio)', Capability.InputType.FLAG, '', [], '', None, None),
                ('resolution', 'Output resolution', Capability.InputType.SELECT, '', resolution_values, '', None, None),
                ('aspect_ratio', 'Aspect ratio', Capability.InputType.SELECT, '', ['16:9', '9:16'], '', None, None),
                ('generation_duration_seconds', 'Generation duration', Capability.InputType.SELECT, '', ['4', '6', '8'], 'seconds', None, None),
                ('max_outputs_per_prompt', 'Maximum outputs per prompt', Capability.InputType.FLAG, 'Up to 4 outputs per prompt', [], 'outputs', None, None),
            ]
            for key, label, input_type, value, allowed, unit, minv, maxv in verified_values:
                for workflow in workflows:
                    capability = self._get(Capability, {'model': model, 'workflow': workflow, 'key': key}, {
                        'label': label, 'status': Capability.Status.SUPPORTED, 'input_type': input_type,
                        'value': value, 'allowed_values': allowed, 'unit': unit,
                        'minimum_value': minv, 'maximum_value': maxv,
                        'notes': 'Verified from the Google Cloud model card and pricing documentation.',
                    })
                    source = SOURCES['google_cloud_prices'] if key in ('native_audio', 'video_only') else SOURCES['google_veo_cloud']
                    self._get(Evidence, {'model': model, 'capability': capability, 'source_url': source}, {
                        'classification': Evidence.Classification.OFFICIAL, 'status': Evidence.Status.CURRENT,
                        'source_title': 'Google Cloud Veo 3.1 model and pricing documentation',
                        'verified_at': CHECKED_AT, 'verified_by': 'Task 012 research',
                        'notes': 'The model card lists us-central1, output durations, aspect ratios, resolutions, and modality support. Price table distinguishes audio/video-only outputs.',
                    })
                    for w, _, _, price_table in ((workflows[0], 'text-to-video', '', rates), (workflows[1], 'image-to-video', '', rates)):
                        for audio_mode in ('native_audio', 'video_only'):
                            for resolution in resolution_values:
                                for aspect in ('16:9', '9:16'):
                                    for duration in ('4', '6', '8'):
                                        configuration = {'audio_mode': audio_mode, 'resolution': resolution,
                                                         'aspect_ratio': aspect, 'generation_duration_seconds': duration}
                                        self._get(ModelPricing, {'video_model': model, 'workflow': w,
                                                'access_route': route, 'method': ModelPricing.Method.FIXED_GENERATION,
                                                'configuration': configuration, 'effective_from': EFFECTIVE_FROM}, {
                                            'rate': Decimal(price_table[(audio_mode, resolution)]),
                                            'unit': ModelPricing.Unit.GENERATION, 'currency': 'USD',
                                            'is_active': True, 'verification_status': 'officially_documented',
                                            'source_url': SOURCES['google_cloud_prices'], 'checked_at': CHECKED_AT,
                                            'evidence_description': 'Official Google Cloud per-output-count price. The same published rate applies at each supported duration and aspect ratio.',
                                            'administrative_notes': f'Requires {route.name}; US endpoint; confirm the project quota, account billing currency, and taxes.',
                                        })

        eleven = self._provider('ElevenLabs', 'elevenlabs', 'Voice and audio platform', 'https://elevenlabs.io', [voice],
            'ElevenLabs publishes API text-to-speech rates per 1,000 characters.')
        eleven_api = self._offering(eleven, 'ElevenAPI', 'elevenapi', ProviderOffering.OfferingType.API,
            [voice], 'https://elevenlabs.io/pricing/api', SOURCES['elevenlabs_api'],
            'Developer API for speech synthesis. Voice is an optional production service, not a required video-generation charge.')
        for title, slug, rate in [('Text to Speech v3', 'elevenlabs-tts-v3', '0.10'),
                                  ('Text to Speech Flash/Turbo', 'elevenlabs-tts-flash-turbo', '0.05')]:
            tool = self._get(ProductionTool, {'slug': slug}, {
                'provider': eleven, 'offering': eleven_api, 'name': title,
                'kind': ProductionTool.Kind.METERED_SERVICE, 'activities': ['voice_narration'],
                'description': 'Optional externally invoked ElevenLabs TTS API service; the calculator makes no API call.',
                'is_active': True,
            })
            self._get(ProductionToolPricing, {'tool': tool, 'name': title + ' API usage',
                    'cost_type': ProductionToolPricing.CostType.USAGE,
                    'method': ProductionToolPricing.Method.PER_1000_UNITS, 'effective_from': EFFECTIVE_FROM}, {
                'rate': Decimal(rate), 'currency': 'USD', 'unit': 'characters', 'is_active': True,
                'verification_status': 'officially_documented', 'source_url': SOURCES['elevenlabs_api'],
                'checked_at': CHECKED_AT, 'evidence_description': f'Official published API rate: ${rate} per 1,000 characters.',
            })
        self.stdout.write('ElevenLabs tools attached to specialties: voice-narration, editing-finishing research pending.')

        # These US-listed subscriptions are retained for admin research, inactive
        # until regional checkout/pricing is captured for the customer location.
        canva = self._provider('Canva', 'canva', 'Design and editing platform', 'https://www.canva.com', [image, editing],
            'Canva supplies design, visual and video editing tools; prices and allowances vary by plan/region.')
        canva_offer = self._offering(canva, 'Canva', 'canva-web', ProviderOffering.OfferingType.SOFTWARE,
            [image, editing], 'https://www.canva.com', SOURCES['canva_plans'], 'Design and video finishing software.')
        canva_free = self._get(SubscriptionPlan, {'provider_offering': canva_offer, 'slug': 'canva-free'}, {
            'provider': canva, 'name': 'Canva Free', 'subscription_price': Decimal('0'), 'currency': 'USD',
            'period': SubscriptionPlan.Period.MONTHLY, 'effective_from': RESEARCH_EFFECTIVE_FROM,
            'is_active': True, 'verification_status': 'officially_documented', 'source_url': 'https://www.canva.com/pricing/',
            'checked_at': RESEARCHED_AT, 'evidence_description': 'Canva official pricing page lists a Free plan at USD 0; features and AI use are limited and vary by plan.',
            'notes': 'Free plan listing; paid features, premium stock and advanced AI allowances are not included.',
            'terms': {'commercial_use': 'conditional', 'usage_restrictions': ['Limited AI allowance; premium assets and features may require a paid plan.']},
        })
        self._plan(canva, canva_offer, 'Canva Pro (US annual list price)', 'canva-pro-us-annual', '144.00',
            SubscriptionPlan.Period.ANNUAL, SOURCES['canva_plans'],
            'US countryCode=us USD listing, $144/year. Regional and monthly checkout prices not inferred; inactive pending localized verification.', active=False)

        capcut = self._provider('CapCut', 'capcut', 'Video editing platform', 'https://www.capcut.com', [editing],
            'CapCut provides video editing and finishing software; official help states subscription pricing varies by region, device and promotions.')
        capcut_offer = self._offering(capcut, 'CapCut', 'capcut-app', ProviderOffering.OfferingType.SOFTWARE,
            [editing], 'https://www.capcut.com', SOURCES['capcut_plans'], 'Video editing and finishing software.')
        self._plan(capcut, capcut_offer, 'CapCut Pro (USD list price)', 'capcut-pro-us', '19.99',
            SubscriptionPlan.Period.MONTHLY, SOURCES['capcut_plans'],
            'Official page displays USD $19.99/month; official help says price varies by region, device and promotions. Inactive pending localized checkout verification.', active=False)

        canva_tool = self._get(ProductionTool, {'slug': 'canva-visual-editor'}, {
            'provider': canva, 'offering': canva_offer, 'name': 'Canva Visual Suite',
            'kind': ProductionTool.Kind.SUBSCRIPTION, 'activities': ['visual_assets', 'image_generation', 'editing', 'captions'],
            'production_stages': ['image_visual_assets', 'editing_finishing'],
            'description': 'Design, image/video editing, captions and stock-asset workspace. Plan allowances and asset licensing vary; check the selected plan and asset terms.'})
        self._get(ProductionToolPricing, {'tool': canva_tool, 'name': 'Canva Free plan allocation',
                'cost_type': ProductionToolPricing.CostType.SUBSCRIPTION, 'method': ProductionToolPricing.Method.MONTHLY_SUBSCRIPTION,
                'effective_from': RESEARCH_EFFECTIVE_FROM}, {
            'subscription_plan': canva_free, 'rate': Decimal('0'), 'currency': 'USD', 'unit': 'month',
            'allocation_method': ProductionToolPricing.Allocation.MANUAL, 'is_active': True,
            'verification_status': 'officially_documented', 'source_url': 'https://www.canva.com/pricing/',
            'checked_at': RESEARCHED_AT, 'evidence_description': 'The official pricing page lists the Free plan at USD 0/month. Free-plan capabilities and AI allowances are limited.'})
        self._get(ProductionTool, {'slug': 'capcut-video-editor'}, {
            'provider': capcut, 'offering': capcut_offer, 'name': 'CapCut Video Editor',
            'kind': ProductionTool.Kind.SUBSCRIPTION, 'activities': ['editing', 'captions', 'subtitles', 'color_correction', 'finishing'],
            'production_stages': ['editing_finishing'],
            'description': 'Timeline editing, captions, subtitles and finishing. Subscription price depends on region, device and offers; no regional price is assumed.'})

        blackmagic = self._provider('Blackmagic Design', 'blackmagic-design', 'Video production software',
            'https://www.blackmagicdesign.com', [editing],
            'DaVinci Resolve provides editing, color, visual effects and audio finishing.')
        resolve = self._offering(blackmagic, 'DaVinci Resolve', 'davinci-resolve', ProviderOffering.OfferingType.SOFTWARE,
            [editing], 'https://www.blackmagicdesign.com/products/davinciresolve', SOURCES['davinci_resolve'],
            'Free edition is available; Resolve Studio is a separate paid edition. The calculator does not assume a hardware or Studio purchase.')
        resolve_tool = self._get(ProductionTool, {'slug': 'davinci-resolve-free'}, {
            'provider': blackmagic, 'offering': resolve, 'name': 'DaVinci Resolve (Free)',
            'kind': ProductionTool.Kind.SUBSCRIPTION, 'activities': ['editing', 'color_correction', 'finishing'],
            'production_stages': ['editing_finishing'],
            'description': 'Free video editor for supported formats up to Ultra HD 3840×2160 at 60fps; some advanced features are in the separately sold Studio edition.'})
        self._get(ProductionToolPricing, {'tool': resolve_tool, 'name': 'DaVinci Resolve Free license',
                'cost_type': ProductionToolPricing.CostType.USAGE, 'method': ProductionToolPricing.Method.PER_UNIT,
                'effective_from': RESEARCH_EFFECTIVE_FROM}, {
            'rate': Decimal('0'), 'currency': 'USD', 'unit': 'project license', 'is_active': True,
            'verification_status': 'officially_documented', 'source_url': SOURCES['davinci_resolve'],
            'checked_at': RESEARCHED_AT, 'evidence_description': 'Blackmagic Design offers a DaVinci Resolve Free edition at no charge. Studio is a separate paid edition.'})

        pexels = self._provider('Pexels', 'pexels', 'Licensed stock imagery', 'https://www.pexels.com',
            [image, video, 'music-sound-effects'],
            'Stock photos and videos published under the Pexels license; depicted brands and people may carry separate rights.')
        pexels_offer = self._offering(pexels, 'Pexels Photos and Videos', 'pexels-stock', ProviderOffering.OfferingType.PRODUCT,
            [image, video], 'https://www.pexels.com', SOURCES['pexels_license'],
            'Free stock photos and videos. License prohibits resale/redistribution of unaltered assets and implied endorsement; check item-level rights where needed.')
        pexels_tool = self._get(ProductionTool, {'slug': 'pexels-stock-assets'}, {
            'provider': pexels, 'offering': pexels_offer, 'name': 'Pexels Stock Photos & Videos',
            'kind': ProductionTool.Kind.METERED_SERVICE, 'activities': ['stock_assets', 'visual_assets'],
            'production_stages': ['image_visual_assets', 'editing_finishing'],
            'description': 'Free stock image and video catalogue. Pexels license restrictions apply; depicted people, logos and trademarks may need separate clearance.'})
        self._get(ProductionToolPricing, {'tool': pexels_tool, 'name': 'Pexels asset license',
                'cost_type': ProductionToolPricing.CostType.USAGE, 'method': ProductionToolPricing.Method.PER_UNIT,
                'effective_from': RESEARCH_EFFECTIVE_FROM}, {
            'rate': Decimal('0'), 'currency': 'USD', 'unit': 'licensed asset', 'is_active': True,
            'verification_status': 'officially_documented', 'source_url': SOURCES['pexels_license'],
            'checked_at': RESEARCHED_AT, 'evidence_description': 'Pexels states that photos and videos can be downloaded and used for free, including commercial projects, subject to the Pexels license.'})

        self._populate_audio_tools(eleven, eleven_api)
        self._assign_stage_mappings()

        self._populate_formula_catalogue()

    def _populate_audio_tools(self, provider, offering):
        rows = [
            ('Eleven Music', 'elevenlabs-music', ['music', 'sound_effects'], 'voice_audio_production', 'music', '0.15', 'audio_minute', 'Music generation',
             'https://elevenlabs.io/pricing/api', 'Music is metered per generation; the published reference rate is expressed per audio minute. Advertising, film, TV, games and enterprise use require an additional music license.'),
            ('Eleven Sound Effects', 'elevenlabs-sound-effects', ['sound_effects'], 'voice_audio_production', 'sound effects', '0.12', 'audio_minute', 'Sound effects',
             'https://elevenlabs.io/pricing/api', 'Sound effects are metered per generation; reference rate is per audio minute.'),
            ('Eleven Voice Changer', 'elevenlabs-voice-changer', ['voice_replacement'], 'voice_audio_production', 'voice conversion', '0.12', 'audio_minute', 'Voice changer',
             'https://elevenlabs.io/pricing/api', 'Voice conversion rate per audio minute; cloning and use of a person’s voice require appropriate rights and consent.'),
            ('Eleven Voice Isolator', 'elevenlabs-voice-isolator', ['voice_replacement'], 'voice_audio_production', 'voice isolation', '0.12', 'audio_minute', 'Voice isolation',
             'https://elevenlabs.io/pricing/api', 'Voice isolation rate per audio minute.'),
            ('Eleven Dubbing v1', 'elevenlabs-dubbing-v1', ['dubbing', 'transcription'], 'editing_finishing', 'dubbing', '0.33', 'source_audio_minute', 'Dubbing v1 (automatic with watermark)',
             'https://elevenlabs.io/pricing/api', 'Automatic dubbing v1 reference rate with watermark, per source audio minute.'),
        ]
        for name, slug, activities, stage, activity, rate, unit, label, source, note in rows:
            tool = self._get(ProductionTool, {'slug': slug}, {
                'provider': provider, 'offering': offering, 'name': name,
                'kind': ProductionTool.Kind.METERED_SERVICE, 'activities': activities,
                'production_stages': [stage], 'description': note,
            })
            self._get(ProductionToolPricing, {'tool': tool, 'name': label,
                    'cost_type': ProductionToolPricing.CostType.USAGE,
                    'method': ProductionToolPricing.Method.PER_UNIT, 'effective_from': RESEARCH_EFFECTIVE_FROM}, {
                'rate': Decimal(rate), 'currency': 'USD', 'unit': unit, 'is_active': True,
                'verification_status': 'officially_documented', 'source_url': source, 'checked_at': RESEARCHED_AT,
                'evidence_description': note,
            })

    def _assign_stage_mappings(self):
        stage_by_model = {
            'claude-sonnet-4-6': ['script_creative_development'],
            'mistral-small-4': ['script_creative_development'],
            'seedance-2-5': ['video_generation_animation'],
            'scribe-v2': ['voice_audio_production', 'editing_finishing'],
            'gemini-omni-flash': ['video_generation_animation'],
            'veo-3-1': ['video_generation_animation'],
            'veo-3-1-fast': ['video_generation_animation'],
            'kling-3-standard': ['video_generation_animation'],
            'kling-o3-standard': ['video_generation_animation'],
            'kling-4-flash': ['video_generation_animation'],
            'seedance-2-5-flash': ['video_generation_animation'],
            'wan-3': ['video_generation_animation'],
            'hailuo-3': ['video_generation_animation'],
            'gemini-omni-flash-1-2': ['video_generation_animation'],
            'grok-imagine-1-5': ['video_generation_animation'],
            'gpt-image-1-5': ['image_visual_assets'],
            'gpt-realtime-2-1': ['voice_audio_production'],
            'gemini-3-6-flash': ['script_creative_development'],
        }
        for slug, stages in stage_by_model.items():
            row = VideoModel.objects.filter(slug=slug, status=VideoModel.Status.ACTIVE).first()
            if row and row.production_stages != stages:
                VideoModel.objects.filter(pk=row.pk).update(production_stages=stages)
                self.updated += 1
        stage_by_tool = {
            'claude-api-scriptwriting': ['script_creative_development'],
            'elevenlabs-tts-v3': ['voice_audio_production'],
            'elevenlabs-tts-flash-turbo': ['voice_audio_production'],
            'canva-visual-editor': ['image_visual_assets', 'editing_finishing'],
            'capcut-video-editor': ['editing_finishing'],
            'davinci-resolve-free': ['editing_finishing'],
            'pexels-stock-assets': ['image_visual_assets', 'editing_finishing'],
        }
        stage_by_tool.update({slug: [stage] for slug, stage in (
            ('elevenlabs-music', 'voice_audio_production'), ('elevenlabs-sound-effects', 'voice_audio_production'),
            ('elevenlabs-voice-changer', 'voice_audio_production'), ('elevenlabs-voice-isolator', 'voice_audio_production'),
            ('elevenlabs-dubbing-v1', 'editing_finishing'))})
        for slug, stages in stage_by_tool.items():
            row = ProductionTool.objects.filter(slug=slug).first()
            if row and row.production_stages != stages:
                ProductionTool.objects.filter(pk=row.pk).update(production_stages=stages)
                self.updated += 1

    def _workflow(self, slug, name, description):
        row, created = Workflow.objects.get_or_create(slug=slug, defaults={'name': name, 'description': description})
        self.created += int(created)
        self.unchanged += int(not created)
        return row

    def _capability(self, model, workflow, key, label, allowed_values, source, note):
        capability = self._get(Capability, {'model': model, 'workflow': workflow, 'key': key}, {
            'label': label, 'status': Capability.Status.SUPPORTED,
            'input_type': Capability.InputType.SELECT if allowed_values else Capability.InputType.FLAG,
            'value': '', 'allowed_values': allowed_values, 'notes': note,
        })
        self._get(Evidence, {'model': model, 'capability': capability, 'source_url': source}, {
            'classification': Evidence.Classification.OFFICIAL, 'status': Evidence.Status.CURRENT,
            'source_title': 'Official model and API documentation', 'verified_at': RESEARCHED_AT,
            'verified_by': 'Task 019-B catalogue review', 'notes': note,
        })

    def _formula_price(self, *, model, workflow, route, configuration, formula, source, notes,
                       currency='USD', active=True, effective_from=RESEARCH_EFFECTIVE_FROM,
                       checked_at=RESEARCHED_AT):
        return self._get(ModelPricing, {'video_model': model, 'workflow': workflow, 'access_route': route,
            'method': ModelPricing.Method.FORMULA, 'configuration': configuration,
            'record_kind': ModelPricing.RecordKind.STANDARD, 'effective_from': effective_from}, {
            'rate': None, 'unit': ModelPricing.Unit.FORMULA, 'currency': currency, 'formula_spec': formula,
            'is_active': active, 'verification_status': ModelPricing.Verification.OFFICIAL,
            'source_url': source, 'checked_at': checked_at,
            'evidence_description': notes, 'administrative_notes': notes,
        })

    def _text_generation_model(self, *, provider, offering, route, workflow, model_id, name,
                               input_rate, output_rate, source, pricing_source, description, pricing_notes,
                               cached_input_rate=None, cache_write_5m_rate=None,
                               cache_write_1h_rate=None):
        model = self._get(VideoModel, {'provider': provider, 'slug': model_id.replace('.', '-'),
                                       'version': model_id}, {
            'name': name, 'family': name.rsplit(' ', 1)[0],
            'description': description, 'documentation_url': source,
            'api_documentation_url': source, 'status': VideoModel.Status.ACTIVE,
            'verification_status': VideoModel.Verification.VERIFIED,
            'production_stages': ['script_creative_development'],
        })
        model.offerings.add(offering)
        model.workflows.add(workflow)
        route.video_models.add(model)
        self._capability(model, workflow, 'text_generation', 'Text generation', [], source,
            'Official documentation lists text input and text output for this API model. The registry does not assert a provider-specific scriptwriting feature.')
        components = [
            {'key': 'input', 'quantity_key': 'input_tokens', 'unit': 'token',
             'rate': input_rate, 'billing_unit': '1000000'},
            {'key': 'output', 'quantity_key': 'output_tokens', 'unit': 'token',
             'rate': output_rate, 'billing_unit': '1000000'},
        ]
        if cached_input_rate is not None:
            components.append({'key': 'cached_input', 'quantity_key': 'cached_input_tokens',
                'unit': 'token', 'rate': cached_input_rate, 'billing_unit': '1000000', 'optional': True})
        if cache_write_5m_rate is not None:
            components.append({'key': 'cache_write_5m', 'quantity_key': 'cache_write_5m_tokens',
                'unit': 'token', 'rate': cache_write_5m_rate, 'billing_unit': '1000000', 'optional': True})
        if cache_write_1h_rate is not None:
            components.append({'key': 'cache_write_1h', 'quantity_key': 'cache_write_1h_tokens',
                'unit': 'token', 'rate': cache_write_1h_rate, 'billing_unit': '1000000', 'optional': True})
        self._formula_price(model=model, workflow=workflow, route=route, configuration={},
            source=pricing_source,
            notes=pricing_notes,
            formula={'schema_version': 1, 'description': 'Provider API token billing.', 'components': components})
        return model

    def _close_superseded_formula(self, *, model, workflow, route, configuration, effective_from, formula):
        previous_rows = ModelPricing.objects.filter(video_model=model, workflow=workflow, access_route=route,
            method=ModelPricing.Method.FORMULA, configuration=configuration,
            record_kind=ModelPricing.RecordKind.STANDARD, is_active=True, effective_from__lt=effective_from).filter(
                Q(effective_until__isnull=True) | Q(effective_until__gt=effective_from))
        for previous in previous_rows:
            if previous.formula_spec != formula:
                previous.effective_until = effective_from
                previous.save()
                self.updated += 1

    def _retire_model(self, model, *, retirement_date, source_url, note):
        previous_status = model.status
        previous_retirement_date = model.retirement_date
        previous_notes = model.admin_notes
        model.status = VideoModel.Status.RETIRED
        model.retirement_date = retirement_date
        retirement_note = f'{note} Source: {source_url}'
        if retirement_note not in model.admin_notes:
            model.admin_notes = f'{model.admin_notes}\n{retirement_note}'.strip()
        model.save()
        if (previous_status, previous_retirement_date, previous_notes) != (model.status, model.retirement_date, model.admin_notes):
            self.updated += 1
        self.updated += ModelPricing.objects.filter(video_model=model, is_active=True).update(is_active=False)

    def _correct_future_dated_evidence(self):
        checked_at = RESEARCHED_AT
        for record in ModelPricing.objects.filter(method=ModelPricing.Method.FORMULA, checked_at__gt=checked_at):
            record.checked_at = checked_at
            record.save()
            self.updated += 1
        for evidence in Evidence.objects.filter(verified_by='Task 019-B catalogue review', verified_at__gt=checked_at):
            evidence.verified_at = checked_at
            evidence.save()
            self.updated += 1

    def _populate_formula_catalogue(self):
        text_workflow = self._workflow('text-generation', 'Text generation', 'Language model and scriptwriting operations.')
        image_workflow = self._workflow('image-generation', 'Image generation', 'Image generation and editing operations.')
        speech_workflow = self._workflow('speech-to-text', 'Speech to text', 'Transcription and audio recognition.')
        audio_workflow = self._workflow('audio-to-audio', 'Audio to audio', 'Real-time audio input and generated audio or text output.')
        video_workflow = self._workflow('video-to-video', 'Video to video', 'Video generation or transformation from video input.')
        script = Specialty.objects.get(slug='scriptwriting-creative-development')
        image = Specialty.objects.get(slug='image-visual-asset-creation')
        video = Specialty.objects.get(slug='video-generation-animation')
        voice = Specialty.objects.get(slug='voice-narration')

        # Direct OpenAI API image pricing; each access route remains a separate price scope.
        openai = Provider.objects.get(slug='openai')
        openai.specialties.add(script, image, voice)
        openai_api = ProviderOffering.objects.get(provider=openai, slug='openai-api')
        openai_api.specialties.add(script, image, voice)
        openai_route = self._get(AccessRoute, {'offering': openai_api, 'name': 'OpenAI API pay-as-you-go'}, {
            'route_type': AccessRoute.RouteType.API, 'pricing_method': AccessRoute.PricingMethod.PER_USE,
            'description': 'Direct OpenAI developer API route; consumer ChatGPT subscriptions are separate.', 'is_active': True,
        })
        gpt_image = self._get(VideoModel, {'provider': openai, 'slug': 'gpt-image-1-5', 'version': 'gpt-image-1.5'}, {
            'name': 'GPT Image 1.5', 'family': 'GPT Image', 'description': 'OpenAI image generation and editing model via its developer API.',
            'documentation_url': SOURCES['openai_gpt_image_15'], 'api_documentation_url': SOURCES['openai_gpt_image_15'],
            'status': VideoModel.Status.ACTIVE, 'verification_status': VideoModel.Verification.VERIFIED,
        })
        gpt_image.offerings.add(openai_api); gpt_image.workflows.add(image_workflow); openai_route.video_models.add(gpt_image)
        self._capability(gpt_image, image_workflow, 'image_generation', 'Image generation', [], SOURCES['openai_gpt_image_15'],
            'Official OpenAI model documentation describes image generation and editing.')
        self._formula_price(model=gpt_image, workflow=image_workflow, route=openai_route, configuration={}, source=SOURCES['openai_gpt_image_15'],
            notes='Official GPT Image 1.5 rates are USD per million tokens: text input 5, image input 8, image output 32. Actual charges depend on API usage tokens and requested image configuration.',
            formula={'schema_version': 1, 'description': 'Text and image token billing.', 'components': [
                {'key': 'text_input', 'quantity_key': 'text_input_tokens', 'unit': 'token', 'rate': '5', 'billing_unit': '1000000'},
                {'key': 'image_input', 'quantity_key': 'image_input_tokens', 'unit': 'token', 'rate': '8', 'billing_unit': '1000000', 'optional': True},
                {'key': 'image_output', 'quantity_key': 'image_output_tokens', 'unit': 'token', 'rate': '32', 'billing_unit': '1000000'},
            ]})
        openai_text_models = [
            ('gpt-6.2-astra', 'GPT-6.2 Astra', '8', '40', '0.40', 'Flagship model for complex reasoning and demanding work.'),
            ('gpt-6.2-sol', 'GPT-6.2 Sol', '2', '10', '0.10', 'General-purpose model balancing capability and API cost.'),
            ('gpt-6-astra', 'GPT-6 Astra', '10', '50', '1', 'Flagship reasoning model for complex work.'),
            ('gpt-6.1-sol', 'GPT-6.1 Sol', '2', '10', '0.10', 'General-purpose text and reasoning model.'),
            ('gpt-6.1-terra', 'GPT-6.1 Terra', '1', '5', '0.05', 'Fast model documented for clear, natural writing.'),
            ('gpt-6-luna', 'GPT-6 Luna', '0.10', '0.50', '0.01', 'Efficient model for focused, high-volume work.'),
            ('gpt-6-sol', 'GPT-6 Sol', '2', '10', '0.20', 'General-purpose reasoning and text-generation model.'),
            ('gpt-5.6-sol', 'GPT-5.6 Sol', '5', '30', '0.50', 'General-purpose reasoning and text-generation model.'),
            ('gpt-5.6-terra', 'GPT-5.6 Terra', '2', '12', '0.20', 'Efficient model for general text generation.'),
            ('gpt-5.6-luna', 'GPT-5.6 Luna', '0.20', '1.20', '0.02', 'Cost-efficient model for high-volume text generation.'),
            ('gpt-5.5', 'GPT-5.5', '5', '30', '0.50', 'General-purpose reasoning and text-generation model.'),
            ('gpt-5.5-pro', 'GPT-5.5 Pro', '30', '180', None, 'Higher-capability reasoning model; API output tokens include billed reasoning tokens.'),
            ('gpt-5.4', 'GPT-5.4', '2.50', '15', '0.25', 'General-purpose reasoning and text-generation model.'),
            ('gpt-5.4-pro', 'GPT-5.4 Pro', '30', '180', None, 'Higher-capability reasoning model; API output tokens include billed reasoning tokens.'),
            ('gpt-5.4-mini', 'GPT-5.4 Mini', '0.75', '4.50', '0.075', 'Smaller general-purpose model for lower-cost generation.'),
            ('gpt-5.4-nano', 'GPT-5.4 Nano', '0.20', '1.25', '0.02', 'Small, low-cost model for high-volume generation.'),
            ('gpt-5.2', 'GPT-5.2', '1.75', '14', '0.175', 'General-purpose reasoning and text-generation model.'),
            ('gpt-5.2-pro', 'GPT-5.2 Pro', '21', '168', None, 'Higher-capability reasoning model; API output tokens include billed reasoning tokens.'),
            ('gpt-5.1', 'GPT-5.1', '1.25', '10', '0.125', 'General-purpose text-generation model.'),
            ('gpt-5', 'GPT-5', '1.25', '10', '0.125', 'General-purpose text-generation model.'),
            ('gpt-5-mini', 'GPT-5 Mini', '0.25', '2', '0.025', 'Smaller model for lower-cost text generation.'),
            ('gpt-5-nano', 'GPT-5 Nano', '0.05', '0.40', '0.005', 'Small, low-cost model for high-volume text generation.'),
            ('gpt-4.1', 'GPT-4.1', '2', '8', '0.50', 'General-purpose text-generation model.'),
            ('gpt-4.1-mini', 'GPT-4.1 Mini', '0.40', '1.60', '0.10', 'Smaller general-purpose text-generation model.'),
            ('gpt-4o', 'GPT-4o', '2.50', '10', '1.25', 'Multimodal general-purpose model with text output.'),
            ('gpt-4o-mini', 'GPT-4o Mini', '0.15', '0.60', '0.075', 'Lower-cost multimodal model with text output.'),
            ('o3-pro', 'o3-pro', '20', '80', None, 'Reasoning model; billed output may include reasoning tokens.'),
            ('o3', 'o3', '2', '8', '0.50', 'Reasoning model; billed output may include reasoning tokens.'),
        ]
        for model_id, name, input_rate, output_rate, cached_rate, description in openai_text_models:
            cache_note = f' Cached input is USD {cached_rate} per million tokens.' if cached_rate else ''
            self._text_generation_model(provider=openai, offering=openai_api, route=openai_route,
                workflow=text_workflow, model_id=model_id, name=name, input_rate=input_rate,
                output_rate=output_rate, cached_input_rate=cached_rate,
                source=SOURCES['openai_models'], pricing_source=SOURCES['openai_api_prices'],
                description=f'{description} Official API model documentation lists text input and text output.',
                pricing_notes=f'Official OpenAI Standard API rates in USD per million tokens: input {input_rate}, output {output_rate}.{cache_note} This estimate uses uncached input and estimated visible script output; actual billed usage can include system instructions, tool context, and reasoning tokens. Long-context, batch, and priority rates are separate and are not represented by this Standard route.')
        chatgpt = ProviderOffering.objects.get(provider=openai, slug='chatgpt')
        self._record_plan(chatgpt, openai, 'ChatGPT Free', 'chatgpt-free-current', '0',
            SubscriptionPlan.Period.MONTHLY, SOURCES['openai_chatgpt_pricing'],
            'Free web and app access; the official comparison lists limited uploads, image creation, voice, research and model access. Model limits are account- and demand-dependent.',
            terms={'usage_restrictions': ['Usage limits vary by model, feature, account, and system conditions.']})
        self._record_plan(chatgpt, openai, 'ChatGPT Plus', 'chatgpt-plus-current', '20',
            SubscriptionPlan.Period.MONTHLY, SOURCES['openai_plus'],
            'USD 20 monthly, billed monthly. API usage is billed separately. Model availability and message limits vary by account and system conditions.',
            terms={'usage_restrictions': ['Usage limits vary by model, feature, account, and system conditions.']})
        for tier, amount in (('100', '100'), ('200', '200'), ('500', '500')):
            self._record_plan(chatgpt, openai, f'ChatGPT Pro {tier}', f'chatgpt-pro-{tier}-current', amount,
                SubscriptionPlan.Period.MONTHLY, SOURCES['openai_pro_tiers'],
                f'USD {amount} monthly. Usage is subject to published model/feature limits and abuse guardrails; eligible purchased credits are separate and their rates depend on account and use.',
                terms={'usage_restrictions': ['Usage is subject to model-specific limits and abuse guardrails.']})
        self._note_if_empty(chatgpt,
            'The official ChatGPT page lists Free, Go, Plus and Pro tiers. Go pricing was not present in the official page rendering checked on 2026-11-23, so no Go price or selectable priced plan is recorded. API access is a separate offering.')

        # Anthropic Claude API pricing is distinct from consumer Claude plans.
        anthropic = Provider.objects.get(slug='anthropic')
        anthropic.specialties.add(script)
        claude_api = ProviderOffering.objects.get(provider=anthropic, slug='claude-api')
        claude_route = self._get(AccessRoute, {'offering': claude_api, 'name': 'Claude API pay-as-you-go'}, {
            'route_type': AccessRoute.RouteType.API, 'pricing_method': AccessRoute.PricingMethod.PER_USE,
            'description': 'Direct Anthropic API route; Claude consumer subscriptions are separate.', 'is_active': True,
        })
        sonnet = self._get(VideoModel, {'provider': anthropic, 'slug': 'claude-sonnet-4-6', 'version': 'claude-sonnet-4-6'}, {
            'name': 'Claude Sonnet 4.6', 'family': 'Claude Sonnet', 'description': 'Anthropic language model exposed on the direct Claude API.',
            'documentation_url': SOURCES['anthropic_sonnet_46'], 'api_documentation_url': SOURCES['anthropic_sonnet_46'],
            'status': VideoModel.Status.ACTIVE, 'verification_status': VideoModel.Verification.VERIFIED,
        })
        sonnet.offerings.add(claude_api); sonnet.workflows.add(text_workflow); claude_route.video_models.add(sonnet)
        self._capability(sonnet, text_workflow, 'text_generation', 'Text generation', [], SOURCES['anthropic_sonnet_46'],
            'Official Anthropic model documentation lists text input and output modalities.')
        self._formula_price(model=sonnet, workflow=text_workflow, route=claude_route, configuration={}, source=SOURCES['anthropic_api_prices'],
            notes='Official Claude Sonnet 4.6 API USD rates per million tokens: input 3, output/thinking 15, 5-minute cache writes 3.75, 1-hour cache writes 6, cache reads 0.30.',
            formula={'schema_version': 1, 'description': 'Anthropic token and prompt-cache billing.', 'components': [
                {'key': 'input', 'quantity_key': 'input_tokens', 'unit': 'token', 'rate': '3', 'billing_unit': '1000000'},
                {'key': 'output_thinking', 'quantity_key': 'output_tokens', 'unit': 'token', 'rate': '15', 'billing_unit': '1000000'},
                {'key': 'cache_write_5m', 'quantity_key': 'cache_write_5m_tokens', 'unit': 'token', 'rate': '3.75', 'billing_unit': '1000000', 'optional': True},
                {'key': 'cache_write_1h', 'quantity_key': 'cache_write_1h_tokens', 'unit': 'token', 'rate': '6', 'billing_unit': '1000000', 'optional': True},
                {'key': 'cache_read', 'quantity_key': 'cache_read_tokens', 'unit': 'token', 'rate': '0.30', 'billing_unit': '1000000', 'optional': True},
            ]})
        anthropic_text_models = [
            ('claude-fable-5-2', 'Claude Fable 5.2', '8', '40', '0.20', '10', '16', 'fable-5-2', 'For demanding reasoning and long-horizon agentic work.'),
            ('claude-opus-5-5', 'Claude Opus 5.5', '4', '20', '0.20', '5', '8', 'opus-5-5', 'For long-running agentic coding and knowledge work.'),
            ('claude-sonnet-5-5', 'Claude Sonnet 5.5', '2', '10', '0.10', '2.50', '4', 'sonnet-5-5', 'The current balanced model for speed and intelligence.'),
            ('claude-sonnet-5', 'Claude Sonnet 5', '2', '10', '0.20', '2.50', '4', 'sonnet-5', 'General-purpose text-generation model.'),
            ('claude-opus-5', 'Claude Opus 5', '5', '25', '0.50', '6.25', '10', 'opus-5', 'Higher-capability reasoning and text-generation model.'),
            ('claude-opus-4-8', 'Claude Opus 4.8', '5', '25', '0.50', '6.25', '10', 'opus-4-8', 'General-purpose reasoning and text-generation model.'),
            ('claude-opus-4-7', 'Claude Opus 4.7', '5', '25', '0.50', '6.25', '10', 'opus-4-7', 'General-purpose reasoning and text-generation model.'),
            ('claude-opus-4-6', 'Claude Opus 4.6', '5', '25', '0.50', '6.25', '10', 'opus-4-6', 'General-purpose reasoning and text-generation model.'),
            ('claude-opus-4-5', 'Claude Opus 4.5', '5', '25', '0.50', '6.25', '10', 'opus-4-5', 'General-purpose reasoning and text-generation model.'),
            ('claude-fable-5-1', 'Claude Fable 5.1', '10', '50', '0.25', '12.50', '20', 'fable-5-1', 'For demanding reasoning and long-horizon agentic work.'),
            ('claude-fable-5', 'Claude Fable 5', '10', '50', '1', '12.50', '20', 'fable-5', 'Reasoning model for complex text-generation workloads.'),
            ('claude-haiku-4-5', 'Claude Haiku 4.5', '1', '5', '0.10', '1.25', '2', 'haiku-4-5', 'Fast model for lower-cost, high-volume text generation.'),
        ]
        for model_id, name, input_rate, output_rate, cache_read, cache_5m, cache_1h, page_slug, description in anthropic_text_models:
            model_source = f'https://platform.claude.com/docs/en/models/{page_slug}/overview'
            self._text_generation_model(provider=anthropic, offering=claude_api, route=claude_route,
                workflow=text_workflow, model_id=model_id, name=name, input_rate=input_rate,
                output_rate=output_rate, cached_input_rate=cache_read,
                cache_write_5m_rate=cache_5m, cache_write_1h_rate=cache_1h,
                source=model_source, pricing_source=SOURCES['anthropic_api_prices'],
                description=f'{description} Official Anthropic documentation identifies text input and text output.',
                pricing_notes=f'Official Anthropic API pricing in USD per million tokens: input {input_rate}, output {output_rate}, 5-minute cache writes {cache_5m}, 1-hour cache writes {cache_1h}, cache reads {cache_read}. Cache usage is optional and excluded from this script estimate unless usage is explicitly supplied.')
        claude = ProviderOffering.objects.get(provider=anthropic, slug='claude')
        self._record_plan(claude, anthropic, 'Claude Free', 'claude-free-current', '0',
            SubscriptionPlan.Period.MONTHLY, SOURCES['anthropic_plans_current'],
            'Free web, desktop and mobile access with limited usage every five hours and weekly; actual usage depends on model, conversation and file size.',
            terms={'usage_restrictions': ['Limited usage windows apply every five hours and weekly; actual consumption varies.']})
        self._record_plan(claude, anthropic, 'Claude Pro Monthly', 'claude-pro-monthly-current', '20',
            SubscriptionPlan.Period.MONTHLY, SOURCES['anthropic_plans_current'],
            'USD 20 billed monthly. Published limits vary by model, conversation length and files; API usage is separate.',
            terms={'usage_restrictions': ['Five-hour and weekly usage limits apply; exact per-script allowance is not published.']})
        self._record_plan(claude, anthropic, 'Claude Pro Annual', 'claude-pro-annual-current', '200',
            SubscriptionPlan.Period.ANNUAL, SOURCES['anthropic_plans_current'],
            'USD 200 billed upfront for the annual subscription (the displayed USD 17/month is an equivalent, not a monthly charge). Published usage limits vary.',
            terms={'usage_restrictions': ['Annual amount is billed upfront; five-hour and weekly usage limits apply.']})
        self._record_plan(claude, anthropic, 'Claude Max', 'claude-max-current', '100',
            SubscriptionPlan.Period.MONTHLY, SOURCES['anthropic_plans_current'],
            'USD 100 monthly. Advertised as 5x Pro usage every five hours and weekly; API credits and overage are not inferred as script costs.',
            terms={'usage_restrictions': ['5x Pro usage is still subject to five-hour and weekly limits.']})
        self._record_plan(claude, anthropic, 'Claude Ultra', 'claude-ultra-current', '200',
            SubscriptionPlan.Period.MONTHLY, SOURCES['anthropic_plans_current'],
            'USD 200 monthly. Advertised as 10x Pro weekly usage; verified-account conditions and usage limits apply.',
            terms={'usage_restrictions': ['10x Pro weekly usage; five-hour limit exceptions require account verification.']})
        self._note_if_empty(claude,
            'Claude consumer plans provide web, desktop and mobile access; exact model-by-plan availability is controlled by the account model picker. Model-specific subscription routes are not inferred from generic plan descriptions. API access is separate.')

        # Mistral Small 4 provides a separately researched scriptwriting API
        # option. Prices are recorded as per-million-token components.
        mistral = self._provider('Mistral AI', 'mistral-ai', 'AI models and API services', 'https://mistral.ai',
            [script.slug], 'Mistral API provides text generation models including Small 4.')
        mistral_api = self._offering(mistral, 'Mistral API', 'mistral-api', ProviderOffering.OfferingType.API,
            [script.slug], 'https://docs.mistral.ai/', SOURCES['mistral_api_prices'],
            'Direct Mistral developer API; usage is billed separately from consumer services.')
        mistral_route = self._get(AccessRoute, {'offering': mistral_api, 'name': 'Mistral API pay-as-you-go'}, {
            'route_type': AccessRoute.RouteType.API, 'pricing_method': AccessRoute.PricingMethod.PER_USE,
            'description': 'Direct Mistral API route billed by token usage.', 'is_active': True,
        })
        mistral_small = self._get(VideoModel, {'provider': mistral, 'slug': 'mistral-small-4', 'version': 'mistral-small-2603'}, {
            'name': 'Mistral Small 4', 'family': 'Mistral Small',
            'description': 'General-purpose language model suitable for script and creative text generation.',
            'documentation_url': SOURCES['mistral_small_4'], 'api_documentation_url': SOURCES['mistral_small_4'],
            'status': VideoModel.Status.ACTIVE, 'verification_status': VideoModel.Verification.VERIFIED,
            'production_stages': ['script_creative_development'],
        })
        mistral_small.offerings.add(mistral_api); mistral_small.workflows.add(text_workflow)
        mistral_route.video_models.add(mistral_small)
        self._capability(mistral_small, text_workflow, 'text_generation', 'Text generation', [], SOURCES['mistral_small_4'],
            'Mistral model documentation identifies Small 4 as a general-purpose text-generation model.')
        self._formula_price(model=mistral_small, workflow=text_workflow, route=mistral_route, configuration={},
            source=SOURCES['mistral_api_prices'],
            notes='Official Mistral Small 4 API pricing: USD 0.15 per million input tokens and USD 0.60 per million output tokens. Cached input is not separately priced on the current official pricing page. Actual charges depend on token usage.',
            formula={'schema_version': 1, 'description': 'Mistral API token billing.', 'components': [
                {'key': 'input', 'quantity_key': 'input_tokens', 'unit': 'token', 'rate': '0.15', 'billing_unit': '1000000'},
                {'key': 'output', 'quantity_key': 'output_tokens', 'unit': 'token', 'rate': '0.6', 'billing_unit': '1000000'},
            ]})
        mistral_eu_route = self._get(AccessRoute, {
            'offering': mistral_api, 'name': 'Mistral API EU inference endpoint'}, {
            'route_type': AccessRoute.RouteType.API, 'pricing_method': AccessRoute.PricingMethod.PER_USE,
            'description': 'EU regional inference endpoint; official Mistral prices are 10% above global rates for supported models.',
            'is_active': True,
        })
        mistral_models = [
            ('mistral-large-4-0', 'Mistral Large 4', '0.70', '2.10', '0.07', 'mistral-large-4-0', 'Most capable current generalist model in the Mistral catalogue.'),
            ('ministral-3-14b-25-12', 'Ministral 3 (14B)', '0.20', '0.20', None, 'ministral-3-14b-25-12', 'Compact generalist model for efficient text generation.'),
            ('ministral-3-8b-25-12', 'Ministral 3 (8B)', '0.15', '0.15', None, 'ministral-3-8b-25-12', 'Compact generalist model for efficient text generation.'),
            ('ministral-3-3b-25-12', 'Ministral 3 (3B)', '0.10', '0.10', None, 'ministral-3-3b-25-12', 'Small generalist model for low-cost text generation.'),
            ('mistral-7b', 'Mistral 7B', '0.25', '0.25', None, 'mistral-7b', 'General-purpose text-generation model.'),
            ('magistral-small', 'Magistral Small', '0.50', '1.50', None, 'magistral-small', 'Reasoning model for lower-cost text generation.'),
            ('magistral-medium', 'Magistral Medium', '2', '5', None, 'magistral-medium', 'Higher-capability reasoning model for text generation.'),
            ('zai-glm-5-4', 'GLM-5.4', '1.40', '4.40', '0.14', 'zai-glm-5-4', 'Generalist model with text and image input.'),
            ('zai-glm-5-3-flash', 'GLM 5.3 Flash', '0.15', '0.50', '0.03', 'zai-glm-5-3-flash', 'Fast generalist model with text and image input.'),
            ('deepseek-v4-flash-1017', 'DeepSeek V4.1 Flash 1017', '0.30', '1.20', '0.007', 'deepseek-v4-flash-1017', 'Third-party generalist model with long-context text and image input.'),
        ]
        mistral_registered = [(mistral_small, 'Mistral Small 4', '0.15', '0.60', None,
            SOURCES['mistral_small_4'], 'Hybrid model unifying instruction, reasoning, and coding.')]
        for model_id, name, input_rate, output_rate, cached_rate, page_slug, description in mistral_models:
            model_source = f'https://docs.mistral.ai/models/{page_slug}'
            model = self._text_generation_model(provider=mistral, offering=mistral_api, route=mistral_route,
                workflow=text_workflow, model_id=model_id, name=name, input_rate=input_rate,
                output_rate=output_rate, cached_input_rate=cached_rate,
                source=model_source, pricing_source=SOURCES['mistral_api_prices'],
                description=f'{description} Official Mistral documentation lists text-generation support.',
                pricing_notes=f'Official Mistral API rate in USD per million tokens: input {input_rate}, output {output_rate}. The estimate excludes optional cached input when no cached-token usage is supplied.')
            mistral_registered.append((model, name, input_rate, output_rate, cached_rate, model_source, description))
        for model, name, input_rate, output_rate, cached_rate, model_source, description in mistral_registered:
            mistral_eu_route.video_models.add(model)
            regional_components = [
                {'key': 'input', 'quantity_key': 'input_tokens', 'unit': 'token',
                 'rate': str(Decimal(input_rate) * Decimal('1.10')), 'billing_unit': '1000000'},
                {'key': 'output', 'quantity_key': 'output_tokens', 'unit': 'token',
                 'rate': str(Decimal(output_rate) * Decimal('1.10')), 'billing_unit': '1000000'},
            ]
            if cached_rate is not None:
                regional_components.append({'key': 'cached_input', 'quantity_key': 'cached_input_tokens',
                    'unit': 'token', 'rate': str(Decimal(cached_rate) * Decimal('1.10')),
                    'billing_unit': '1000000', 'optional': True})
            self._formula_price(model=model, workflow=text_workflow, route=mistral_eu_route,
                configuration={}, source=SOURCES['mistral_api_prices'],
                notes=f'Official Mistral EU regional inference rate is 10% above global: input {Decimal(input_rate) * Decimal("1.10")} and output {Decimal(output_rate) * Decimal("1.10")} USD per million tokens. {description}',
                formula={'schema_version': 1, 'description': 'Mistral EU regional API token billing.', 'components': regional_components})
        le_chat = self._offering(mistral, 'Le Chat', 'le-chat', ProviderOffering.OfferingType.PRODUCT,
            [script.slug], 'https://chat.mistral.ai', SOURCES['mistral_plans'],
            'Mistral consumer web and mobile assistant. Subscription plan prices grant application access and are not API usage charges.')
        self._record_plan(le_chat, mistral, 'Le Chat Free', 'le-chat-free-current', '0',
            SubscriptionPlan.Period.MONTHLY, SOURCES['mistral_plans'],
            'Free personal tier with limited messages, searches and coding sessions; exact quotas are not published as fixed counts.',
            terms={'usage_restrictions': ['Messages, web searches and coding sessions are limited; exact quotas are not published.']})
        self._record_plan(le_chat, mistral, 'Le Chat Pro', 'le-chat-pro-current', '14.99',
            SubscriptionPlan.Period.MONTHLY, SOURCES['mistral_plans'],
            'USD 14.99 per month, excluding taxes. Application usage is higher than Free (published as up to 6x Free for messages); it is not API credit.',
            terms={'usage_restrictions': ['Usage is higher than Free; published limits are comparative, not a fixed script allowance.']})
        self._record_plan(le_chat, mistral, 'Le Chat Team', 'le-chat-team-current', '24.99',
            SubscriptionPlan.Period.MONTHLY, SOURCES['mistral_plans'],
            'USD 24.99 per user/month excluding taxes, with a USD 50/month minimum. Seat count and billing period affect the charge.',
            terms={'usage_restrictions': ['USD 24.99 per user/month; USD 50 monthly minimum; excluding taxes.']})
        self._note_if_empty(le_chat,
            'Enterprise is offered through sales with custom pricing; no public fixed price was found. Consumer plans are separate from direct API rates.')

        # Current Gemini Omni preview token prices; do not conflate this API
        # version with the older Gemini Omni record already in the catalogue.
        google = Provider.objects.get(slug='google')
        google.specialties.add(script, voice, image)
        google_api = ProviderOffering.objects.get(provider=google, slug='gemini-api')
        google_api.specialties.add(script, voice, image)
        google_route = self._get(AccessRoute, {'offering': google_api, 'name': 'Gemini API pay-as-you-go'}, {
            'route_type': AccessRoute.RouteType.API, 'pricing_method': AccessRoute.PricingMethod.PER_USE,
            'description': 'Direct Gemini Developer API route; Google Cloud Agent Platform is separate.', 'is_active': True,
        })
        google_text_route = self._get(AccessRoute, {'offering': google_api, 'name': 'Gemini API Standard text-token route'}, {
            'route_type': AccessRoute.RouteType.API, 'pricing_method': AccessRoute.PricingMethod.PER_USE,
            'description': 'Gemini Developer API Standard tier for text-model token billing. Free-tier eligibility and quota are account- and model-dependent.',
            'is_active': True,
        })
        google_text_models = [
            ('gemini-4-carbon', 'Gemini 4 Carbon', '4', '20', '0.20',
             'Our most capable reasoning model for complex and long-decode generation.'),
            ('gemini-4-neon', 'Gemini 4 Neon', '3', '15', '0.15',
             'Frontier-level intelligence for complex knowledge and coding work.'),
            ('gemini-4-hydrogen', 'Gemini 4 Hydrogen', '1.50', '7.50', '0.075',
             'Efficient generalist model for everyday coding and agentic workflows.'),
            ('gemini-4-argon', 'Gemini 4 Argon', '4', '20', '0.20',
             'Deprecated frontier reasoning model; API requests are scheduled to route to Gemini 4 Carbon from 15 December 2026.'),
        ]
        for model_id, name, input_rate, output_rate, cached_rate, description in google_text_models:
            model_source = f'https://aistudio.google.com/docs/models/{model_id}'
            model = self._text_generation_model(provider=google, offering=google_api, route=google_text_route,
                workflow=text_workflow, model_id=model_id, name=name, input_rate=input_rate,
                output_rate=output_rate, cached_input_rate=cached_rate,
                source=model_source, pricing_source=SOURCES['google_pricing'],
                description=f'{description} Official Google documentation lists text input and text output.',
                pricing_notes=f'Official Google Gemini API Standard paid-tier pricing in USD per million tokens: input {input_rate}, output {output_rate}, implicit cached input {cached_rate}. This estimate uses paid-tier uncached text-token rates. Gemini 4 Hydrogen also has limited free-tier token access; eligibility and remaining quota are not available to the calculator. Search grounding, if enabled, has separate request charges and is not included.')
            if model_id == 'gemini-4-argon':
                model.retirement_date = date(2026, 12, 15)
                model.save(update_fields=['retirement_date', 'updated_at'])
        google_consumer = self._offering(google, 'Gemini app / Google AI plans', 'google-ai-plans',
            ProviderOffering.OfferingType.PRODUCT, [script.slug], 'https://gemini.google.com',
            SOURCES['google_ai_plans'],
            'Consumer Gemini web and app subscription access is separate from the Gemini Developer API.')
        self._note_if_empty(google_consumer,
            'Official plan page lists Google AI Plus, Google AI Pro and Google AI Ultra and their included Gemini model access. The localized Nigeria page checked on 2026-11-23 rendered monthly prices without amounts; no subscription prices or numeric usage quotas are recorded. API usage is billed separately.')
        # Gemini 3.6 Flash is an active general text-generation model. Keep
        # Google's dated December/January paid-tier rates as separate prices.
        gemini_flash = self._get(VideoModel, {'provider': google, 'slug': 'gemini-3-6-flash', 'version': 'gemini-3.6-flash'}, {
            'name': 'Gemini 3.6 Flash', 'family': 'Gemini Flash',
            'description': 'Google Gemini Developer API model for general text generation and creative development.',
            'documentation_url': SOURCES['google_gemini_36_flash'], 'api_documentation_url': SOURCES['google_gemini_36_flash'],
            'status': VideoModel.Status.ACTIVE, 'verification_status': VideoModel.Verification.VERIFIED,
            'production_stages': ['script_creative_development'],
        })
        gemini_flash.offerings.add(google_api); gemini_flash.workflows.add(text_workflow)
        google_route.video_models.add(gemini_flash)
        self._capability(gemini_flash, text_workflow, 'text_generation', 'Text generation', [], SOURCES['google_gemini_36_flash'],
            'Google lists Gemini 3.6 Flash as a stable text-generation model in its Gemini API model catalogue.')
        gemini_december_formula = {'schema_version': 1, 'description': 'Google Gemini API standard paid-tier token billing.', 'components': [
            {'key': 'text_input', 'quantity_key': 'input_tokens', 'unit': 'token', 'rate': '0.75', 'billing_unit': '1000000'},
            {'key': 'text_output', 'quantity_key': 'output_tokens', 'unit': 'token', 'rate': '3.75', 'billing_unit': '1000000'},
        ]}
        gemini_january_formula = {'schema_version': 1, 'description': 'Google Gemini API standard paid-tier token billing from 1 January 2027.', 'components': [
            {'key': 'text_input', 'quantity_key': 'input_tokens', 'unit': 'token', 'rate': '1.5', 'billing_unit': '1000000'},
            {'key': 'text_output', 'quantity_key': 'output_tokens', 'unit': 'token', 'rate': '7.5', 'billing_unit': '1000000'},
        ]}
        self._formula_price(model=gemini_flash, workflow=text_workflow, route=google_route, configuration={},
            formula=gemini_december_formula, source=SOURCES['google_gemini_36_flash_pricing'],
            notes='Official Google Gemini API Standard paid-tier pricing through 31 December 2026: USD 0.75 per million input tokens and USD 3.75 per million output tokens. The API also has a free tier subject to account and usage limits; this estimate uses paid-tier prices and does not assume free quota.',
            effective_from=datetime(2026, 12, 1, tzinfo=timezone.utc), checked_at=datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc))
        self._close_superseded_formula(model=gemini_flash, workflow=text_workflow, route=google_route,
            configuration={}, effective_from=datetime(2027, 1, 1, tzinfo=timezone.utc), formula=gemini_january_formula)
        self._formula_price(model=gemini_flash, workflow=text_workflow, route=google_route, configuration={},
            formula=gemini_january_formula, source=SOURCES['google_gemini_36_flash_pricing'],
            notes='Official Google Gemini API Standard paid-tier pricing from 1 January 2027: USD 1.50 per million input tokens and USD 7.50 per million output tokens. The API also has a free tier subject to account and usage limits; this estimate uses paid-tier prices and does not assume free quota.',
            effective_from=datetime(2027, 1, 1, tzinfo=timezone.utc), checked_at=datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc))
        omni = self._get(VideoModel, {'provider': google, 'slug': 'gemini-omni-flash-preview', 'version': 'gemini-omni-flash-preview'}, {
            'name': 'Gemini Omni Flash Preview', 'family': 'Gemini Omni Flash',
            'description': 'Preview Gemini API model supporting text, image, video, and audio input with text/video output.',
            'documentation_url': SOURCES['google_omni_preview'], 'api_documentation_url': SOURCES['google_omni_preview'],
            'status': VideoModel.Status.ACTIVE, 'verification_status': VideoModel.Verification.PARTIAL,
        })
        omni.offerings.add(google_api); omni.workflows.add(text_workflow, audio_workflow); google_route.video_models.add(omni)
        self._capability(omni, text_workflow, 'multimodal_input', 'Text, image, video and audio input', [], SOURCES['google_omni_preview'],
            'Google Gemini API pricing documentation identifies text, image, video and audio input pricing for Gemini Omni Flash Preview.')
        self._formula_price(model=omni, workflow=text_workflow, route=google_route, configuration={}, source=SOURCES['google_omni_preview'],
            active=False,
            notes='Official Gemini API rates per million USD tokens: input text/image/video/audio 1.50; text output 9.00; video output 17.50. Billing is by token consumption; video is documented at 5,792 output tokens per second of 720p video.',
            formula={'schema_version': 1, 'description': 'Gemini Omni multimodal token billing.', 'components': [
                {'key': 'text_input', 'quantity_key': 'text_input_tokens', 'unit': 'token', 'rate': '1.5', 'billing_unit': '1000000'},
                {'key': 'image_input', 'quantity_key': 'image_input_tokens', 'unit': 'token', 'rate': '1.5', 'billing_unit': '1000000', 'optional': True},
                {'key': 'audio_input', 'quantity_key': 'audio_input_tokens', 'unit': 'token', 'rate': '1.5', 'billing_unit': '1000000', 'optional': True},
                {'key': 'video_input', 'quantity_key': 'video_input_tokens', 'unit': 'token', 'rate': '1.5', 'billing_unit': '1000000', 'optional': True},
                {'key': 'text_output', 'quantity_key': 'text_output_tokens', 'unit': 'token', 'rate': '9', 'billing_unit': '1000000', 'optional': True},
                {'key': 'video_output', 'quantity_key': 'video_output_tokens', 'unit': 'token', 'rate': '17.5', 'billing_unit': '1000000', 'optional': True},
            ]})
        self._retire_model(omni, retirement_date=date(2026, 10, 22), source_url=SOURCES['google_deprecations'],
            note='Retired after the documented Gemini API preview shutdown date; do not select for new estimates.')

        # OpenAI Realtime API uses modality-specific input/output token rates.
        realtime = self._get(VideoModel, {'provider': openai, 'slug': 'gpt-realtime-2-1', 'version': 'gpt-realtime-2.1'}, {
            'name': 'GPT Realtime 2.1', 'family': 'GPT Realtime', 'description': 'OpenAI real-time multimodal audio API model.',
            'documentation_url': SOURCES['openai_api_prices'], 'api_documentation_url': SOURCES['openai_api_prices'],
            'status': VideoModel.Status.ACTIVE, 'verification_status': VideoModel.Verification.PARTIAL,
        })
        realtime.offerings.add(openai_api); realtime.workflows.add(audio_workflow); openai_route.video_models.add(realtime)
        self._formula_price(model=realtime, workflow=audio_workflow, route=openai_route, configuration={}, source=SOURCES['openai_api_prices'],
            notes='Official OpenAI pricing per million tokens: audio input 32, audio output 64, text input 4, text output 24, image input 5, cached input respectively 0.40, 0.40, and 0.50 USD for audio, text, and image modality.',
            formula={'schema_version': 1, 'description': 'Realtime API modality-specific token billing.', 'components': [
                {'key': 'text_input', 'quantity_key': 'text_input_tokens', 'unit': 'token', 'rate': '4', 'billing_unit': '1000000'},
                {'key': 'cached_text_input', 'quantity_key': 'cached_text_input_tokens', 'unit': 'token', 'rate': '0.4', 'billing_unit': '1000000', 'optional': True},
                {'key': 'image_input', 'quantity_key': 'image_input_tokens', 'unit': 'token', 'rate': '5', 'billing_unit': '1000000', 'optional': True},
                {'key': 'cached_image_input', 'quantity_key': 'cached_image_input_tokens', 'unit': 'token', 'rate': '0.5', 'billing_unit': '1000000', 'optional': True},
                {'key': 'audio_input', 'quantity_key': 'audio_input_tokens', 'unit': 'token', 'rate': '32', 'billing_unit': '1000000', 'optional': True},
                {'key': 'cached_audio_input', 'quantity_key': 'cached_audio_input_tokens', 'unit': 'token', 'rate': '0.4', 'billing_unit': '1000000', 'optional': True},
                {'key': 'text_output', 'quantity_key': 'text_output_tokens', 'unit': 'token', 'rate': '24', 'billing_unit': '1000000', 'optional': True},
                {'key': 'audio_output', 'quantity_key': 'audio_output_tokens', 'unit': 'token', 'rate': '64', 'billing_unit': '1000000', 'optional': True},
            ]})

        # Runway Dev access is modeled as an aggregator API owned by Runway. The
        # underlying Seedance model remains owned by ByteDance.
        runway = self._provider('Runway', 'runway', 'AI video and creative API platform', 'https://runwayml.com', [video.slug, image.slug],
            'Runway Dev exposes Runway and third-party models through its separately priced API route.')
        runway_dev = self._offering(runway, 'Runway Dev', 'runway-dev', ProviderOffering.OfferingType.API,
            [video.slug, image.slug], 'https://dev.runwayml.com', SOURCES['runway_api_prices'],
            'Aggregator API: model origin remains with the underlying developer, while usage is priced by Runway Dev credits.')
        runway_route = self._get(AccessRoute, {'offering': runway_dev, 'name': 'Runway Dev credit API'}, {
            'route_type': AccessRoute.RouteType.API, 'pricing_method': AccessRoute.PricingMethod.CREDITS,
            'description': 'Runway Dev API usage billed in Runway credits; official credit purchase price is USD 0.01 per credit.', 'is_active': True,
        })
        self._get(CreditPackage, {'provider': runway, 'name': 'Runway Dev usage credits', 'effective_from': RESEARCH_EFFECTIVE_FROM}, {
            'credit_quantity': Decimal('1'), 'price': Decimal('0.01'), 'currency': 'USD',
            'verification_status': 'officially_documented', 'source_url': SOURCES['runway_api_prices'],
            'checked_at': RESEARCHED_AT, 'evidence_description': 'Runway Dev documents credits at USD 0.01 per credit.',
        })
        byte_dance = self._provider('ByteDance', 'bytedance', 'AI model developer', 'https://www.bytedance.com', [video.slug],
            'Origin provider of Seedance; this entry represents a distinct Runway Dev access route.')
        seedance = self._get(VideoModel, {'provider': byte_dance, 'slug': 'seedance-2-5', 'version': 'seedance2_5'}, {
            'name': 'Seedance 2.5', 'family': 'Seedance', 'description': 'ByteDance video model accessed through Runway Dev.',
            'documentation_url': SOURCES['runway_api_models'], 'api_documentation_url': SOURCES['runway_api_models'],
            'status': VideoModel.Status.ACTIVE, 'verification_status': VideoModel.Verification.PARTIAL,
        })
        seedance_video_workflows = [Workflow.objects.get(slug='text-to-video'), Workflow.objects.get(slug='image-to-video'), video_workflow]
        seedance.offerings.add(runway_dev); seedance.workflows.add(*seedance_video_workflows); runway_route.video_models.add(seedance)
        for workflow in seedance_video_workflows:
            self._capability(seedance, workflow, 'resolution', 'Output resolution', ['480p', '720p', '1080p', '4K'],
                SOURCES['runway_api_models'], 'Runway Dev model documentation lists supported resolution variants for this access route.')
        seedance_rates = {'480p': ('20', '10'), '720p': ('30', '15'), '1080p': ('68', '34'), '4K': ('110', '57')}
        for resolution, (output_rate, input_rate) in seedance_rates.items():
            for workflow in seedance_video_workflows:
                configuration = {'resolution': resolution}
                formula = {'schema_version': 1, 'minimum_charge': '80', 'minimum_charge_per_attempt': True,
                    'description': 'Per-generation output seconds plus capped input/reference-video seconds in Runway Dev credits.', 'components': [
                        {'key': 'output_video', 'quantity_key': 'generated_seconds', 'unit': 'second', 'rate': output_rate, 'per_attempt': True},
                        {'key': 'input_reference_video', 'quantity_key': 'input_reference_video_seconds', 'unit': 'second', 'rate': input_rate,
                         'maximum_quantity': '30', 'cap_quantity': True, 'optional': True, 'per_attempt': True},
                    ]}
                self._close_superseded_formula(model=seedance, workflow=workflow, route=runway_route,
                    configuration=configuration, effective_from=TASK_019C_EFFECTIVE_FROM, formula=formula)
                self._formula_price(model=seedance, workflow=workflow, route=runway_route, configuration=configuration,
                    formula=formula, effective_from=TASK_019C_EFFECTIVE_FROM, currency='CRD', source=SOURCES['runway_api_prices'],
                    notes=f'Official Runway Dev Seedance 2.5 {resolution} rate: {output_rate} credits/output second plus {input_rate} credits/input and reference video second; combined input/reference video cap 30s; minimum 80 credits. Reference image/audio are listed as free.')

        # Add a focused set of currently documented third-party video models
        # available through Runway Dev. These are deliberately separate model
        # identities and route-scoped credit prices; they are not direct APIs
        # from the model origin providers. Configuration prices are per output
        # second and do not imply unlisted input-reference charges.
        runway_video_catalogue = [
            ('Kling', 'kling', 'Kling 3 Standard', 'kling-3-standard', 'kling_3_standard',
             {'720p': '9'}, 'resolution', 'Runway Dev documents 9 credits/output second for Kling 3 Standard video without audio. Native-audio generation has a separate 13-credit rate and is not enabled in this row.'),
            ('Kling', 'kling', 'Kling O3 Standard', 'kling-o3-standard', 'kling_o3_standard',
             {'720p': '13'}, 'resolution', 'Runway Dev documents 13 credits/output second for Kling O3 Standard. Other configurations are not inferred.'),
            ('Kling', 'kling', 'Kling 4 Flash', 'kling-4-flash', 'kling_4_flash',
             {'720p': '9.4'}, 'resolution', 'Runway Dev documents 9.4 credits/output second for Kling 4 Flash. Reference-video pricing and minimums are input-dependent and are not represented by this basic output-only configuration.'),
            ('ByteDance', 'bytedance', 'Seedance 2.5 Flash', 'seedance-2-5-flash', 'seedance2_5_flash',
             {'480p': '13', '720p': '20'}, 'resolution', 'Runway Dev documents Seedance 2.5 Flash output rates of 13 credits/second at 480p and 20 at 720p. Reference-input rates and minimum charge are not included in this output-only estimate.'),
            ('Alibaba', 'alibaba', 'Wan 3', 'wan-3', 'wan_3',
             {'480p': '5', '720p': '10', '1080p': '20'}, 'resolution', 'Runway Dev documents Wan 3 output rates of 5, 10, and 20 credits/second at 480p, 720p, and 1080p. Other Wan variants are not conflated.'),
            ('MiniMax', 'minimax', 'Hailuo 3', 'hailuo-3', 'hailuo_3',
             {'768p': '10', '2K': '15'}, 'resolution', 'Runway Dev documents Hailuo 3 output rates of 10 credits/second at 768p and 15 at 2K. Reference image/keyframe charges are additional and not included in this output-only estimate.'),
            ('Google', 'google', 'Gemini Omni Flash 1.2', 'gemini-omni-flash-1-2', 'gemini_omni_flash_1_2',
             {'360p': '2', '720p': '7', '1080p': '10', '4K': '21'}, 'resolution', 'Runway Dev documents Gemini Omni Flash 1.2 output rates by resolution. Reference images and input video have additional usage charges that are not included in this output-only estimate.'),
            ('xAI', 'xai', 'Grok Imagine 1.5', 'grok-imagine-1-5', 'grok_imagine_1_5',
             {'480p': '10', '720p': '16', '1080p': '29'}, 'resolution', 'Runway Dev documents Grok Imagine 1.5 output rates by resolution. Reference-image charges are additional and not included in this output-only estimate.'),
        ]
        text_video = Workflow.objects.get(slug='text-to-video')
        image_video = Workflow.objects.get(slug='image-to-video')
        for origin_name, origin_slug, name, slug, version, rates, config_key, price_note in runway_video_catalogue:
            origin = Provider.objects.filter(slug=origin_slug).first()
            if origin is None:
                origin = self._provider(origin_name, origin_slug, 'AI model developer',
                    {'kling': 'https://klingai.com', 'bytedance': 'https://www.bytedance.com',
                     'alibaba': 'https://www.alibabacloud.com', 'minimax': 'https://www.minimax.io',
                     'google': 'https://ai.google.dev', 'xai': 'https://x.ai'}[origin_slug],
                    [video.slug], f'Origin provider of {name}; this catalogue entry represents access through the Runway Dev API route.')
            else:
                origin.specialties.add(video)
            model = self._get(VideoModel, {'provider': origin, 'slug': slug, 'version': version}, {
                'name': name, 'family': name.rsplit(' ', 1)[0],
                'description': f'{name} video generation accessed through Runway Dev; prices shown are Runway credits.',
                'documentation_url': SOURCES['runway_api_models'], 'api_documentation_url': SOURCES['runway_api_models'],
                'status': VideoModel.Status.ACTIVE, 'verification_status': VideoModel.Verification.PARTIAL,
            })
            model.offerings.add(runway_dev)
            model.workflows.add(text_video, image_video)
            runway_route.video_models.add(model)
            for workflow in (text_video, image_video):
                self._capability(model, workflow, 'text_to_video', 'Text to video', [], SOURCES['runway_api_models'],
                    'Model is listed in Runway Dev video model documentation; verify current endpoint availability in the account.')
                self._capability(model, workflow, 'image_to_video', 'Image to video', [], SOURCES['runway_api_models'],
                    'Model is listed in Runway Dev video model documentation; supported input details may vary by endpoint version.')
                self._capability(model, workflow, 'resolution', 'Output resolution', list(rates), SOURCES['runway_api_prices'],
                    f'Runway Dev price table lists these priced output configurations for {name}.')
                for resolution, credit_rate in rates.items():
                    configuration = {config_key: resolution}
                    formula = {'schema_version': 1, 'description': 'Runway Dev credits per generated output second.',
                        'components': [{'key': 'video_output', 'quantity_key': 'generated_seconds',
                                        'unit': 'second', 'rate': credit_rate, 'per_attempt': True}]}
                    self._formula_price(model=model, workflow=workflow, route=runway_route,
                        configuration=configuration, formula=formula, currency='CRD',
                        source=SOURCES['runway_api_prices'], notes=f'{price_note} Price is {credit_rate} Runway credits per output second at {resolution}; any account, tax, credit-purchase or additional-input costs may apply.')

        # ElevenLabs direct API speech recognition rate is per audio hour.
        eleven = Provider.objects.get(slug='elevenlabs')
        eleven_api = ProviderOffering.objects.get(provider=eleven, slug='elevenapi')
        scribe = self._get(VideoModel, {'provider': eleven, 'slug': 'scribe-v2', 'version': 'scribe_v2'}, {
            'name': 'Scribe v2', 'family': 'Scribe', 'description': 'ElevenLabs speech-to-text model accessed through ElevenAPI.',
            'documentation_url': SOURCES['elevenlabs_api'], 'api_documentation_url': SOURCES['elevenlabs_api'],
            'status': VideoModel.Status.ACTIVE, 'verification_status': VideoModel.Verification.PARTIAL,
        })
        scribe.offerings.add(eleven_api); scribe.workflows.add(speech_workflow)
        eleven_route = self._get(AccessRoute, {'offering': eleven_api, 'name': 'ElevenAPI pay-as-you-go'}, {
            'route_type': AccessRoute.RouteType.API, 'pricing_method': AccessRoute.PricingMethod.PER_USE,
            'description': 'Direct ElevenAPI usage route.', 'is_active': True,
        })
        eleven_route.video_models.add(scribe)
        self._formula_price(model=scribe, workflow=speech_workflow, route=eleven_route, configuration={},
            formula={'schema_version': 1, 'components': [{'key': 'input_audio', 'quantity_key': 'input_audio_hours', 'unit': 'audio hour', 'rate': '0.22'}]},
            source=SOURCES['elevenlabs_api'], notes='Official ElevenAPI Scribe v2 rate: USD 0.22 per audio hour.')
