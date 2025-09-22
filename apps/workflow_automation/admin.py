from django.contrib import admin
from django.urls import path, reverse
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponse
from django.utils.html import format_html
from django.contrib import messages
from django.apps import apps
from django.db import connection
from .models import BusinessLogicProcessor, WorkflowTemplate, WorkflowStep, WorkflowExecution, WorkflowStepExecution
from .processors import PROCESSOR_REGISTRY
from .tasks import execute_workflow
import json

def dictfetchall(cursor):
    """Return all rows from a cursor as a list of dictionaries."""
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]

class WorkflowStepInline(admin.TabularInline):
    model = WorkflowStep
    extra = 0
    fields = ('order', 'name', 'step_type', 'is_active')
    readonly_fields = ('order',)

@admin.register(BusinessLogicProcessor)
class BusinessLogicProcessorAdmin(admin.ModelAdmin):
    list_display = ('name', 'description', 'is_active', 'created_at')
    list_filter = ('is_active', 'created_at')
    search_fields = ('name', 'description')
    readonly_fields = ('created_at',)
    
    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

@admin.register(WorkflowTemplate)
class WorkflowTemplateAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_active', 'last_status', 'last_run', 'step_count', 'actions_column')
    list_filter = ('is_active', 'last_status', 'created_at')
    search_fields = ('name', 'description')
    readonly_fields = ('created_at', 'last_run', 'last_status')
    inlines = [WorkflowStepInline]
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('name', 'description', 'is_active')
        }),
        ('Scheduling', {
            'fields': ('cron_expression',)
        }),
        ('Email Settings', {
            'fields': ('email_recipients', 'email_subject')
        }),
        ('Execution Status', {
            'fields': ('last_run', 'last_status'),
            'classes': ('collapse',)
        }),
    )
    
    def step_count(self, obj):
        return obj.steps.count()
    step_count.short_description = 'Steps'
    
    def actions_column(self, obj):
        return format_html(
            '<a class="button" href="{}">Build Workflow</a>&nbsp;'
            '<a class="button" href="{}">Execute Now</a>&nbsp;'
            '<a class="button" href="{}">View Executions</a>',
            reverse("admin:workflow_automation_workflowtemplate_build", args=[obj.pk]),
            reverse("admin:workflow_automation_workflowtemplate_execute", args=[obj.pk]),
            reverse("admin:workflow_automation_workflowtemplate_executions", args=[obj.pk]),
        )
    actions_column.short_description = "Actions"
    
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path('<int:pk>/build/', self.admin_site.admin_view(self.build_workflow_view), name="workflow_automation_workflowtemplate_build"),
            path('<int:pk>/execute/', self.admin_site.admin_view(self.execute_workflow_view), name="workflow_automation_workflowtemplate_execute"),
            path('<int:pk>/executions/', self.admin_site.admin_view(self.workflow_executions_view), name="workflow_automation_workflowtemplate_executions"),
            path('api/models/', self.admin_site.admin_view(self.get_models_api), name="workflow_automation_models_api"),
            path('api/query/', self.admin_site.admin_view(self.execute_query_api), name="workflow_automation_query_api"),
            path('api/processors/', self.admin_site.admin_view(self.get_processors_api), name="workflow_automation_processors_api"),
            path('<int:pk>/save-workflow/', self.admin_site.admin_view(self.save_workflow_api), name="workflow_automation_save_workflow"),
        ]
        return custom_urls + urls
    
    def build_workflow_view(self, request, pk):
        workflow = get_object_or_404(WorkflowTemplate, pk=pk)
        
        # Get existing steps
        steps = list(workflow.steps.all().order_by('order').values(
            'id', 'name', 'step_type', 'order', 'query_config', 
            'processor_id', 'processor_params', 'input_mapping', 'output_alias'
        ))
        
        context = {
            'workflow': workflow,
            'steps_json': json.dumps(steps),
            'title': f'Build Workflow: {workflow.name}',
            'opts': self.model._meta,
        }
        
        return render(request, 'admin/workflow_automation/build_workflow.html', context)
    
    def execute_workflow_view(self, request, pk):
        workflow = get_object_or_404(WorkflowTemplate, pk=pk)
        
        if request.method == 'POST':
            # Execute workflow asynchronously
            execute_workflow.delay(workflow.id)
            messages.success(request, f'Workflow "{workflow.name}" execution started.')
            return redirect('admin:workflow_automation_workflowtemplate_changelist')
        
        context = {
            'workflow': workflow,
            'title': f'Execute Workflow: {workflow.name}',
            'opts': self.model._meta,
        }
        
        return render(request, 'admin/workflow_automation/execute_workflow.html', context)
    
    def workflow_executions_view(self, request, pk):
        workflow = get_object_or_404(WorkflowTemplate, pk=pk)
        executions = workflow.executions.all()[:50]  # Last 50 executions
        
        context = {
            'workflow': workflow,
            'executions': executions,
            'title': f'Executions: {workflow.name}',
            'opts': self.model._meta,
        }
        
        return render(request, 'admin/workflow_automation/workflow_executions.html', context)
    
    def get_models_api(self, request):
        """API endpoint to get available Django models"""
        try:
            models_dict = {}
            for model in apps.get_models():
                if 'django.contrib' in model.__module__:
                    continue
                    
                db_table_name = model._meta.db_table
                
                if db_table_name in models_dict:
                    continue
                
                fields = []
                for field in model._meta.get_fields():
                    if hasattr(field, 'column'):
                        fields.append(field.column)
                
                models_dict[db_table_name] = {
                    'displayName': model.__name__,
                    'tableName': db_table_name,
                    'fields': sorted(list(set(fields))),
                }
            
            final_models_data = sorted(models_dict.values(), key=lambda x: x['displayName'])
            return JsonResponse({'models': final_models_data})
            
        except Exception as e:
            return JsonResponse({'error': str(e)}, status=500)
    
    def execute_query_api(self, request):
        """API endpoint to execute queries"""
        if request.method != 'POST':
            return JsonResponse({'error': 'POST method required'}, status=405)
        
        try:
            data = json.loads(request.body)
            
            # Build and execute query (reusing logic from query app)
            from apps.query.views import query_builder_api
            from django.test import RequestFactory
            
            factory = RequestFactory()
            query_request = factory.post('/query/api/query/', 
                                       data=json.dumps(data),
                                       content_type='application/json')
            
            response = query_builder_api(query_request)
            
            if response.status_code == 200:
                response_data = json.loads(response.content)
                return JsonResponse(response_data)
            else:
                error_data = json.loads(response.content)
                return JsonResponse(error_data, status=response.status_code)
                
        except Exception as e:
            return JsonResponse({'error': str(e)}, status=500)
    
    def get_processors_api(self, request):
        """API endpoint to get available processors"""
        processors = []
        for key, info in PROCESSOR_REGISTRY.items():
            processors.append({
                'key': key,
                'name': key.replace('_', ' ').title(),
                'description': info['description'],
                'params': info['params']
            })
        
        return JsonResponse({'processors': processors})
    
    def save_workflow_api(self, request, pk):
        """API endpoint to save workflow steps"""
        if request.method != 'POST':
            return JsonResponse({'error': 'POST method required'}, status=405)
        
        try:
            workflow = get_object_or_404(WorkflowTemplate, pk=pk)
            data = json.loads(request.body)
            steps_data = data.get('steps', [])
            
            # Delete existing steps
            workflow.steps.all().delete()
            
            # Create new steps
            for step_data in steps_data:
                WorkflowStep.objects.create(
                    workflow=workflow,
                    name=step_data.get('name', ''),
                    step_type=step_data.get('step_type', 'query'),
                    order=step_data.get('order', 1),
                    query_config=step_data.get('query_config', {}),
                    processor_id=step_data.get('processor_id'),
                    processor_params=step_data.get('processor_params', {}),
                    input_mapping=step_data.get('input_mapping', {}),
                    output_alias=step_data.get('output_alias', ''),
                )
            
            return JsonResponse({'success': True, 'message': 'Workflow saved successfully'})
            
        except Exception as e:
            return JsonResponse({'error': str(e)}, status=500)
    
    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

@admin.register(WorkflowExecution)
class WorkflowExecutionAdmin(admin.ModelAdmin):
    list_display = ('workflow', 'started_at', 'completed_at', 'status', 'duration')
    list_filter = ('status', 'started_at', 'workflow')
    readonly_fields = ('started_at', 'completed_at', 'execution_data')
    
    def duration(self, obj):
        if obj.completed_at and obj.started_at:
            duration = obj.completed_at - obj.started_at
            return f"{duration.total_seconds():.2f}s"
        return "Running..." if obj.status == 'running' else "N/A"
    duration.short_description = 'Duration'
    
    def has_add_permission(self, request):
        return False

@admin.register(WorkflowStepExecution)
class WorkflowStepExecutionAdmin(admin.ModelAdmin):
    list_display = ('execution', 'step', 'started_at', 'completed_at', 'status', 'execution_time')
    list_filter = ('status', 'started_at', 'step__step_type')
    readonly_fields = ('started_at', 'completed_at', 'input_data', 'output_data')
    
    def has_add_permission(self, request):
        return False