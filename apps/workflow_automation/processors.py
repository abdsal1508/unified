"""
Built-in business logic processors
Developers can add custom processors here
"""
import pandas as pd
from decimal import Decimal
from datetime import datetime, timedelta

def calculate_totals(data, **params):
    """
    Calculate totals and aggregations on data
    
    Expected params:
    - group_by: list of columns to group by
    - sum_columns: list of columns to sum
    - avg_columns: list of columns to average
    """
    if not data:
        return []
    
    df = pd.DataFrame(data)
    group_by = params.get('group_by', [])
    sum_columns = params.get('sum_columns', [])
    avg_columns = params.get('avg_columns', [])
    
    if group_by:
        grouped = df.groupby(group_by)
        result = grouped.agg({
            **{col: 'sum' for col in sum_columns if col in df.columns},
            **{col: 'mean' for col in avg_columns if col in df.columns}
        }).reset_index()
    else:
        result = df.agg({
            **{col: 'sum' for col in sum_columns if col in df.columns},
            **{col: 'mean' for col in avg_columns if col in df.columns}
        }).to_frame().T
    
    return result.to_dict('records')

def filter_data(data, **params):
    """
    Filter data based on conditions
    
    Expected params:
    - conditions: list of filter conditions
      [{"column": "amount", "operator": ">", "value": 100}]
    """
    if not data:
        return []
    
    df = pd.DataFrame(data)
    conditions = params.get('conditions', [])
    
    for condition in conditions:
        column = condition.get('column')
        operator = condition.get('operator')
        value = condition.get('value')
        
        if column not in df.columns:
            continue
            
        if operator == '>':
            df = df[df[column] > value]
        elif operator == '<':
            df = df[df[column] < value]
        elif operator == '>=':
            df = df[df[column] >= value]
        elif operator == '<=':
            df = df[df[column] <= value]
        elif operator == '==':
            df = df[df[column] == value]
        elif operator == '!=':
            df = df[df[column] != value]
        elif operator == 'contains':
            df = df[df[column].astype(str).str.contains(str(value), na=False)]
    
    return df.to_dict('records')

def transform_data(data, **params):
    """
    Transform data by adding calculated columns
    
    Expected params:
    - transformations: list of transformation rules
      [{"new_column": "total_with_tax", "formula": "amount * 1.18"}]
    """
    if not data:
        return []
    
    df = pd.DataFrame(data)
    transformations = params.get('transformations', [])
    
    for transform in transformations:
        new_column = transform.get('new_column')
        formula = transform.get('formula')
        
        if new_column and formula:
            try:
                # Simple formula evaluation (be careful with security in production)
                df[new_column] = df.eval(formula)
            except Exception as e:
                print(f"Error in transformation {new_column}: {e}")
                continue
    
    return df.to_dict('records')

def send_email_notification(data, **params):
    """
    Send email notification with data
    
    Expected params:
    - recipients: list of email addresses
    - subject: email subject
    - template: email template name
    """
    from django.core.mail import send_mail
    from django.conf import settings
    
    recipients = params.get('recipients', [])
    subject = params.get('subject', 'Workflow Notification')
    
    if not recipients:
        return data
    
    # Create email body with data summary
    body = f"Workflow completed successfully.\n\nData summary:\n"
    body += f"Total records: {len(data)}\n"
    
    if data:
        body += f"Sample data:\n{str(data[:5])}\n"
    
    try:
        send_mail(
            subject,
            body,
            settings.DEFAULT_FROM_EMAIL,
            recipients,
            fail_silently=False,
        )
    except Exception as e:
        print(f"Error sending email: {e}")
    
    return data

def export_to_csv(data, **params):
    """
    Export data to CSV file
    
    Expected params:
    - filename: output filename
    - path: output directory path
    """
    import os
    from django.conf import settings
    
    if not data:
        return []
    
    filename = params.get('filename', f'export_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv')
    path = params.get('path', os.path.join(settings.MEDIA_ROOT, 'exports'))
    
    # Ensure directory exists
    os.makedirs(path, exist_ok=True)
    
    full_path = os.path.join(path, filename)
    
    df = pd.DataFrame(data)
    df.to_csv(full_path, index=False)
    
    return data

# Registry of available processors
PROCESSOR_REGISTRY = {
    'calculate_totals': {
        'function': calculate_totals,
        'description': 'Calculate totals and aggregations on data',
        'params': {
            'group_by': 'List of columns to group by',
            'sum_columns': 'List of columns to sum',
            'avg_columns': 'List of columns to average'
        }
    },
    'filter_data': {
        'function': filter_data,
        'description': 'Filter data based on conditions',
        'params': {
            'conditions': 'List of filter conditions'
        }
    },
    'transform_data': {
        'function': transform_data,
        'description': 'Transform data by adding calculated columns',
        'params': {
            'transformations': 'List of transformation rules'
        }
    },
    'send_email_notification': {
        'function': send_email_notification,
        'description': 'Send email notification with data',
        'params': {
            'recipients': 'List of email addresses',
            'subject': 'Email subject'
        }
    },
    'export_to_csv': {
        'function': export_to_csv,
        'description': 'Export data to CSV file',
        'params': {
            'filename': 'Output filename',
            'path': 'Output directory path'
        }
    }
}