from django.contrib.auth.models import Group, Permission
from django.db.utils import OperationalError, ProgrammingError


ROLE_ADMIN = 'Admin'
ROLE_MANAGER = 'Manager'
ROLE_TEAM_LEAD = 'Team Lead'
ROLE_EMPLOYEE = 'Employee'
ROLE_OBSERVER = 'Client / Observer'

OBSERVER_GROUP_NAMES = (ROLE_OBSERVER, 'Observer/Client', 'Observer', 'Client')

ROLE_DEFINITIONS = [
    {
        'name': ROLE_ADMIN,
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
            ('tasks', 'add_taskcomment'),
            ('tasks', 'view_taskcomment'),
            ('auth', 'add_group'),
            ('auth', 'change_group'),
            ('auth', 'delete_group'),
            ('auth', 'view_group'),
        ],
    },
    {
        'name': ROLE_MANAGER,
        'badge': 'Delivery & Strategy',
        'accent': 'from-cyan-500 to-blue-600',
        'summary': 'Orchestrate projects, allocate workloads, and track deadlines across managed teams.',
        'capabilities': [
            'Create, edit, and delete managed projects and milestones',
            'Create and assign tasks to Team Leads and Employees',
            'Track overdue risks and progress across managed projects',
            'Review team deliverables without modifying global user roles',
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
            ('tasks', 'add_taskcomment'),
            ('tasks', 'view_taskcomment'),
        ],
    },
    {
        'name': ROLE_TEAM_LEAD,
        'badge': 'Sprint Execution',
        'accent': 'from-violet-500 to-purple-600',
        'summary': 'Coordinate sprints within assigned projects, review submissions, and unblock teams.',
        'capabilities': [
            'View assigned projects and balance daily sprint loads',
            'Create, edit, and assign tasks within assigned projects',
            'Review task submissions, comments, and uploaded assets',
            'Track bottlenecks without deleting projects or managing roles',
        ],
        'permissions': [
            ('tasks', 'view_project'),
            ('tasks', 'add_task'),
            ('tasks', 'change_task'),
            ('tasks', 'view_task'),
            ('tasks', 'add_taskdetails'),
            ('tasks', 'change_taskdetails'),
            ('tasks', 'view_taskdetails'),
            ('tasks', 'add_taskcomment'),
            ('tasks', 'view_taskcomment'),
        ],
    },
    {
        'name': ROLE_EMPLOYEE,
        'badge': 'Core Contributor',
        'accent': 'from-emerald-500 to-teal-500',
        'summary': 'Stay focused on assigned deliverables with status updates and task comments.',
        'capabilities': [
            'View only assigned projects and personally assigned tasks',
            'Update task status across Pending, In Progress, and Completed',
            'Add progress comments and inspect shared task assets',
            'Isolated from other employees’ private tasks and admin tools',
        ],
        'permissions': [
            ('tasks', 'view_project'),
            ('tasks', 'view_task'),
            ('tasks', 'view_taskdetails'),
            ('tasks', 'add_taskcomment'),
            ('tasks', 'view_taskcomment'),
        ],
    },
    {
        'name': ROLE_OBSERVER,
        'badge': 'Stakeholder View',
        'accent': 'from-amber-500 to-pink-500',
        'summary': 'Read-only visibility into assigned project milestones and overall delivery progress.',
        'capabilities': [
            'Read-only access to assigned project milestones & progress',
            'Monitor task status breakdowns without altering any data',
            'Review task descriptions, notes, and shared assets',
            'Zero create, edit, delete, or status-mutation privileges',
        ],
        'permissions': [
            ('tasks', 'view_project'),
            ('tasks', 'view_task'),
            ('tasks', 'view_taskdetails'),
            ('tasks', 'view_taskcomment'),
        ],
    },
]


def invalidate_user_role_cache(user):
    """Clear the per-request cached group set on a user instance."""
    if user is not None and hasattr(user, '_cached_group_names'):
        delattr(user, '_cached_group_names')


def get_user_group_names(user):
    """Return a cached set of group names for the user (at most 1 query per request)."""
    if not user or not user.is_authenticated:
        return set()
    cached = getattr(user, '_cached_group_names', None)
    if cached is not None:
        return cached
    prefetched = getattr(user, '_prefetched_objects_cache', {}).get('groups')
    if prefetched is not None:
        cached = {group.name for group in prefetched}
    elif hasattr(user, 'all_groups'):
        cached = {group.name for group in user.all_groups}
    else:
        cached = set(user.groups.values_list('name', flat=True))
    user._cached_group_names = cached
    return cached


def _user_groups(user):
    return get_user_group_names(user)


def has_role(user, role_name):
    if not user or not user.is_authenticated:
        return False
    if role_name == ROLE_ADMIN and user.is_superuser:
        return True
    if role_name in OBSERVER_GROUP_NAMES:
        return bool(_user_groups(user) & set(OBSERVER_GROUP_NAMES))
    return role_name in _user_groups(user)


def is_admin(user):
    return has_role(user, ROLE_ADMIN)


def is_manager(user):
    return has_role(user, ROLE_MANAGER)


def is_team_lead(user):
    return has_role(user, ROLE_TEAM_LEAD)


def is_employee(user):
    return has_role(user, ROLE_EMPLOYEE)


def is_observer(user):
    return has_role(user, ROLE_OBSERVER)


def can_manage_roles(user):
    return is_admin(user)


def can_manage_projects(user):
    return is_admin(user) or is_manager(user)


def can_delete_projects(user):
    return is_admin(user) or is_manager(user)


def can_manage_tasks(user):
    return is_admin(user) or is_manager(user) or is_team_lead(user)


def can_delete_tasks(user):
    return is_admin(user) or is_manager(user)


def get_primary_role(user):
    if not user or not user.is_authenticated:
        return 'Guest'
    for role_name in (ROLE_ADMIN, ROLE_MANAGER, ROLE_TEAM_LEAD, ROLE_EMPLOYEE, ROLE_OBSERVER):
        if has_role(user, role_name):
            return role_name
    groups = sorted(_user_groups(user))
    return groups[0] if groups else 'No Role'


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
