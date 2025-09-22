from django.db import models
from django.contrib.auth.models import User
import json

class BusinessLogicProcessor(models.Model):
    """Custom business logic processors that can be used in workflows"""
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField()
    function_path = models.CharField(max_length=200, help_text="Python path to the processor function (e.g., 'apps.workflow_automation.processors.calculate_totals')")
    input_schema = models.JSONField(default=dict, help_text="JSON schema describing expected input parameters")
    output_schema = models.JSONField(default=dict, help_text="JSON schema describing output format")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, on_delete=models.CASCADE)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

class WorkflowTemplate(models.Model):
    """Main workflow template that contains multiple steps"""
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, on_delete=models.CASCADE)
    
    # Scheduling
    cron_expression = models.CharField(max_length=100, blank=True, help_text="Cron expression for scheduling (e.g., '0 9 * * *')")
    
    # Email settings
    email_recipients = models.TextField(blank=True, help_text="Comma-separated email addresses")
    email_subject = models.CharField(max_length=255, default="Workflow Results")
    
    # Execution tracking
    last_run = models.DateTimeField(null=True, blank=True)
    last_status = models.CharField(max_length=20, default='never_run', choices=[
        ('never_run', 'Never Run'),
        ('running', 'Running'),
        ('success', 'Success'),
        ('failed', 'Failed'),
    ])

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

class WorkflowStep(models.Model):
    """Individual steps in a workflow"""
    STEP_TYPES = [
        ('query', 'Database Query'),
        ('processor', 'Business Logic Processor'),
    ]
    
    workflow = models.ForeignKey(WorkflowTemplate, on_delete=models.CASCADE, related_name='steps')
    name = models.CharField(max_length=200)
    step_type = models.CharField(max_length=20, choices=STEP_TYPES)
    order = models.PositiveIntegerField()
    
    # Query configuration (for query steps)
    query_config = models.JSONField(default=dict, blank=True)
    
    # Processor configuration (for processor steps)
    processor = models.ForeignKey(BusinessLogicProcessor, on_delete=models.CASCADE, null=True, blank=True)
    processor_params = models.JSONField(default=dict, blank=True)
    
    # Data flow configuration
    input_mapping = models.JSONField(default=dict, blank=True, help_text="How to map data from previous steps")
    output_alias = models.CharField(max_length=100, blank=True, help_text="Alias for this step's output data")
    
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['workflow', 'order']
        unique_together = ['workflow', 'order']

    def __str__(self):
        return f"{self.workflow.name} - Step {self.order}: {self.name}"

class WorkflowExecution(models.Model):
    """Track workflow executions"""
    workflow = models.ForeignKey(WorkflowTemplate, on_delete=models.CASCADE, related_name='executions')
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=[
        ('running', 'Running'),
        ('success', 'Success'),
        ('failed', 'Failed'),
    ])
    error_message = models.TextField(blank=True)
    execution_data = models.JSONField(default=dict, help_text="Data passed between steps")
    
    class Meta:
        ordering = ['-started_at']

    def __str__(self):
        return f"{self.workflow.name} - {self.started_at}"

class WorkflowStepExecution(models.Model):
    """Track individual step executions"""
    execution = models.ForeignKey(WorkflowExecution, on_delete=models.CASCADE, related_name='step_executions')
    step = models.ForeignKey(WorkflowStep, on_delete=models.CASCADE)
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=[
        ('running', 'Running'),
        ('success', 'Success'),
        ('failed', 'Failed'),
    ])
    input_data = models.JSONField(default=dict)
    output_data = models.JSONField(default=dict)
    error_message = models.TextField(blank=True)
    execution_time = models.FloatField(null=True, blank=True)
    
    class Meta:
        ordering = ['execution', 'step__order']

    def __str__(self):
        return f"{self.execution} - {self.step.name}"