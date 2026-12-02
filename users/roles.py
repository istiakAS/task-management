from django.contrib.auth.models import Group, Permission
from django.db.utils import OperationalError, ProgrammingError


ROLE_DEFINITIONS = [
    {
        'name': 'Admin',
        'badge': 'System Governance',
        'accent': 'from-sky-500 to-indigo-500',
        'summary': 'Full platform control over users, roles, permissions, and workspace operations.',
        'capabilities': [
            'Manage user roles, groups, and granular permissions',
            'Full access across all projects, tasks, and sprints',
            'Audit system activity and resolve team bottlenecks',
            'Configure organization-wide governance & security',
        ],
        'permissions': [
            ('tasks', 'add_project'),
            ('tasks', 'change_project'),
            ('tasks', 'delete_project'),
            ('tasks', 'view_project'),
            ('tasks', 'add_task'),
            ('tasks', 'change_task'),
            ('tasks', 'delete_task'),
            ('tasks', 'view_task'),
            ('tasks', 'add_taskdetails'),
            ('tasks', 'change_taskdetails'),
            ('tasks', 'delete_taskdetails'),
            ('tasks', 'view_taskdetails'),
            ('auth', 'add_group'),
            ('auth', 'change_group'),
            ('auth', 'delete_group'),
            ('auth', 'view_group'),
        ],
    },
    {
        'name': 'Manager',
        'badge': 'Delivery & Strategy',
        'accent': 'from-cyan-500 to-blue-600',
        'summary': 'Orchestrate projects, allocate workloads, and track deadlines across teams.',
        'capabilities': [
            'Create, edit, and oversee projects and milestones',
            'Assign tasks, set priorities, and manage due dates',
            'Track overdue risks and cross-team completion velocity',
            'Generate delivery insights across active workloads',
        ],
        'permissions': [
            ('tasks', 'add_project'),
            ('tasks', 'change_project'),
            ('tasks', 'delete_project'),
            ('tasks', 'view_project'),
            ('tasks', 'add_task'),
            ('tasks', 'change_task'),
            ('tasks', 'delete_task'),
            ('tasks', 'view_task'),
            ('tasks', 'add_taskdetails'),
            ('tasks', 'change_taskdetails'),
            ('tasks', 'delete_taskdetails'),
            ('tasks', 'view_taskdetails'),
        ],
    },
    {
        'name': 'Team Lead',
        'badge': 'Sprint Execution',
        'accent': 'from-violet-500 to-purple-600',
        'summary': 'Coordinate sprints, review deliverables, and unblock engineering bottlenecks.',
        'capabilities': [
            'Plan sprints and balance daily team task loads',
            'Review task deliverables, notes, and uploaded assets',
            'Track overdue blockers and re-prioritize bottlenecks',
            'Update project milestones and task assignments',
        ],
        'permissions': [
            ('tasks', 'add_project'),
            ('tasks', 'change_project'),
            ('tasks', 'view_project'),
            ('tasks', 'add_task'),
            ('tasks', 'change_task'),
            ('tasks', 'view_task'),
            ('tasks', 'add_taskdetails'),
            ('tasks', 'change_taskdetails'),
            ('tasks', 'view_taskdetails'),
        ],
    },
    {
        'name': 'Employee',
        'badge': 'Core Contributor',
        'accent': 'from-emerald-500 to-teal-500',
        'summary': 'Stay focused on assigned deliverables with clear daily priorities and status updates.',
        'capabilities': [
            'View and manage personally assigned tasks',
            'Update task progress across Pending, In Progress, and Done',
            'Access project briefs, notes, and attached assets',
            'Track daily due dates and personal completion metrics',
        ],
        'permissions': [
            ('tasks', 'view_project'),
            ('tasks', 'view_task'),
            ('tasks', 'view_taskdetails'),
        ],
    },
    {
        'name': 'Client / Observer',
        'badge': 'Stakeholder View',
        'accent': 'from-amber-500 to-pink-500',
        'summary': 'Read-only visibility into project milestones, delivery progress, and task outcomes.',
        'capabilities': [
            'Read-only milestone and project progress tracking',
            'Monitor task status breakdowns without altering data',
            'Review task descriptions, notes, and shared assets',
            'Stay aligned on target due dates and sprint health',
        ],
        'permissions': [
            ('tasks', 'view_project'),
            ('tasks', 'view_task'),
            ('tasks', 'view_taskdetails'),
        ],
    },
]


def sync_roles_and_permissions(sender=None, **kwargs):
    """Ensure all defined roles exist as Django Groups with synced permissions."""
    try:
        for role_def in ROLE_DEFINITIONS:
            group, _ = Group.objects.get_or_create(name=role_def['name'])
            perms = []
            for app_label, codename in role_def['permissions']:
                perm = Permission.objects.filter(
                    content_type__app_label=app_label,
                    codename=codename,
                ).first()
                if perm:
                    perms.append(perm)
            group.permissions.set(perms)
    except (OperationalError, ProgrammingError):
        # Database tables may not exist yet before initial migrations run.
        pass
