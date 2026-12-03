from django.db.models import Count, Q
from django.db.utils import OperationalError, ProgrammingError
from django.shortcuts import render
from tasks.models import Project, Task
from users.roles import ROLE_DEFINITIONS


def home(request):
    live_stats = {
        'projects': 0,
        'tasks': 0,
        'completed': 0,
        'in_progress': 0,
    }
    try:
        task_stats = Task.objects.aggregate(
            tasks=Count('id'),
            completed=Count('id', filter=Q(status='COMPLETED')),
            in_progress=Count('id', filter=Q(status='IN_PROGRESS')),
        )
        live_stats = {
            'projects': Project.objects.count(),
            'tasks': task_stats['tasks'],
            'completed': task_stats['completed'],
            'in_progress': task_stats['in_progress'],
        }
    except (OperationalError, ProgrammingError):
        pass

    return render(request, 'home.html', {
        'roles': ROLE_DEFINITIONS,
        'live_stats': live_stats,
    })


def no_permissions(request):
    return render(request, 'no_permission.html')
