"""Merge the reviewed local reference catalogue into the configured database."""

from pathlib import Path

from django.core import serializers
from django.core.management.base import BaseCommand, CommandError
from django.db import models, transaction


FIXTURE_PATH = Path(__file__).resolve().parents[2] / 'fixtures' / 'render_catalogue.json'
ADDITIONAL_IDENTITIES = {
    'video_registry.evidence': (('model', 'capability', 'source_url'),),
    'pricing.creditpackage': (('provider', 'name', 'effective_from', 'record_kind'),),
    'pricing.productiontoolpricing': (('tool', 'name', 'cost_type', 'method', 'effective_from'),),
}


class Command(BaseCommand):
    help = 'Merge safe catalogue data exported from local SQLite; existing database values are preserved.'

    def handle(self, *args, **options):
        try:
            fixture = FIXTURE_PATH.read_text(encoding='utf-8')
        except OSError as exc:
            raise CommandError(f'Could not read the local catalogue fixture: {exc}') from exc

        created = 0
        preserved = 0
        pk_map = {}
        pending_many_to_many = []
        try:
            with transaction.atomic():
                for item in serializers.deserialize('json', fixture):
                    instance = item.object
                    model = type(instance)
                    source_pk = instance.pk
                    self._remap_foreign_keys(instance, pk_map)
                    existing = self._find_existing(instance)
                    if existing is not None:
                        pk_map[(model, source_pk)] = existing.pk
                        preserved += 1
                        continue

                    many_to_many = item.m2m_data or {}
                    item.save(save_m2m=False, force_insert=True)
                    pk_map[(model, source_pk)] = instance.pk
                    created += 1
                    if many_to_many:
                        pending_many_to_many.append((model, instance.pk, many_to_many))

                for model, instance_pk, relations in pending_many_to_many:
                    instance = model._base_manager.get(pk=instance_pk)
                    for field_name, source_related_pks in relations.items():
                        related_model = model._meta.get_field(field_name).remote_field.model
                        related_pks = [
                            pk_map.get((related_model, related_pk), related_pk)
                            for related_pk in source_related_pks
                        ]
                        getattr(instance, field_name).set_base(related_pks, raw=True)
        except Exception as exc:
            raise CommandError(f'Local catalogue import failed and was rolled back: {exc}') from exc

        self.stdout.write(f'Local catalogue merged: created={created}; existing rows preserved={preserved}.')

    @staticmethod
    def _remap_foreign_keys(instance, pk_map):
        for field in instance._meta.concrete_fields:
            if not field.is_relation or not (field.many_to_one or field.one_to_one):
                continue
            source_related_pk = getattr(instance, field.attname)
            mapped_pk = pk_map.get((field.remote_field.model, source_related_pk))
            if mapped_pk is not None:
                setattr(instance, field.attname, mapped_pk)

    @staticmethod
    def _find_existing(instance):
        model = type(instance)
        manager = model._default_manager
        existing = manager.filter(pk=instance.pk).first()
        if existing is not None:
            return existing

        identity_sets = [
            (field.name,)
            for field in model._meta.fields
            if field.unique and not field.primary_key
        ]
        identity_sets.extend(
            constraint.fields
            for constraint in model._meta.constraints
            if isinstance(constraint, models.UniqueConstraint) and constraint.fields
        )
        identity_sets.extend(
            ADDITIONAL_IDENTITIES.get(model._meta.label_lower, ())
        )

        for field_names in identity_sets:
            filters = {}
            for field_name in field_names:
                field = model._meta.get_field(field_name)
                value = getattr(instance, field.attname)
                if value is None:
                    break
                filters[field.attname] = value
            else:
                existing = manager.filter(**filters).first()
                if existing is not None:
                    return existing
        return None
