import json
from django.core.management.base import BaseCommand
from django.core.serializers.json import DjangoJSONEncoder
from django.apps import apps

class Command(BaseCommand):
    help = 'Backs up all data for a specific farm to a JSON file.'

    def add_arguments(self, parser):
        parser.add_argument('farm_id', type=int)
        parser.add_argument('--output', type=str, default='backup.json')

    def handle(self, *args, **options):
        farm_id = options['farm_id']
        output_file = options['output']
        
        data = []
        # Iterate through all models that have a 'farm' or 'farm_id' field
        for model in apps.get_models():
            try:
                # Check if the model has a 'farm' foreign key
                field_names = [f.name for f in model._meta.get_fields()]
                if 'farm' in field_names or 'farm_id' in field_names:
                    # Filter by farm_id (handles both 'farm' and 'farm_id' field names)
                    if 'farm_id' in field_names:
                        qs = model.objects.filter(farm_id=farm_id)
                    else:
                        qs = model.objects.filter(farm=farm_id)
                        
                    for obj in qs:
                        data.append({
                            'model': f"{model._meta.app_label}.{model._meta.model_name}",
                            'pk': obj.pk,
                            'fields': {f.name: getattr(obj, f.name) for f in model._meta.concrete_fields}
                        })
            except Exception:
                pass # Skip models that don't fit the pattern

        with open(output_file, 'w') as f:
            json.dump(data, f, cls=DjangoJSONEncoder, indent=2, default=str)
            
        self.stdout.write(self.style.SUCCESS(f"Backed up {len(data)} records to {output_file}"))