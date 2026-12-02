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
        live_stats = {
            'projects': Project.objects.count(),
            'tasks': Task.objects.count(),
            'completed': Task.objects.filter(status='COMPLETED').count(),
            'in_progress': Task.objects.filter(status='IN_PROGRESS').count(),
        }
    except (OperationalError, ProgrammingError):
        pass

    return render(request, 'home.html', {
        'roles': ROLE_DEFINITIONS,
        'live_stats': live_stats,
    })


def no_permissions(request):
    return render(request, 'no_permission.html')
