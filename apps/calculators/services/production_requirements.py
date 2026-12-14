"""Persistence and validation for the manual Talking Flyer breakdown."""
import uuid
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.calculators.models import (
    FlyerAudioRequirement, FlyerCharacter, FlyerScene, FlyerVisualAsset, FlyerVoice,
)


COLLECTIONS = {
    'characters': (FlyerCharacter, {'name', 'character_type', 'description', 'speaks', 'dialogue_reference', 'appearance_notes', 'existing_asset'}),
    'scenes': (FlyerScene, {'name', 'description', 'location', 'setting_type', 'notes'}),
    'voices': (FlyerVoice, {'name', 'kind', 'method', 'description', 'language', 'accent', 'notes'}),
    'assets': (FlyerVisualAsset, {'name', 'category', 'description', 'exists_already', 'shared', 'product_reference', 'consistency_notes', 'notes'}),
    'audio': (FlyerAudioRequirement, {'name', 'kind', 'description', 'exists_already', 'duration_seconds', 'notes'}),
}
ALLOWED_VALUES = {
    ('characters', 'character_type'): {'human', 'non-human', 'mascot', 'animal', 'animated', 'other'},
    ('scenes', 'setting_type'): {'indoor', 'outdoor', 'studio', 'product-focused', 'abstract-or-animated', 'other'},
    ('voices', 'kind'): {'narration', 'character-dialogue'},
    ('voices', 'method'): {'existing-recording', 'new-text-to-speech', 'voice-conversion', 'other'},
    ('assets', 'category'): {'human-character', 'non-human-character-or-mascot', 'product', 'object-or-prop', 'environment-or-background', 'scene-image', 'reference-image', 'other'},
    ('audio', 'kind'): {'background-music', 'sound-effect', 'ambient-audio', 'other'},
}


@transaction.atomic
def save_breakdown(requirements, submitted):
    """Upsert records by UUID and replace only relationships owned by this draft."""
    clean = {}
    for collection, (model, fields) in COLLECTIONS.items():
        rows = submitted.get(collection, [])
        if len(rows) > 250:
            raise ValidationError(f'You can save at most 250 {collection} records at once.')
        clean[collection] = []
        keep = []
        for raw in rows:
            if not isinstance(raw, dict):
                raise ValidationError(f'Each {collection} record must be an object.')
            try:
                pk = uuid.UUID(str(raw.get('id') or uuid.uuid4()))
            except (ValueError, TypeError, AttributeError):
                raise ValidationError(f'Invalid {collection} record id.')
            obj = model.objects.filter(pk=pk).first()
            if obj and obj.requirements_id != requirements.pk:
                raise ValidationError('A referenced production record is not part of this draft.')
            obj = obj or model(pk=pk, requirements=requirements)
            for key in fields:
                value = raw.get(key, getattr(obj, key, None))
                if key in {'speaks', 'existing_asset', 'exists_already', 'shared'}:
                    if key in raw and not isinstance(value, bool):
                        raise ValidationError(f'{key.replace("_", " ").capitalize()} must be true or false.')
                    value = bool(value)
                if (collection, key) in ALLOWED_VALUES and value not in ALLOWED_VALUES[(collection, key)]:
                    raise ValidationError(f'Invalid {key.replace("_", " ")} for {collection}.')
                if key == 'duration_seconds':
                    try:
                        value = Decimal(str(value)) if value not in (None, '') else None
                    except InvalidOperation:
                        raise ValidationError('Audio duration must be a number.')
                    if value is not None and value < 0:
                        raise ValidationError('Audio duration cannot be negative.')
                if isinstance(value, str):
                    value = value.strip()
                setattr(obj, key, value)
            if not getattr(obj, 'name', '').strip() and collection != 'voices':
                raise ValidationError(f'Name is required for each {collection[:-1]} record.')
            obj.full_clean()
            obj.save()
            raw['_saved_id'] = str(obj.pk)
            keep.append(obj.pk)
            clean[collection].append((obj, raw))
        model.objects.filter(requirements=requirements).exclude(pk__in=keep).delete()

    scenes = {str(obj.pk): obj for obj, _ in clean['scenes']}
    by_name = {}
    for obj, _ in clean['scenes']:
        by_name.setdefault(obj.name, []).append(obj)

    def scene_ids(raw, key):
        labels = [part.strip() for part in str(raw.get(key, '')).split(',') if part.strip()]
        result = []
        for label in labels:
            matches = by_name.get(label, [])
            if len(matches) != 1:
                raise ValidationError(f'{label!r} must identify one scene in this breakdown.')
            result.append(matches[0])
        return result

    character_names = {}
    for obj, raw in clean['characters']:
        character_names.setdefault(obj.name, []).append(obj)
        voice_label = (raw.get('voice_requirement') or '').strip()
        voice_matches = [voice for voice, _ in clean['voices'] if voice.name == voice_label]
        if voice_label and len(voice_matches) != 1:
            raise ValidationError(f'Voice requirement for {obj.name} must match one voice record.')
        obj.voice = voice_matches[0] if voice_matches else None
        obj.save(update_fields=['voice'])

    for obj, raw in clean['assets']:
        char_name = (raw.get('character_name') or '').strip()
        matches = character_names.get(char_name, [])
        if char_name and len(matches) != 1:
            raise ValidationError(f'Character for asset {obj.name} must match one character record.')
        obj.character = matches[0] if matches else None
        variation = (raw.get('variation_of') or '').strip()
        parents = [asset for asset, _ in clean['assets'] if asset.name == variation]
        if variation and (len(parents) != 1 or parents[0].pk == obj.pk or obj.shared):
            raise ValidationError('A scene-specific variation must refer to one different shared asset.')
        obj.variation_of = parents[0] if variation else None
        if variation:
            obj.shared = False
        obj.save(update_fields=['character', 'variation_of', 'shared'])

    # Voice rows and scene entries are retained as relational records; their character links use FK above.
    for obj, raw in clean['scenes']:
        char_labels = [part.strip() for part in str(raw.get('character_names', '')).split(',') if part.strip()]
        chars = []
        for label in char_labels:
            matches = character_names.get(label, [])
            if len(matches) != 1:
                raise ValidationError(f'{label!r} must identify one character in this breakdown.')
            chars.append(matches[0])
        chars.extend(character for character, char_raw in clean['characters']
                     if obj in scene_ids(char_raw, 'scene_names'))
        obj.characters.set(set(chars))
        asset_labels = [part.strip() for part in str(raw.get('asset_names', '')).split(',') if part.strip()]
        assets = [asset for asset, _ in clean['assets'] if asset.name in asset_labels]
        if len(assets) != len(set(asset_labels)):
            raise ValidationError('Each scene asset name must match an asset in this breakdown.')
        assets.extend(asset for asset, asset_raw in clean['assets'] if obj in scene_ids(asset_raw, 'scene_names'))
        obj.assets.set(set(assets))
        obj.audio_requirements.set([audio for audio, raw_audio in clean['audio'] if obj in scene_ids(raw_audio, 'scene_names')])

    for obj, raw in clean['audio']:
        obj.scenes.set(scene_ids(raw, 'scene_names'))

    requirements.breakdown = {
        name: [{**{key: value for key, value in raw.items() if key != '_saved_id'}, 'id': raw['_saved_id']} for _, raw in records]
        for name, records in clean.items()
    }
    requirements.confirmed = bool(submitted.get('confirmed', False))
    requirements.script_review_required = not requirements.confirmed
    requirements.save(update_fields=('breakdown', 'confirmed', 'script_review_required', 'updated_at'))
    return requirements.breakdown
