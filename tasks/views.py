from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse
from tasks.forms import TaskForm, TaskModelForm, TaskDetailModelForm, ProjectModelForm
from .models import Task, Project
from django.db.models import Count, Q
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test, login_required, permission_required
from users.views import is_admin
from django.views import View
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin, UserPassesTestMixin
from django.views.generic.base import ContextMixin
from django.views.generic import ListView, DetailView, UpdateView, TemplateView, DeleteView, CreateView
from django.urls import reverse_lazy


# Role helpers

def is_manager(user):
    return user.is_superuser or user.groups.filter(name='Manager').exists()


def is_team_lead(user):
    return user.groups.filter(name='Team Lead').exists()


def is_employee(user):
    return user.groups.filter(name='Employee').exists()


def is_observer(user):
    return user.groups.filter(name='Client / Observer').exists()


def can_manage_operations(user):
    return is_admin(user) or is_manager(user) or is_team_lead(user)


def can_delete_operations(user):
    return is_admin(user) or is_manager(user)


def can_view_workspace(user):
    return (
        can_manage_operations(user)
        or is_employee(user)
        or is_observer(user)
    )


class AuthenticatedRoleMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Require authentication and redirect unauthorized users to no_permissions."""

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return super().handle_no_permission()
        return redirect('no_permissions')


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


def _build_bento_context(request, task_queryset, project_queryset=None, task_filter_q=None):
    counts = _get_task_counts(task_queryset)
    return {
        'counts': counts,
        'breakdown': _get_status_breakdown(counts),
        'project_progress': _get_project_progress(project_queryset, task_filter_q)[:5],
        'recent_activity': task_queryset.order_by('-update_at')[:6],
        'active_filter': request.GET.get('type', 'all'),
        'today': timezone.localdate(),
    }


@user_passes_test(is_manager, login_url='no_permissions')
def manager_dashboard(request):
    type = request.GET.get('type', 'all')
    counts = _get_task_counts(Task.objects.all())
    base_query = Task.objects.select_related('details', 'project').prefetch_related('assigned_to')
    tasks = _filter_tasks_by_type(base_query, type)
    context = {
        "tasks": tasks,
        "counts": counts,
    }
    return render(request, "dashboard/manager-dashboard.html", context)


class ManagerDashboardView(AuthenticatedRoleMixin, ListView):
    model = Task
    template_name = "dashboard/manager-dashboard.html"
    context_object_name = "tasks"

    def test_func(self):
        return can_manage_operations(self.request.user)

    def _base_queryset(self):
        return (
            Task.objects
            .select_related('details', 'project')
            .prefetch_related('assigned_to')
        )

    def get_queryset(self):
        task_type = self.request.GET.get('type', 'all')
        return _filter_tasks_by_type(self._base_queryset(), task_type).order_by('due_date', '-update_at')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        base_qs = self._base_queryset()
        context.update(_build_bento_context(self.request, base_qs))
        context['can_create_task'] = True
        context['can_delete_task'] = can_delete_operations(self.request.user)
        context['role_label'] = (
            'Admin' if is_admin(self.request.user)
            else 'Manager' if is_manager(self.request.user)
            else 'Team Lead'
        )
        return context


@user_passes_test(is_employee)
def employee_dashboard(request):
    return render(request, "dashboard/user-dashboard.html")


class EmployeeDashboardView(AuthenticatedRoleMixin, ListView):
    model = Task
    template_name = "dashboard/user-dashboard.html"
    context_object_name = "tasks"

    def test_func(self):
        return is_employee(self.request.user)

    def _base_queryset(self):
        return (
            Task.objects
            .filter(assigned_to=self.request.user)
            .select_related('details', 'project')
            .prefetch_related('assigned_to')
            .distinct()
        )

    def get_queryset(self):
        task_type = self.request.GET.get('type', 'all')
        return _filter_tasks_by_type(self._base_queryset(), task_type).order_by('due_date', '-update_at')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        base_qs = self._base_queryset()
        user_projects = Project.objects.filter(task__assigned_to=self.request.user).distinct()
        context.update(
            _build_bento_context(
                self.request,
                base_qs,
                project_queryset=user_projects,
                task_filter_q=Q(task__assigned_to=self.request.user),
            )
        )
        context['todays_tasks'] = base_qs.filter(due_date=timezone.localdate())
        return context


class ObserverDashboardView(AuthenticatedRoleMixin, ListView):
    model = Task
    template_name = "dashboard/observer-dashboard.html"
    context_object_name = "tasks"

    def test_func(self):
        user = self.request.user
        return is_observer(user) or can_manage_operations(user)

    def _base_queryset(self):
        return (
            Task.objects
            .select_related('details', 'project')
            .prefetch_related('assigned_to')
        )

    def get_queryset(self):
        task_type = self.request.GET.get('type', 'all')
        return _filter_tasks_by_type(self._base_queryset(), task_type).order_by('due_date', '-update_at')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        base_qs = self._base_queryset()
        context.update(_build_bento_context(self.request, base_qs))
        return context


@login_required
@permission_required("tasks.add_task", login_url="no_permissions")
def create_task(request):
    task_form = TaskModelForm()
    task_detail_form = TaskDetailModelForm()

    if request.method == 'POST':
        task_form = TaskModelForm(request.POST)
        task_detail_form = TaskDetailModelForm(request.POST, request.FILES)

        if task_form.is_valid() and task_detail_form.is_valid():
            task = task_form.save()
            task_detail = task_detail_form.save(commit=False)
            task_detail.task = task
            task_detail.save()

            messages.success(request, "Task created successfully!")
            return redirect('create-task')

    context = {
        "task_form": task_form,
        "task_detail_form": task_detail_form,
    }
    return render(request, "task_form.html", context)


class CreateTask(ContextMixin, AuthenticatedRoleMixin, View):
    """Create a new task and its associated details."""
    template_name = "task_form.html"

    def test_func(self):
        user = self.request.user
        return can_manage_operations(user) or user.has_perm('tasks.add_task')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['task_form'] = kwargs.get('task_form', TaskModelForm())
        context['task_detail_form'] = kwargs.get('task_detail_form', TaskDetailModelForm())
        return context

    def get(self, request, *args, **kwargs):
        context = self.get_context_data()
        return render(request, self.template_name, context)

    def post(self, request, *args, **kwargs):
        task_form = TaskModelForm(request.POST)
        task_detail_form = TaskDetailModelForm(request.POST, request.FILES)

        if task_form.is_valid() and task_detail_form.is_valid():
            task = task_form.save()
            task_detail = task_detail_form.save(commit=False)
            task_detail.task = task
            task_detail.save()

            messages.success(request, "Task created successfully!")
            context = self.get_context_data()
            return render(request, self.template_name, context)

        context = self.get_context_data(task_form=task_form, task_detail_form=task_detail_form)
        return render(request, self.template_name, context)


update_decorators = [login_required, permission_required("tasks.change_task", login_url="no_permissions")]


@method_decorator(update_decorators, name="dispatch")
def update_task(request, id):
    task = get_object_or_404(Task, id=id)
    task_form = TaskModelForm(instance=task)
    task_detail_form = TaskDetailModelForm(instance=getattr(task, 'details', None))

    if request.method == 'POST':
        task_form = TaskModelForm(request.POST, instance=task)
        task_detail_form = TaskDetailModelForm(request.POST, request.FILES, instance=getattr(task, 'details', None))

        if task_form.is_valid() and task_detail_form.is_valid():
            task = task_form.save()
            task_detail = task_detail_form.save(commit=False)
            task_detail.task = task
            task_detail.save()

            messages.success(request, "Task updated successfully!")
            return redirect('update-task', id=task.id)

    context = {
        "task_form": task_form,
        "task_detail_form": task_detail_form,
        "task": task,
    }
    return render(request, "task_form.html", context)


class UpdateTask(AuthenticatedRoleMixin, UpdateView):
    model = Task
    form_class = TaskModelForm
    template_name = 'task_form.html'
    context_object_name = 'task'
    pk_url_kwarg = 'id'

    def test_func(self):
        user = self.request.user
        return can_manage_operations(user) or user.has_perm('tasks.change_task')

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
        task_form = TaskModelForm(request.POST, instance=self.object)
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

            messages.success(request, "Task updated successfully!")
            return redirect('update-task', self.object.id)

        context = self.get_context_data(object=self.object, task_form=task_form, task_detail_form=task_detail_form)
        return render(request, self.template_name, context)


@login_required
@permission_required("tasks.delete_task", login_url="no_permissions")
def delete_task(request, id):
    if request.method == 'POST':
        task = get_object_or_404(Task, id=id)
        task.delete()
        messages.success(request, "Task deleted successfully!")
        return redirect('manager-dashboard')
    messages.error(request, "Something went wrong!")
    return redirect('manager-dashboard')


class DeleteTaskView(AuthenticatedRoleMixin, DeleteView):
    model = Task
    pk_url_kwarg = "id"
    success_url = reverse_lazy("manager-dashboard")

    def test_func(self):
        user = self.request.user
        return can_delete_operations(user) or user.has_perm("tasks.delete_task")

    def get_object(self, queryset=None):
        return get_object_or_404(Task, id=self.kwargs["id"])

    def form_valid(self, form):
        messages.success(self.request, "Task deleted successfully!")
        return super().form_valid(form)


@login_required
@permission_required("tasks.view_task", login_url="no_permissions")
def view_task(request):
    projects = Project.objects.annotate(num_task=Count('task')).order_by('num_task')
    return render(request, "show_task.html", {"projects": projects})


view_project_decorators = [login_required, permission_required("tasks.view_project", login_url="no_permissions")]


@method_decorator(view_project_decorators, name="dispatch")
class ViewProject(ListView):
    model = Project
    context_object_name = 'projects'
    template_name = 'show_task.html'

    def get_queryset(self):
        return Project.objects.annotate(num_task=Count('task')).order_by('num_task')


class ProjectListView(AuthenticatedRoleMixin, ListView):
    model = Project
    context_object_name = 'projects'
    template_name = 'project_list.html'

    def test_func(self):
        user = self.request.user
        return can_view_workspace(user) or user.has_perm('tasks.view_project')

    def get_queryset(self):
        return _get_project_progress()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context['can_create_project'] = can_manage_operations(user) or user.has_perm('tasks.add_project')
        context['can_edit_project'] = can_manage_operations(user) or user.has_perm('tasks.change_project')
        context['can_delete_project'] = can_delete_operations(user) or user.has_perm('tasks.delete_project')
        return context


class ProjectDetailView(AuthenticatedRoleMixin, DetailView):
    model = Project
    context_object_name = 'project'
    template_name = 'project_detail.html'
    pk_url_kwarg = 'id'

    def test_func(self):
        user = self.request.user
        return can_view_workspace(user) or user.has_perm('tasks.view_project')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        project_tasks = (
            self.object.task_set
            .select_related('details')
            .prefetch_related('assigned_to')
            .order_by('due_date')
        )
        if is_employee(user) and not (can_manage_operations(user) or is_observer(user)):
            project_tasks = project_tasks.filter(assigned_to=user).distinct()

        counts = _get_task_counts(project_tasks)
        context['tasks'] = project_tasks
        context['counts'] = counts
        context['progress_pct'] = (
            round((counts['completed'] / counts['total']) * 100) if counts['total'] else 0
        )
        context['can_edit_project'] = can_manage_operations(user) or user.has_perm('tasks.change_project')
        context['can_delete_project'] = can_delete_operations(user) or user.has_perm('tasks.delete_project')
        context['can_create_task'] = can_manage_operations(user) or user.has_perm('tasks.add_task')
        return context


class CreateProjectView(AuthenticatedRoleMixin, CreateView):
    model = Project
    form_class = ProjectModelForm
    template_name = 'project_form.html'
    success_url = reverse_lazy('project-list')

    def test_func(self):
        user = self.request.user
        return can_manage_operations(user) or user.has_perm('tasks.add_project')

    def form_valid(self, form):
        messages.success(self.request, "Project created successfully!")
        return super().form_valid(form)


class UpdateProjectView(AuthenticatedRoleMixin, UpdateView):
    model = Project
    form_class = ProjectModelForm
    template_name = 'project_form.html'
    context_object_name = 'project'
    pk_url_kwarg = 'id'
    success_url = reverse_lazy('project-list')

    def test_func(self):
        user = self.request.user
        return can_manage_operations(user) or user.has_perm('tasks.change_project')

    def form_valid(self, form):
        messages.success(self.request, "Project updated successfully!")
        return super().form_valid(form)


class DeleteProjectView(AuthenticatedRoleMixin, DeleteView):
    model = Project
    template_name = 'project_confirm_delete.html'
    context_object_name = 'project'
    pk_url_kwarg = 'id'
    success_url = reverse_lazy('project-list')

    def test_func(self):
        user = self.request.user
        return can_delete_operations(user) or user.has_perm('tasks.delete_project')

    def get_object(self, queryset=None):
        return get_object_or_404(Project, id=self.kwargs["id"])

    def form_valid(self, form):
        messages.success(self.request, "Project deleted successfully!")
        return super().form_valid(form)


@login_required
@permission_required("tasks.view_task", login_url="no_permissions")
def task_details(request, task_id):
    task = get_object_or_404(Task, id=task_id)
    status_choices = Task.STATUS_CHOICES

    if request.method == 'POST':
        selected_status = request.POST.get('task_status')
        valid_statuses = {choice[0] for choice in Task.STATUS_CHOICES}
        if selected_status in valid_statuses:
            task.status = selected_status
            task.save()
        return redirect('task-details', task.id)

    return render(request, 'task_details.html', {"task": task, 'status_choices': status_choices})


class TaskDetail(AuthenticatedRoleMixin, DetailView):
    model = Task
    template_name = 'task_details.html'
    context_object_name = 'task'
    pk_url_kwarg = 'task_id'

    def _can_change_status(self, user, task):
        return can_manage_operations(user) or task.assigned_to.filter(pk=user.pk).exists()

    def test_func(self):
        user = self.request.user
        if can_manage_operations(user) or is_observer(user):
            return True
        task = self.get_object()
        return task.assigned_to.filter(pk=user.pk).exists()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context['status_choices'] = Task.STATUS_CHOICES
        context['can_change_status'] = self._can_change_status(user, self.object)
        context['can_edit_task'] = can_manage_operations(user) or user.has_perm('tasks.change_task')
        context['can_delete_task'] = can_delete_operations(user) or user.has_perm('tasks.delete_task')
        context['is_read_only_observer'] = is_observer(user) and not context['can_change_status']
        return context

    def post(self, request, *args, **kwargs):
        task = self.get_object()
        if not self._can_change_status(request.user, task):
            return redirect('no_permissions')
        selected_status = request.POST.get('task_status')
        valid_statuses = {choice[0] for choice in Task.STATUS_CHOICES}
        if selected_status in valid_statuses:
            task.status = selected_status
            task.save()
            messages.success(request, "Task status updated successfully!")
        return redirect('task-details', task.id)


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

    return redirect('no_permissions')
