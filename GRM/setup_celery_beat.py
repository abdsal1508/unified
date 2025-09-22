#!/usr/bin/env python
"""
Script to setup Celery Beat periodic task for workflow scheduling
Run this after migrations: python manage.py shell < setup_celery_beat.py
"""

import os
import sys
import django

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'system.settings.development')
django.setup()

from django_celery_beat.models import PeriodicTask, CrontabSchedule
import json

def setup_workflow_scheduler():
    # Create crontab schedule to run every minute
    schedule, created = CrontabSchedule.objects.get_or_create(
        minute='*',
        hour='*',
        day_of_week='*',
        day_of_month='*',
        month_of_year='*',
    )
    
    if created:
        print("Created crontab schedule for every minute")
    else:
        print("Crontab schedule already exists")
    
    # Create periodic task
    task, created = PeriodicTask.objects.get_or_create(
        name='Run Scheduled Workflows',
        defaults={
            'task': 'apps.workflow_automation.tasks.run_scheduled_workflows',
            'crontab': schedule,
            'enabled': True,
        }
    )
    
    if created:
        print("Created periodic task for workflow scheduling")
    else:
        print("Periodic task already exists")
        # Update existing task
        task.crontab = schedule
        task.enabled = True
        task.save()
        print("Updated existing periodic task")

if __name__ == '__main__':
    setup_workflow_scheduler()
    print("Celery Beat setup completed!")