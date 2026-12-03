import json
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.db import transaction
from django.db.models import Count, Q
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.views import View
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.views.generic.base import ContextMixin
from django.views.generic import ListView, DetailView, UpdateView, DeleteView, CreateView
from django.urls import reverse_lazy

from tasks.forms import (
    TaskModelForm,
    TaskDetailModelForm,
    TaskCommentForm,
    ProjectModelForm,
)
from tasks.models import Task, Project, SubTask, TaskActivityLog, format_duration
from tasks.services import get_team_workload_summary, log_task_activity
from users.roles import (
    is_admin,
    is_manager,
    is_team_lead,
    is_employee,
    is_observer,
    can_manage_projects,
    can_delete_projects,
    can_manage_tasks,
    can_delete_tasks,
)


def can_view_workspace(user):
    return (
        can_manage_tasks(user)
        or is_employee(user)
        or is_observer(user)
    )


def _get_accessible_projects(user):
    if not user or not user.is_authenticated:
        return Project.objects.none()
    if is_admin(user):
        return Project.objects.all()
    if is_manager(user):
        return Project.objects.filter(
            Q(manager=user) | Q(members=user) | Q(manager__isnull=True)
        ).distinct()
    if is_team_lead(user) or is_employee(user):
        return Project.objects.filter(
            Q(members=user) | Q(task__assigned_to=user)
        ).distinct()
    if is_observer(user):
        return Project.objects.filter(members=user).distinct()
    if user.has_perm('tasks.view_project'):
        return Project.objects.all()
    return Project.objects.none()


def _get_accessible_tasks(user):
    if not user or not user.is_authenticated:
        return Task.objects.none()
    if is_admin(user):
        return Task.objects.all()
    if is_manager(user):
        return Task.objects.filter(project__in=_get_accessible_projects(user)).distinct()
    if is_team_lead(user):
        return Task.objects.filter(
            Q(project__in=_get_accessible_projects(user)) | Q(assigned_to=user)
        ).distinct()
    if is_employee(user):
        return Task.objects.filter(assigned_to=user).distinct()
    if is_observer(user):
        return Task.objects.filter(project__members=user).distinct()
    return Task.objects.none()


class AuthenticatedRoleMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Require authentication and return 403 Forbidden page for unauthorized users."""

    permission_denied_message = "You do not have permission to access this resource."

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return super().handle_no_permission()
        return render(
            self.request,
            'no_permission.html',
            {'denied_reason': self.permission_denied_message},
            status=403,
        )


def _get_task_counts(queryset):
    today = timezone.localdate()
    return queryset.aggregate(
        total=Count('id', distinct=True),
        completed=Count('id', filter=Q(status='COMPLETED'), distinct=True),
        in_progress=Count('id', filter=Q(status='IN_PROGRESS'), distinct=True),
        pending=Count('id', filter=Q(status='PENDING'), distinct=True),
        overdue=Count('id', filter=Q(due_date__lt=today) & ~Q(status='COMPLETED'), distinct=True),
    )


def _get_status_breakdown(counts):
    total = counts.get('total') or 0
    if total == 0:
        return {
            'completed_pct': 0,
            'in_progress_pct': 0,
            'pending_pct': 0,
            'overdue_pct': 0,
        }
    return {
        'completed_pct': round((counts['completed'] / total) * 100),
        'in_progress_pct': round((counts['in_progress'] / total) * 100),
        'pending_pct': round((counts['pending'] / total) * 100),
        'overdue_pct': round((counts['overdue'] / total) * 100),
    }


def _filter_tasks_by_type(queryset, task_type):
    if task_type == 'overdue':
        return queryset.filter(due_date__lt=timezone.localdate()).exclude(status='COMPLETED')
    status_map = {
        'completed': 'COMPLETED',
        'in_progress': 'IN_PROGRESS',
        'pending': 'PENDING',
    }
    status = status_map.get(task_type)
    if status:
        return queryset.filter(status=status)
    return queryset


def _get_project_progress(project_queryset=None, task_filter_q=None):
    if project_queryset is None:
        project_queryset = Project.objects.all()
    today = timezone.localdate()
    base_filter = task_filter_q or Q()
    projects = project_queryset.annotate(
        total_tasks=Count('task', filter=base_filter, distinct=True),
        completed_tasks=Count('task', filter=base_filter & Q(task__status='COMPLETED'), distinct=True),
        overdue_tasks=Count(
            'task',
            filter=base_filter & Q(task__due_date__lt=today) & ~Q(task__status='COMPLETED'),
            distinct=True,
        ),
    ).order_by('start_date', 'name')

    for project in projects:
        project.progress_pct = (
            round((project.completed_tasks / project.total_tasks) * 100)
            if project.total_tasks
            else 0
        )
    return projects


def _build_bento_context(request, task_queryset, project_queryset=None, task_filter_q=None, loaded_tasks=None):
    counts = _get_task_counts(task_queryset)
    active_filter = request.GET.get('type', 'all')
    recent_activity = list(
        TaskActivityLog.objects.filter(task__in=task_queryset)
        .select_related('task', 'task__project', 'actor')
        .order_by('-timestamp', '-id')[:6]
    )
    return {
        'counts': counts,
        'breakdown': _get_status_breakdown(counts),
        'project_progress': _get_project_progress(project_queryset, task_filter_q)[:5],
        'recent_activity': recent_activity,
        'active_filter': active_filter,
        'today': timezone.localdate(),
    }


@login_required
def manager_dashboard(request):
    if not can_manage_tasks(request.user):
        return render(
            request,
            'no_permission.html',
            {'denied_reason': 'Only Admins, Managers, and Team Leads can access the Operations Dashboard.'},
            status=403,
        )
    task_type = request.GET.get('type', 'all')
    raw_query = _get_accessible_tasks(request.user)
    tasks = (
        _filter_tasks_by_type(raw_query, task_type)
        .select_related('details', 'project')
        .prefetch_related('assigned_to')
        .order_by('due_date', '-update_at')
    )
    context = {"tasks": tasks}
    context.update(
        _build_bento_context(
            request,
            raw_query,
            project_queryset=_get_accessible_projects(request.user),
            loaded_tasks=tasks,
        )
    )
    return render(request, "dashboard/manager-dashboard.html", context)


class ManagerDashboardView(AuthenticatedRoleMixin, ListView):
    model = Task
    template_name = "dashboard/manager-dashboard.html"
    context_object_name = "tasks"
    permission_denied_message = "Only Admins, Managers, and Team Leads can access the Operations Dashboard."

    def test_func(self):
        return can_manage_tasks(self.request.user)

    def _base_queryset(self):
        return _get_accessible_tasks(self.request.user)

    def get_queryset(self):
        task_type = self.request.GET.get('type', 'all')
        return (
            _filter_tasks_by_type(self._base_queryset(), task_type)
            .select_related('details', 'project')
            .prefetch_related('assigned_to', 'subtasks')
            .order_by('due_date', '-update_at')
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        base_qs = self._base_queryset()
        projects_qs = _get_accessible_projects(user)
        context.update(
            _build_bento_context(
                self.request,
                base_qs,
                project_queryset=projects_qs,
                loaded_tasks=context.get('tasks'),
            )
        )
        context['team_workload'] = get_team_workload_summary(today=context['today'])
        context['can_create_task'] = can_manage_tasks(user)
        context['can_create_project'] = can_manage_projects(user)
        context['can_delete_task'] = can_delete_tasks(user)
        context['role_label'] = (
            'Admin' if is_admin(user)
            else 'Manager' if is_manager(user)
            else 'Team Lead'
        )
        return context


@login_required
def employee_dashboard(request):
    if not is_employee(request.user):
        return render(request, 'no_permission.html', status=403)
    return redirect('user-dashboard')


class EmployeeDashboardView(AuthenticatedRoleMixin, ListView):
    model = Task
    template_name = "dashboard/user-dashboard.html"
    context_object_name = "tasks"
    permission_denied_message = "This workspace is restricted to Employees."

    def test_func(self):
        return is_employee(self.request.user)

    def _base_queryset(self):
        return Task.objects.filter(assigned_to=self.request.user)

    def get_queryset(self):
        task_type = self.request.GET.get('type', 'all')
        return (
            _filter_tasks_by_type(self._base_queryset(), task_type)
            .select_related('details', 'project')
            .prefetch_related('assigned_to', 'subtasks')
            .order_by('due_date', '-update_at')
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        base_qs = self._base_queryset()
        user_projects = _get_accessible_projects(self.request.user)
        context.update(
            _build_bento_context(
                self.request,
                base_qs,
                project_queryset=user_projects,
                task_filter_q=Q(task__assigned_to=self.request.user),
                loaded_tasks=context.get('tasks'),
            )
        )
        context['todays_tasks'] = (
            base_qs.filter(due_date=context['today'])
            .select_related('details')
            .order_by('due_date', '-update_at')
        )
        return context


class ObserverDashboardView(AuthenticatedRoleMixin, ListView):
    model = Task
    template_name = "dashboard/observer-dashboard.html"
    context_object_name = "tasks"
    permission_denied_message = "You do not have permission to access the Observer Milestone Dashboard."

    def test_func(self):
        user = self.request.user
        return is_observer(user) or is_admin(user) or is_manager(user)

    def _base_queryset(self):
        return _get_accessible_tasks(self.request.user)

    def get_queryset(self):
        task_type = self.request.GET.get('type', 'all')
        return (
            _filter_tasks_by_type(self._base_queryset(), task_type)
            .select_related('details', 'project')
            .order_by('due_date', '-update_at')
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        base_qs = self._base_queryset()
        context.update(
            _build_bento_context(
                self.request,
                base_qs,
                project_queryset=_get_accessible_projects(self.request.user),
                loaded_tasks=context.get('tasks'),
            )
        )
        return context


@login_required
@permission_required("tasks.add_task", login_url="no_permissions")
def create_task(request):
    return redirect('create-task')


class CreateTask(ContextMixin, AuthenticatedRoleMixin, View):
    """Create a new task and its associated details."""
    template_name = "task_form.html"
    permission_denied_message = "Only Admins, Managers, and Team Leads can create tasks."

    def test_func(self):
        return can_manage_tasks(self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['task_form'] = kwargs.get('task_form', TaskModelForm(user=self.request.user))
        context['task_detail_form'] = kwargs.get('task_detail_form', TaskDetailModelForm())
        return context

    def get(self, request, *args, **kwargs):
        context = self.get_context_data()
        return render(request, self.template_name, context)

    def post(self, request, *args, **kwargs):
        task_form = TaskModelForm(request.POST, user=request.user)
        task_detail_form = TaskDetailModelForm(request.POST, request.FILES)

        if task_form.is_valid() and task_detail_form.is_valid():
            task = task_form.save()
            task_detail = task_detail_form.save(commit=False)
            task_detail.task = task
            task_detail.save()

            assignee_names = ", ".join(u.username for u in task.assigned_to.all()) or "Unassigned"
            log_task_activity(
                task,
                request.user,
                TaskActivityLog.ACTION_CREATED,
                f"Created task '{task.title}' (Due: {task.due_date}, Assignees: {assignee_names}).",
            )

            messages.success(request, "Task created successfully!")
            context = self.get_context_data()
            return render(request, self.template_name, context)

        context = self.get_context_data(task_form=task_form, task_detail_form=task_detail_form)
        return render(request, self.template_name, context)


@login_required
@permission_required("tasks.change_task", login_url="no_permissions")
def update_task(request, id):
    return redirect('update-task', id=id)


class UpdateTask(AuthenticatedRoleMixin, UpdateView):
    model = Task
    form_class = TaskModelForm
    template_name = 'task_form.html'
    context_object_name = 'task'
    pk_url_kwarg = 'id'
    permission_denied_message = "You do not have permission to edit this task."

    def test_func(self):
        user = self.request.user
        if not can_manage_tasks(user):
            return False
        task = self.get_object()
        return _get_accessible_tasks(user).filter(pk=task.pk).exists()

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['task_form'] = kwargs.get('task_form') or self.get_form()

        if 'task_detail_form' in kwargs:
            context['task_detail_form'] = kwargs['task_detail_form']
        elif hasattr(self.object, 'details') and self.object.details:
            context['task_detail_form'] = TaskDetailModelForm(instance=self.object.details)
        else:
            context['task_detail_form'] = TaskDetailModelForm()
        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        old_due_date = self.object.due_date
        old_status = self.object.status
        old_title = self.object.title
        old_project_id = self.object.project_id
        old_assignee_ids = set(self.object.assigned_to.values_list('id', flat=True))

        task_form = TaskModelForm(request.POST, instance=self.object, user=request.user)
        task_detail_form = TaskDetailModelForm(
            request.POST,
            request.FILES,
            instance=getattr(self.object, 'details', None),
        )

        if task_form.is_valid() and task_detail_form.is_valid():
            task = task_form.save()
            task_detail = task_detail_form.save(commit=False)
            task_detail.task = task
            task_detail.save()

            new_assignees = list(task.assigned_to.all())
            new_assignee_ids = {u.id for u in new_assignees}
            logged_specific = False
            if old_due_date != task.due_date:
                log_task_activity(
                    task,
                    request.user,
                    TaskActivityLog.ACTION_DEADLINE_UPDATED,
                    f"Deadline updated from {old_due_date} to {task.due_date}.",
                )
                logged_specific = True
            if old_status != task.status:
                log_task_activity(
                    task,
                    request.user,
                    TaskActivityLog.ACTION_STATUS_CHANGED,
                    f"Status changed from {old_status} to {task.status}.",
                )
                logged_specific = True
            if old_assignee_ids != new_assignee_ids:
                assignee_names = ", ".join(u.username for u in new_assignees) or "Unassigned"
                log_task_activity(
                    task,
                    request.user,
                    TaskActivityLog.ACTION_ASSIGNEES_CHANGED,
                    f"Assignees updated to: {assignee_names}.",
                )
                logged_specific = True
            if not logged_specific and (old_title != task.title or old_project_id != task.project_id or task_form.has_changed() or task_detail_form.has_changed()):
                log_task_activity(
                    task,
                    request.user,
                    TaskActivityLog.ACTION_UPDATED,
                    f"Updated details for '{task.title}'.",
                )

            messages.success(request, "Task updated successfully!")
            return redirect('update-task', self.object.id)

        context = self.get_context_data(object=self.object, task_form=task_form, task_detail_form=task_detail_form)
        return render(request, self.template_name, context)


@login_required
@permission_required("tasks.delete_task", login_url="no_permissions")
def delete_task(request, id):
    if not can_delete_tasks(request.user):
        return render(
            request,
            'no_permission.html',
            {'denied_reason': 'Only Admins and Managers can delete tasks.'},
            status=403,
        )
    if request.method == 'POST':
        task = get_object_or_404(_get_accessible_tasks(request.user), id=id)
        task.delete()
        messages.success(request, "Task deleted successfully!")
        return redirect('manager-dashboard')
    messages.error(request, "Something went wrong!")
    return redirect('manager-dashboard')


class DeleteTaskView(AuthenticatedRoleMixin, DeleteView):
    model = Task
    pk_url_kwarg = "id"
    success_url = reverse_lazy("manager-dashboard")
    permission_denied_message = "Only Admins and Managers can delete tasks."

    def test_func(self):
        user = self.request.user
        if not can_delete_tasks(user):
            return False
        task = self.get_object()
        return _get_accessible_tasks(user).filter(pk=task.pk).exists()

    def get_object(self, queryset=None):
        return get_object_or_404(Task, id=self.kwargs["id"])

    def form_valid(self, form):
        messages.success(self.request, "Task deleted successfully!")
        return super().form_valid(form)


@login_required
def view_task(request):
    return redirect('view-task')


class ViewProject(AuthenticatedRoleMixin, ListView):
    model = Project
    context_object_name = 'projects'
    template_name = 'show_task.html'
    permission_denied_message = "You do not have permission to view projects."

    def test_func(self):
        user = self.request.user
        return can_view_workspace(user) or user.has_perm('tasks.view_project')

    def get_queryset(self):
        user = self.request.user
        projects = _get_accessible_projects(user)
        if is_employee(user) and not (can_manage_tasks(user) or is_observer(user)):
            return projects.annotate(num_task=Count('task', filter=Q(task__assigned_to=user), distinct=True)).order_by('num_task')
        return projects.annotate(num_task=Count('task', distinct=True)).order_by('num_task')


class ProjectListView(AuthenticatedRoleMixin, ListView):
    model = Project
    context_object_name = 'projects'
    template_name = 'project_list.html'
    permission_denied_message = "You do not have permission to view projects."

    def test_func(self):
        user = self.request.user
        return can_view_workspace(user) or user.has_perm('tasks.view_project')

    def get_queryset(self):
        user = self.request.user
        projects = _get_accessible_projects(user)
        if is_employee(user) and not (can_manage_tasks(user) or is_observer(user)):
            return _get_project_progress(projects, task_filter_q=Q(task__assigned_to=user))
        return _get_project_progress(projects)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context['can_create_project'] = can_manage_projects(user)
        context['can_edit_project'] = can_manage_projects(user)
        context['can_delete_project'] = can_delete_projects(user)
        return context


class ProjectDetailView(AuthenticatedRoleMixin, DetailView):
    model = Project
    context_object_name = 'project'
    template_name = 'project_detail.html'
    pk_url_kwarg = 'id'
    permission_denied_message = "You do not have permission to view this project."

    def get_object(self, queryset=None):
        if not hasattr(self, '_cached_object'):
            self._cached_object = super().get_object(queryset=queryset)
        return self._cached_object

    def test_func(self):
        user = self.request.user
        if not (can_view_workspace(user) or user.has_perm('tasks.view_project')):
            return False
        project = self.get_object()
        return _get_accessible_projects(user).filter(pk=project.pk).exists()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        project_tasks = (
            self.object.task_set
            .select_related('details')
            .prefetch_related('assigned_to')
            .order_by('due_date')
        )
        if is_employee(user) and not (can_manage_tasks(user) or is_observer(user)):
            project_tasks = project_tasks.filter(assigned_to=user).distinct()

        counts = _get_task_counts(project_tasks)
        context['tasks'] = project_tasks
        context['counts'] = counts
        context['progress_pct'] = (
            round((counts['completed'] / counts['total']) * 100) if counts['total'] else 0
        )
        context['can_edit_project'] = can_manage_projects(user)
        context['can_delete_project'] = can_delete_projects(user)
        context['can_create_task'] = can_manage_tasks(user)
        return context


class CreateProjectView(AuthenticatedRoleMixin, CreateView):
    model = Project
    form_class = ProjectModelForm
    template_name = 'project_form.html'
    success_url = reverse_lazy('project-list')
    permission_denied_message = "Only Admins and Managers can create projects."

    def test_func(self):
        return can_manage_projects(self.request.user)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        if not form.instance.manager and not is_admin(self.request.user):
            form.instance.manager = self.request.user
        elif not form.instance.manager:
            form.instance.manager = self.request.user
        messages.success(self.request, "Project created successfully!")
        return super().form_valid(form)


class UpdateProjectView(AuthenticatedRoleMixin, UpdateView):
    model = Project
    form_class = ProjectModelForm
    template_name = 'project_form.html'
    context_object_name = 'project'
    pk_url_kwarg = 'id'
    success_url = reverse_lazy('project-list')
    permission_denied_message = "Only Admins and Managers can edit projects."

    def test_func(self):
        user = self.request.user
        if not can_manage_projects(user):
            return False
        project = self.get_object()
        return _get_accessible_projects(user).filter(pk=project.pk).exists()

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        messages.success(self.request, "Project updated successfully!")
        return super().form_valid(form)


class DeleteProjectView(AuthenticatedRoleMixin, DeleteView):
    model = Project
    template_name = 'project_confirm_delete.html'
    context_object_name = 'project'
    pk_url_kwarg = 'id'
    success_url = reverse_lazy('project-list')
    permission_denied_message = "Only Admins and Managers can delete projects."

    def test_func(self):
        user = self.request.user
        if not can_delete_projects(user):
            return False
        project = self.get_object()
        return _get_accessible_projects(user).filter(pk=project.pk).exists()

    def get_object(self, queryset=None):
        return get_object_or_404(Project, id=self.kwargs["id"])

    def form_valid(self, form):
        messages.success(self.request, "Project deleted successfully!")
        return super().form_valid(form)


@login_required
def task_details(request, task_id):
    return redirect('task-details', task_id=task_id)


class TaskDetail(AuthenticatedRoleMixin, DetailView):
    model = Task
    template_name = 'task_details.html'
    context_object_name = 'task'
    pk_url_kwarg = 'task_id'
    permission_denied_message = "You do not have permission to view this task."

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related('project', 'details')
            .prefetch_related('assigned_to__groups', 'subtasks')
        )

    def get_object(self, queryset=None):
        if not hasattr(self, '_cached_object'):
            self._cached_object = super().get_object(queryset=queryset)
        return self._cached_object

    def _is_task_accessible(self, user, task):
        if not hasattr(self, '_cached_accessible'):
            self._cached_accessible = _get_accessible_tasks(user).filter(pk=task.pk).exists()
        return self._cached_accessible

    def _can_mutate_status_or_comment(self, user, task):
        if is_observer(user) and not can_manage_tasks(user):
            return False
        if can_manage_tasks(user):
            return self._is_task_accessible(user, task)
        return any(emp.pk == user.pk for emp in task.assigned_to.all())

    def test_func(self):
        user = self.request.user
        task = self.get_object()
        return self._is_task_accessible(user, task)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        can_mutate = self._can_mutate_status_or_comment(user, self.object)
        is_accessible = self._is_task_accessible(user, self.object)
        context['status_choices'] = Task.STATUS_CHOICES
        context['can_change_status'] = can_mutate
        context['can_comment'] = can_mutate
        context['comment_form'] = kwargs.get('comment_form', TaskCommentForm())
        context['comments'] = self.object.comments.select_related('author').all()
        context['subtasks'] = list(self.object.subtasks.all())
        context['subtask_summary'] = self.object.subtask_summary
        context['activity_logs'] = self.object.activity_logs.select_related('actor')[:25]
        context['can_edit_task'] = can_manage_tasks(user) and is_accessible
        context['can_delete_task'] = can_delete_tasks(user) and is_accessible
        context['is_read_only_observer'] = is_observer(user) and not can_mutate
        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        if not self._can_mutate_status_or_comment(request.user, self.object):
            return render(
                request,
                'no_permission.html',
                {'denied_reason': 'Observers have read-only access and cannot update tasks or post comments.'},
                status=403,
            )

        if 'task_status' in request.POST:
            selected_status = request.POST.get('task_status')
            valid_statuses = {choice[0] for choice in Task.STATUS_CHOICES}
            old_status = self.object.status
            if selected_status in valid_statuses:
                self.object.status = selected_status
                self.object.save(update_fields=['status', 'update_at'])
                if old_status != selected_status:
                    log_task_activity(
                        self.object,
                        request.user,
                        TaskActivityLog.ACTION_STATUS_CHANGED,
                        f"Status changed from {old_status} to {selected_status}.",
                    )
                messages.success(request, "Task status updated successfully!")
            return redirect('task-details', self.object.id)

        if 'content' in request.POST:
            comment_form = TaskCommentForm(request.POST)
            if comment_form.is_valid():
                comment = comment_form.save(commit=False)
                comment.task = self.object
                comment.author = request.user
                comment.save()
                messages.success(request, "Comment added successfully!")
                return redirect('task-details', self.object.id)
            return render(request, self.template_name, self.get_context_data(comment_form=comment_form))

        return redirect('task-details', self.object.id)


@login_required
def dashboard(request):
    if is_admin(request.user):
        return redirect('admin-dashboard')

    elif is_manager(request.user) or is_team_lead(request.user):
        return redirect('manager-dashboard')

    elif is_employee(request.user):
        return redirect('user-dashboard')

    elif is_observer(request.user):
        return redirect('observer-dashboard')

    return render(
        request,
        'no_permission.html',
        {'denied_reason': 'No active dashboard role is assigned to your account.'},
        status=403,
    )


def _user_can_mutate_task(user, task):
    if not user or not user.is_authenticated:
        return False
    if is_observer(user) and not can_manage_tasks(user):
        return False
    if can_manage_tasks(user):
        return _get_accessible_tasks(user).filter(pk=task.pk).exists()
    return task.assigned_to.filter(pk=user.pk).exists()


@login_required
def toggle_task_timer(request, task_id):
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed.'}, status=405)

    with transaction.atomic():
        task = get_object_or_404(Task.objects.select_for_update(), pk=task_id)
        if not _user_can_mutate_task(request.user, task):
            return JsonResponse({'error': 'You do not have permission to log time on this task.'}, status=403)

        now = timezone.now()
        if task.timer_started_at is None:
            task.timer_started_at = now
            task.save(update_fields=['timer_started_at', 'update_at'])
            return JsonResponse({
                'status': 'running',
                'is_running': True,
                'task_id': task.id,
                'total_time_spent': task.total_time_spent,
                'timer_started_at': task.timer_started_at.isoformat(),
                'formatted_time': format_duration(task.total_time_spent),
            })

        elapsed = max(0, int((now - task.timer_started_at).total_seconds()))
        task.total_time_spent += elapsed
        task.timer_started_at = None
        task.save(update_fields=['total_time_spent', 'timer_started_at', 'update_at'])

        if elapsed > 0:
            log_task_activity(
                task,
                request.user,
                TaskActivityLog.ACTION_TIME_LOGGED,
                f"Logged {format_duration(elapsed)} of focus time (Total: {format_duration(task.total_time_spent)}).",
            )

        return JsonResponse({
            'status': 'paused',
            'is_running': False,
            'task_id': task.id,
            'elapsed_seconds': elapsed,
            'total_time_spent': task.total_time_spent,
            'timer_started_at': None,
            'formatted_time': format_duration(task.total_time_spent),
        })


@login_required
def add_subtask(request, task_id):
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed.'}, status=405)

    task = get_object_or_404(Task, pk=task_id)
    if not _user_can_mutate_task(request.user, task):
        return JsonResponse({'error': 'You do not have permission to add subtasks to this task.'}, status=403)

    title = request.POST.get('title', '').strip()
    if not title and request.body:
        try:
            payload = json.loads(request.body.decode('utf-8'))
            title = (payload.get('title') or '').strip()
        except (ValueError, UnicodeDecodeError):
            title = ''

    if not title:
        return JsonResponse({'error': 'Subtask title is required.'}, status=400)

    subtask = SubTask.objects.create(task=task, title=title[:200])
    log_task_activity(
        task,
        request.user,
        TaskActivityLog.ACTION_SUBTASK_ADDED,
        f"Added subtask '{subtask.title}'.",
    )
    summary = task.subtask_summary
    return JsonResponse({
        'id': subtask.id,
        'task_id': task.id,
        'title': subtask.title,
        'is_completed': subtask.is_completed,
        'toggle_url': reverse_lazy('toggle-subtask', kwargs={'subtask_id': subtask.id}),
        **summary,
    }, status=201)


@login_required
def toggle_subtask(request, subtask_id):
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed.'}, status=405)

    subtask = get_object_or_404(SubTask.objects.select_related('task'), pk=subtask_id)
    task = subtask.task
    if not _user_can_mutate_task(request.user, task):
        return JsonResponse({'error': 'You do not have permission to update this subtask.'}, status=403)

    subtask.is_completed = not subtask.is_completed
    subtask.save(update_fields=['is_completed'])

    action_type = (
        TaskActivityLog.ACTION_SUBTASK_COMPLETED
        if subtask.is_completed
        else TaskActivityLog.ACTION_SUBTASK_REOPENED
    )
    log_task_activity(
        task,
        request.user,
        action_type,
        f"{'Completed' if subtask.is_completed else 'Reopened'} subtask '{subtask.title}'.",
    )
    summary = task.subtask_summary
    return JsonResponse({
        'id': subtask.id,
        'task_id': task.id,
        'title': subtask.title,
        'is_completed': subtask.is_completed,
        **summary,
    })
