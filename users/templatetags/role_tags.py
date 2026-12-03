from django import template
from users.roles import (
    has_role as role_has_role,
    is_admin,
    is_manager,
    is_team_lead,
    is_employee,
    is_observer,
    can_manage_roles,
    can_manage_projects,
    can_delete_projects,
    can_manage_tasks,
    can_delete_tasks,
    get_primary_role,
)

register = template.Library()


@register.filter(name='has_role')
def has_role_filter(user, role_name):
    return role_has_role(user, role_name)


@register.filter(name='is_admin_user')
def is_admin_user(user):
    return is_admin(user)


@register.filter(name='is_manager_user')
def is_manager_user(user):
    return is_manager(user)


@register.filter(name='is_team_lead_user')
def is_team_lead_user(user):
    return is_team_lead(user)


@register.filter(name='is_employee_user')
def is_employee_user(user):
    return is_employee(user)


@register.filter(name='is_observer_user')
def is_observer_user(user):
    return is_observer(user)


@register.filter(name='can_manage_roles_user')
def can_manage_roles_user(user):
    return can_manage_roles(user)


@register.filter(name='can_manage_projects_user')
def can_manage_projects_user(user):
    return can_manage_projects(user)


@register.filter(name='can_delete_projects_user')
def can_delete_projects_user(user):
    return can_delete_projects(user)


@register.filter(name='can_manage_tasks_user')
def can_manage_tasks_user(user):
    return can_manage_tasks(user)


@register.filter(name='can_delete_tasks_user')
def can_delete_tasks_user(user):
    return can_delete_tasks(user)


@register.filter(name='primary_role')
def primary_role_filter(user):
    return get_primary_role(user)
