#!/usr/bin/env python
"""
Script to populate the BusinessLogicProcessor model with built-in processors
Run this after migrations: python manage.py shell < populate_processors.py
"""

import os
import sys
import django

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'system.settings.development')
django.setup()

from django.contrib.auth.models import User
from apps.workflow_automation.models import BusinessLogicProcessor
from apps.workflow_automation.processors import PROCESSOR_REGISTRY

def populate_processors():
    # Get or create a system user
    system_user, created = User.objects.get_or_create(
        username='system',
        defaults={
            'email': 'system@example.com',
            'first_name': 'System',
            'last_name': 'User',
            'is_staff': True,
            'is_superuser': True
        }
    )
    
    print(f"Using system user: {system_user.username}")
    
    # Create processors from registry
    for key, info in PROCESSOR_REGISTRY.items():
        processor, created = BusinessLogicProcessor.objects.get_or_create(
            name=key,
            defaults={
                'description': info['description'],
                'function_path': f'apps.workflow_automation.processors.{key}',
                'input_schema': {'type': 'array', 'items': {'type': 'object'}},
                'output_schema': {'type': 'array', 'items': {'type': 'object'}},
                'created_by': system_user
            }
        )
        
        if created:
            print(f"Created processor: {processor.name}")
        else:
            print(f"Processor already exists: {processor.name}")

if __name__ == '__main__':
    populate_processors()
    print("Processor population completed!")