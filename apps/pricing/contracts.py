"""Versioned calculator-specific request contracts over shared price inputs."""
from decimal import Decimal, InvalidOperation
import re


def _decimal(value, field, *, minimum=Decimal('0')):
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError(f'{field} must be a decimal-safe value.')
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f'{field} must be a valid decimal value.')
    if not result.is_finite() or result < minimum:
        raise ValueError(f'{field} must be at least {minimum}.')
    return result


def validate_talking_flyer_contract(value):
    if not isinstance(value, dict) or value.get('schema_version') != 1:
        raise ValueError('talking_flyer must use schema_version 1.')
    script = value.get('script', '')
    if not isinstance(script, str):
        raise ValueError('Talking Flyer script must be text.')
    try:
        if isinstance(value.get('word_count'), bool) or isinstance(value.get('narration_wpm'), bool):
            raise ValueError
        word_count = int(value.get('word_count'))
        wpm = int(value.get('narration_wpm'))
    except (TypeError, ValueError):
        raise ValueError('Talking Flyer word_count and narration_wpm must be integers.')
    if word_count < 0 or not 60 <= wpm <= 240:
        raise ValueError('Talking Flyer word_count must be non-negative and narration_wpm must be 60–240.')
    narration_duration = _decimal(value.get('narration_duration_seconds'), 'narration_duration_seconds')
    plan = value.get('clip_plan')
    if not isinstance(plan, dict) or plan.get('schema_version') != 1:
        raise ValueError('Talking Flyer clip_plan must use schema_version 1.')
    clips = plan.get('clips')
    if not isinstance(clips, list) or not clips or len(clips) > 100:
        raise ValueError('Talking Flyer clip_plan.clips must contain 1–100 clips.')
    normalized, sequences = [], set()
    for index, clip in enumerate(clips):
        if not isinstance(clip, dict):
            raise ValueError(f'clip_plan.clips[{index}] must be an object.')
        try:
            if isinstance(clip.get('sequence'), bool) or isinstance(clip.get('word_count'), bool):
                raise ValueError
            sequence = int(clip.get('sequence'))
            words = int(clip.get('word_count'))
        except (TypeError, ValueError):
            raise ValueError(f'clip_plan.clips[{index}] sequence and word_count must be integers.')
        if sequence < 1 or sequence in sequences or words < 0:
            raise ValueError(f'clip_plan.clips[{index}] has an invalid sequence or word_count.')
        sequences.add(sequence)
        duration = _decimal(clip.get('duration_seconds'), f'clip_plan.clips[{index}].duration_seconds', minimum=Decimal('0.001'))
        reserved = _decimal(clip.get('reserved_duration_seconds', '0'), f'clip_plan.clips[{index}].reserved_duration_seconds')
        usable = _decimal(clip.get('usable_duration_seconds', duration - reserved), f'clip_plan.clips[{index}].usable_duration_seconds')
        if reserved >= duration or usable != duration - reserved:
            raise ValueError(f'clip_plan.clips[{index}] usable duration must equal generated duration minus reserved duration.')
        text = clip.get('text', '')
        if not isinstance(text, str):
            raise ValueError(f'clip_plan.clips[{index}].text must be text.')
        normalized.append({'sequence': sequence, 'duration_seconds': str(duration), 'word_count': words,
            'text': text, 'reserved_duration_seconds': str(reserved), 'usable_duration_seconds': str(usable),
            'billing_assumptions': clip.get('billing_assumptions', {})})
    normalized.sort(key=lambda item: item['sequence'])
    if [item['sequence'] for item in normalized] != list(range(1, len(normalized) + 1)):
        raise ValueError('Talking Flyer clip sequences must be consecutive and start at 1.')
    total_generated = sum((Decimal(item['duration_seconds']) for item in normalized), Decimal('0'))
    total_reserved = sum((Decimal(item['reserved_duration_seconds']) for item in normalized), Decimal('0'))
    total_usable = sum((Decimal(item['usable_duration_seconds']) for item in normalized), Decimal('0'))
    if sum(item['word_count'] for item in normalized) != word_count:
        raise ValueError('Talking Flyer clip word counts must sum to the script word_count.')
    if 'clip_count' in plan and int(plan['clip_count']) != len(normalized):
        raise ValueError('Talking Flyer clip_count must match the supplied clip list.')
    if 'total_planned_generated_duration_seconds' in plan and _decimal(plan['total_planned_generated_duration_seconds'], 'total_planned_generated_duration_seconds') != total_generated:
        raise ValueError('Total planned generated duration must equal the sum of clip durations.')
    if 'total_reserved_duration_seconds' in plan and _decimal(plan['total_reserved_duration_seconds'], 'total_reserved_duration_seconds') != total_reserved:
        raise ValueError('Total reserved duration must equal the sum of clip reserved durations.')
    if 'total_usable_duration_seconds' in plan and _decimal(plan['total_usable_duration_seconds'], 'total_usable_duration_seconds') != total_usable:
        raise ValueError('Total usable duration must equal the sum of clip usable durations.')
    if script and word_count != len(script.split()):
        raise ValueError('Talking Flyer word_count must match the supplied script.')
    preparation = value.get('script_preparation_method', 'existing')
    if preparation not in ('existing', 'manual', 'ai_assisted'):
        raise ValueError('script_preparation_method must be existing, manual, or ai_assisted.')
    title = value.get('project_title', '')
    if not isinstance(title, str) or len(title) > 160:
        raise ValueError('project_title must be text no longer than 160 characters.')
    script_title = value.get('script_title', '')
    if not isinstance(script_title, str) or len(script_title) > 160:
        raise ValueError('script_title must be text no longer than 160 characters.')
    creative_text = {}
    for key, limit in (('project_idea', 4000), ('original_prompt', 10000), ('additional_context', 10000),
                       ('future_refinement_description', 4000)):
        text = value.get(key, '')
        if not isinstance(text, str) or len(text) > limit:
            raise ValueError(f'{key} must be text no longer than {limit} characters.')
        creative_text[key] = text
    def whole_rounds(key):
        raw = value.get(key, 0)
        if isinstance(raw, bool):
            raise ValueError(f'{key} must be a non-negative whole number.')
        try:
            result = int(raw)
        except (TypeError, ValueError):
            raise ValueError(f'{key} must be a non-negative whole number.')
        if result < 0 or result > 100:
            raise ValueError(f'{key} must be between 0 and 100.')
        return result
    revision_rounds = whole_rounds('revision_rounds')
    future_refinement_rounds = whole_rounds('future_refinement_rounds')
    raw_usage = value.get('script_usage_assumptions', {})
    if not isinstance(raw_usage, dict) or set(raw_usage) - {'historical_initial', 'historical_revisions', 'future_refinement'}:
        raise ValueError('script_usage_assumptions must contain only supported script costing sections.')
    usage_assumptions = {}
    for section in ('historical_initial', 'historical_revisions', 'future_refinement'):
        quantities = raw_usage.get(section, {})
        if not isinstance(quantities, dict) or len(quantities) > 24:
            raise ValueError(f'script_usage_assumptions.{section} must be a quantity object.')
        normalized_quantities = {}
        for key, quantity in quantities.items():
            if not isinstance(key, str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', key):
                raise ValueError(f'script_usage_assumptions.{section} contains an invalid quantity key.')
            normalized_quantities[key] = str(_decimal(quantity, f'script_usage_assumptions.{section}.{key}'))
        usage_assumptions[section] = normalized_quantities
    audio_approach = value.get('audio_approach', 'native')
    if audio_approach not in ('native', 'separate', 'manual', 'existing'):
        raise ValueError('audio_approach must be native, separate, manual, or existing.')
    preferred_duration = _decimal(value.get('preferred_clip_duration_seconds', normalized[0]['duration_seconds']), 'preferred_clip_duration_seconds', minimum=Decimal('1'))
    if preferred_duration > Decimal('600'):
        raise ValueError('preferred_clip_duration_seconds must not exceed 600.')
    reserved_per_clip = _decimal(value.get('reserved_seconds_per_clip', '0'), 'reserved_seconds_per_clip')
    return {'schema_version': 1, 'script': script, 'script_title': script_title, 'project_title': title,
        'script_preparation_method': preparation, **creative_text, 'revision_rounds': revision_rounds,
        'future_refinement_rounds': future_refinement_rounds, 'script_usage_assumptions': usage_assumptions,
        'audio_approach': audio_approach, 'preferred_clip_duration_seconds': str(preferred_duration),
        'reserved_seconds_per_clip': str(reserved_per_clip), 'word_count': word_count, 'narration_wpm': wpm,
        'narration_duration_seconds': str(narration_duration), 'clip_plan': {'schema_version': 1,
            'clip_count': len(normalized), 'clips': normalized,
            'total_planned_generated_duration_seconds': str(total_generated),
            'total_reserved_duration_seconds': str(total_reserved), 'total_usable_duration_seconds': str(total_usable),
            'billing_assumptions': plan.get('billing_assumptions', {})}}


def validate_video_generation_contract(value, raw_tools):
    if not isinstance(value, dict) or value.get('schema_version') != 1:
        raise ValueError('video_generation must use schema_version 1.')
    brief = value.get('video_brief', '')
    if not isinstance(brief, str) or not brief.strip() or len(brief) > 4000:
        raise ValueError('video_generation.video_brief must be 1–4000 characters.')
    def text_field(key, limit, required=False):
        result = value.get(key, '')
        if not isinstance(result, str) or len(result) > limit or (required and not result.strip()):
            qualifier = ' and must not be empty' if required else ''
            raise ValueError(f'The field video_generation.{key} must be text of at most {limit} characters{qualifier}.')
        return result

    title = text_field('title', 160)
    purpose = text_field('purpose', 500)
    target_audience = text_field('target_audience', 500)
    destination_platform = text_field('destination_platform', 160)
    aspect_ratio = text_field('aspect_ratio', 80)
    output_resolution = text_field('output_resolution', 80)
    visual_style = text_field('visual_style', 1000)
    production_instructions = text_field('production_instructions', 2000)
    tone = text_field('tone', 500)
    narrative_direction = text_field('narrative_direction', 1000)
    script_directions = text_field('script_directions', 4000)
    visual_asset_approach = value.get('visual_asset_approach', 'none')
    if visual_asset_approach not in ('none', 'existing', 'ai_generated', 'manual'):
        raise ValueError('visual_asset_approach is invalid.')
    asset_quantity = _decimal(value.get('visual_asset_quantity', '0'), 'visual_asset_quantity', minimum=Decimal('0'))
    if asset_quantity != asset_quantity.to_integral_value():
        raise ValueError('visual_asset_quantity must be a whole number.')
    audio_approach = value.get('audio_approach', 'none')
    music_approach = value.get('music_approach', 'none')
    sound_effects_approach = value.get('sound_effects_approach', 'none')
    if audio_approach not in ('none', 'native_model', 'ai_voice', 'manual_recording', 'existing_audio', 'mixed'):
        raise ValueError('audio_approach is invalid.')
    if music_approach not in ('none', 'ai_generated', 'existing', 'manual') or sound_effects_approach not in ('none', 'ai_generated', 'existing', 'manual'):
        raise ValueError('music_approach or sound_effects_approach is invalid.')
    method = value.get('script_preparation_method', 'existing')
    method = {'self_written': 'manual'}.get(method, method)
    if method not in ('existing', 'manual', 'ai_assisted', 'none'):
        raise ValueError('script_preparation_method must be existing, manual, ai_assisted, or none.')
    script = value.get('script', '')
    if not isinstance(script, str) or len(script) > 50000:
        raise ValueError('Video Generation script must be text of at most 50,000 characters.')
    tool_id = value.get('scriptwriting_tool_id')
    selected_tool_ids = {str(item.get('tool_id')) for item in raw_tools if isinstance(item, dict)}
    if method != 'ai_assisted' and tool_id:
        raise ValueError('Non-AI script preparation cannot select an AI scriptwriting tool.')
    if method == 'ai_assisted' and (not tool_id or str(tool_id) not in selected_tool_ids):
        raise ValueError('AI-assisted script preparation must select its priced scriptwriting tool.')
    scenes = value.get('scenes', [])
    if not isinstance(scenes, list) or not 1 <= len(scenes) <= 100:
        raise ValueError('video_generation.scenes must contain 1–100 scenes.')
    normalized_scenes, seen = [], set()
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            raise ValueError(f'video_generation.scenes[{index}] must be an object.')
        try:
            if isinstance(scene.get('sequence'), bool):
                raise ValueError
            sequence = int(scene.get('sequence'))
        except (TypeError, ValueError):
            raise ValueError(f'video_generation.scenes[{index}].sequence must be an integer.')
        def scene_text(key, limit, default=''):
            result = scene.get(key, default)
            if not isinstance(result, str) or len(result) > limit:
                raise ValueError(f'video_generation.scenes[{index}].{key} must be text of at most {limit} characters.')
            return result
        description = scene_text('description', 2000)
        if sequence < 1 or sequence in seen or not description.strip():
            raise ValueError(f'video_generation.scenes[{index}] has an invalid sequence or description.')
        seen.add(sequence)
        duration = scene.get('planned_duration_seconds')
        if duration in (None, ''):
            raise ValueError(f'video_generation.scenes[{index}].planned_duration_seconds is required.')
        generation_method = scene.get('generation_method', 'ai_video')
        if generation_method not in ('ai_video', 'existing_assets', 'manual', 'other'):
            raise ValueError(f'video_generation.scenes[{index}].generation_method is invalid.')
        reference_image_url = scene_text('reference_image_url', 2000)
        if reference_image_url and not reference_image_url.startswith(('https://', 'http://')):
            raise ValueError(f'video_generation.scenes[{index}].reference_image_url must be an HTTP(S) URL.')
        generated_duration = scene.get('expected_generated_duration_seconds')
        normalized_scenes.append({'sequence': sequence, 'title': scene_text('title', 180),
            'description': description, 'visual_direction': scene_text('visual_direction', 2000),
            'camera_direction': scene_text('camera_direction', 500), 'generation_prompt': scene_text('generation_prompt', 4000),
            'generation_method': generation_method, 'reference_image_url': reference_image_url,
            'planned_duration_seconds': str(_decimal(duration, f'video_generation.scenes[{index}].planned_duration_seconds', minimum=Decimal('0.001'))) if duration is not None else None,
            'expected_generated_duration_seconds': str(_decimal(generated_duration, f'video_generation.scenes[{index}].expected_generated_duration_seconds', minimum=Decimal('0.001'))) if generated_duration not in (None, '') else None,
            'required_visual_assets': scene_text('required_visual_assets', 1000),
            'required_voice_audio': scene_text('required_voice_audio', 1000),
            'production_notes': scene_text('production_notes', 1000)})
    if seen and seen != set(range(1, len(seen) + 1)):
        raise ValueError('Video Generation scene sequences must be consecutive and start at 1.')
    normalized_scenes.sort(key=lambda item: item['sequence'])
    planned_duration = sum((_decimal(item['planned_duration_seconds'], 'scene duration') for item in normalized_scenes if item['planned_duration_seconds'] is not None), Decimal('0'))
    expected_generated_duration = sum((_decimal(item['expected_generated_duration_seconds'] or item['planned_duration_seconds'], 'expected generated duration') for item in normalized_scenes if item['generation_method'] == 'ai_video'), Decimal('0'))
    target_duration = value.get('target_finished_duration_seconds')
    if target_duration in (None, ''):
        raise ValueError('video_generation.target_finished_duration_seconds is required.')
    return {'schema_version': 1, 'title': title, 'video_brief': brief, 'purpose': purpose,
        'target_audience': target_audience, 'destination_platform': destination_platform,
        'aspect_ratio': aspect_ratio, 'output_resolution': output_resolution,
        'visual_style': visual_style, 'production_instructions': production_instructions,
        'tone': tone, 'narrative_direction': narrative_direction, 'script_preparation_method': method,
        'script_directions': script_directions, 'script': script,
        'visual_asset_approach': visual_asset_approach, 'visual_asset_quantity': str(asset_quantity),
        'audio_approach': audio_approach, 'music_approach': music_approach,
        'sound_effects_approach': sound_effects_approach,
        'scriptwriting_tool_id': str(tool_id) if tool_id else None, 'scenes': normalized_scenes,
        'target_finished_duration_seconds': str(_decimal(target_duration, 'target_finished_duration_seconds', minimum=Decimal('0.001'))),
        'total_planned_scene_duration_seconds': str(planned_duration),
        'total_expected_generated_duration_seconds': str(expected_generated_duration)}
