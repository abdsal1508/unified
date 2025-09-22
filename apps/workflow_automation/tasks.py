from celery import shared_task
from django.utils import timezone
from django.core.mail import send_mail
from django.conf import settings
import json
import time
import importlib
from .models import WorkflowTemplate, WorkflowExecution, WorkflowStepExecution
from .processors import PROCESSOR_REGISTRY

@shared_task(bind=True)
def execute_workflow(self, workflow_id):
    """Execute a complete workflow"""
    try:
        workflow = WorkflowTemplate.objects.get(id=workflow_id)
    except WorkflowTemplate.DoesNotExist:
        return {'error': f'Workflow {workflow_id} not found'}
    
    # Update workflow status
    workflow.last_run = timezone.now()
    workflow.last_status = 'running'
    workflow.save()
    
    # Create execution record
    execution = WorkflowExecution.objects.create(
        workflow=workflow,
        status='running'
    )
    
    try:
        # Execute all steps in order
        execution_data = {}
        steps = workflow.steps.filter(is_active=True).order_by('order')
        
        for step in steps:
            step_result = execute_workflow_step(execution.id, step.id, execution_data)
            
            if step_result.get('error'):
                # Step failed, mark execution as failed
                execution.status = 'failed'
                execution.error_message = step_result['error']
                execution.completed_at = timezone.now()
                execution.save()
                
                workflow.last_status = 'failed'
                workflow.save()
                
                return {
                    'workflow_id': workflow_id,
                    'status': 'failed',
                    'error': step_result['error'],
                    'failed_step': step.name
                }
            
            # Store step output for next steps
            if step.output_alias:
                execution_data[step.output_alias] = step_result.get('data', [])
        
        # Mark execution as successful
        execution.status = 'success'
        execution.completed_at = timezone.now()
        execution.execution_data = execution_data
        execution.save()
        
        workflow.last_status = 'success'
        workflow.save()
        
        # Send email notification if configured
        if workflow.email_recipients:
            send_workflow_notification(workflow, execution_data)
        
        return {
            'workflow_id': workflow_id,
            'status': 'success',
            'execution_id': execution.id,
            'steps_executed': steps.count(),
            'total_records': sum(len(data) if isinstance(data, list) else 0 for data in execution_data.values())
        }
        
    except Exception as e:
        # Unexpected error
        execution.status = 'failed'
        execution.error_message = str(e)
        execution.completed_at = timezone.now()
        execution.save()
        
        workflow.last_status = 'failed'
        workflow.save()
        
        return {
            'workflow_id': workflow_id,
            'status': 'failed',
            'error': str(e)
        }

def execute_workflow_step(execution_id, step_id, execution_data):
    """Execute a single workflow step"""
    from .models import WorkflowStep
    
    try:
        execution = WorkflowExecution.objects.get(id=execution_id)
        step = WorkflowStep.objects.get(id=step_id)
    except (WorkflowExecution.DoesNotExist, WorkflowStep.DoesNotExist) as e:
        return {'error': f'Execution or step not found: {e}'}
    
    # Create step execution record
    step_execution = WorkflowStepExecution.objects.create(
        execution=execution,
        step=step,
        status='running',
        input_data=execution_data
    )
    
    start_time = time.time()
    
    try:
        if step.step_type == 'query':
            result = execute_query_step(step, execution_data)
        elif step.step_type == 'processor':
            result = execute_processor_step(step, execution_data)
        else:
            raise ValueError(f'Unknown step type: {step.step_type}')
        
        execution_time = time.time() - start_time
        
        # Update step execution record
        step_execution.status = 'success'
        step_execution.output_data = result
        step_execution.execution_time = execution_time
        step_execution.completed_at = timezone.now()
        step_execution.save()
        
        return result
        
    except Exception as e:
        execution_time = time.time() - start_time
        
        # Update step execution record
        step_execution.status = 'failed'
        step_execution.error_message = str(e)
        step_execution.execution_time = execution_time
        step_execution.completed_at = timezone.now()
        step_execution.save()
        
        return {'error': str(e)}

def execute_query_step(step, execution_data):
    """Execute a database query step"""
    from apps.query.views import query_builder_api
    from django.test import RequestFactory
    import json
    
    query_config = step.query_config
    if not query_config:
        return {'error': 'No query configuration found'}
    
    # Apply input mapping if configured
    if step.input_mapping and execution_data:
        query_config = apply_input_mapping(query_config, step.input_mapping, execution_data)
    
    # Execute query using the query builder API
    factory = RequestFactory()
    request = factory.post('/query/api/query/', 
                         data=json.dumps(query_config),
                         content_type='application/json')
    
    response = query_builder_api(request)
    
    if response.status_code == 200:
        response_data = json.loads(response.content)
        return {'data': response_data.get('data', [])}
    else:
        error_data = json.loads(response.content)
        return {'error': error_data.get('error', 'Query execution failed')}

def execute_processor_step(step, execution_data):
    """Execute a business logic processor step"""
    if not step.processor:
        return {'error': 'No processor configured'}
    
    processor_key = step.processor.function_path.split('.')[-1]  # Get function name
    
    if processor_key not in PROCESSOR_REGISTRY:
        return {'error': f'Processor {processor_key} not found in registry'}
    
    processor_func = PROCESSOR_REGISTRY[processor_key]['function']
    
    # Get input data based on input mapping
    input_data = []
    if step.input_mapping and execution_data:
        input_source = step.input_mapping.get('source')
        if input_source and input_source in execution_data:
            input_data = execution_data[input_source]
    elif execution_data:
        # If no specific mapping, use the last step's data
        last_key = list(execution_data.keys())[-1] if execution_data else None
        if last_key:
            input_data = execution_data[last_key]
    
    # Execute processor
    try:
        result = processor_func(input_data, **step.processor_params)
        return {'data': result}
    except Exception as e:
        return {'error': f'Processor execution failed: {str(e)}'}

def apply_input_mapping(query_config, input_mapping, execution_data):
    """Apply input mapping to query configuration"""
    # This is a simplified version - you can extend this based on your needs
    mapped_config = query_config.copy()
    
    # Example: Replace placeholders in WHERE conditions
    if 'where' in mapped_config and 'source' in input_mapping:
        source_data = execution_data.get(input_mapping['source'], [])
        if source_data and 'field_mapping' in input_mapping:
            # Apply field mappings to WHERE conditions
            # This is where you'd implement more sophisticated mapping logic
            pass
    
    return mapped_config

def send_workflow_notification(workflow, execution_data):
    """Send email notification about workflow completion"""
    try:
        recipients = [email.strip() for email in workflow.email_recipients.split(',')]
        
        # Create email content
        subject = workflow.email_subject or f'Workflow "{workflow.name}" completed'
        
        body = f"""
        Workflow: {workflow.name}
        Completed at: {timezone.now()}
        
        Summary:
        """
        
        for alias, data in execution_data.items():
            if isinstance(data, list):
                body += f"- {alias}: {len(data)} records\n"
            else:
                body += f"- {alias}: {type(data).__name__}\n"
        
        send_mail(
            subject,
            body,
            settings.DEFAULT_FROM_EMAIL,
            recipients,
            fail_silently=False,
        )
        
    except Exception as e:
        print(f"Failed to send workflow notification: {e}")

@shared_task
def run_scheduled_workflows():
    """Check for workflows that need to be executed based on cron schedule"""
    from croniter import croniter
    from datetime import datetime
    
    now = timezone.now()
    workflows = WorkflowTemplate.objects.filter(is_active=True).exclude(cron_expression='')
    
    for workflow in workflows:
        if not workflow.cron_expression or not croniter.is_valid(workflow.cron_expression):
            continue
        
        # Check if workflow should run
        base_time = workflow.last_run or workflow.created_at
        itr = croniter(workflow.cron_expression, base_time)
        next_run_datetime = itr.get_next(datetime)
        
        if next_run_datetime <= now:
            print(f"Scheduling workflow for execution: {workflow.name} (ID: {workflow.id})")
            execute_workflow.delay(workflow.id)