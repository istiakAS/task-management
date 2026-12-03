import math
import time
from functools import wraps
from django.shortcuts import render, redirect, HttpResponse, get_object_or_404
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import  Group
from django.contrib.auth import authenticate, login, logout
from django.utils.http import url_has_allowed_host_and_scheme
from users.forms import CustomRegistrationForm, AssignRoleForm, CreateGroupForm, CustomPasswordChangeForm, CustomPasswordResetForm, CustomPasswordResetConfirmForm, EditProfileForm
from users.roles import is_admin as role_is_admin
from django.contrib import messages
from users.forms import LoginForm
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Prefetch
from django.contrib.auth.views import LoginView, PasswordChangeView, PasswordResetView, PasswordResetConfirmView
from django.views.generic import TemplateView, UpdateView, ListView
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.urls import reverse_lazy
from django.contrib.auth import get_user_model

User = get_user_model()




"""
class EditProfileView(UpdateView):
    model = User
    form_class = EditProfileForm
    template_name = 'accounts/update_profile.html'
    context_object_name = 'form'

    def get_object(self):
        return self.request.user 

    def get_form(self):
        kwargs = super().get_form_kwargs()
        kwargs['userprofile'] = UserProfile.objects.get(user=self.request.user)
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user_profile = UserProfile.objects.get(user=self.request.user)
        context['form'] = self.form_class(instance=self.object, userprofile = user_profile)
        return context

    def form_valid(self, form):
        form.save(commit=True)
        return redirect('profile')
"""

class EditProfileView(LoginRequiredMixin, UpdateView):
    model = User
    form_class = EditProfileForm
    template_name = 'accounts/update_profile.html'
    context_object_name = 'form'

    def get_object(self):
        return self.request.user 

    def form_valid(self, form):
        form.save()
        return redirect('profile')
    
# Test for user
def is_admin(user):
    return role_is_admin(user)


def admin_required(view_func):
    """Require login and Admin role; return 403 Forbidden page for non-Admin users."""
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not is_admin(request.user):
            return render(
                request,
                'no_permission.html',
                {'denied_reason': 'Only Administrators can manage users, roles, and groups.'},
                status=403,
            )
        return view_func(request, *args, **kwargs)
    return _wrapped


def sign_up(request):

    if request.method == 'GET':
        form = CustomRegistrationForm()
    if request.method == 'POST':
        form = CustomRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save(commit=False)
            user.set_password(form.cleaned_data.get('password1'))
            user.is_active = False  # Deactivate account until it is confirmed
            user.save()
            messages.success(request, 'Account created successfully! Please check your email to activate your account.')
            return redirect('sign_in')
        else:
            print("form is not valid")
    return render(request, 'registration/register.html', {'form':form})


MAX_LOGIN_ATTEMPTS = 5
LOGIN_LOCKOUT_SECONDS = 300  # 5 minutes


def _get_login_lockout_remaining(request):
    lockout_until = request.session.get('login_lockout_until')
    if not lockout_until:
        return 0
    remaining = int(lockout_until - time.time())
    if remaining <= 0:
        request.session.pop('login_lockout_until', None)
        request.session.pop('login_failed_attempts', None)
        return 0
    return remaining


def _record_failed_login_attempt(request):
    attempts = int(request.session.get('login_failed_attempts', 0)) + 1
    request.session['login_failed_attempts'] = attempts
    if attempts >= MAX_LOGIN_ATTEMPTS:
        request.session['login_lockout_until'] = time.time() + LOGIN_LOCKOUT_SECONDS
        return LOGIN_LOCKOUT_SECONDS
    return 0


def _clear_login_rate_limit(request):
    request.session.pop('login_failed_attempts', None)
    request.session.pop('login_lockout_until', None)


def _format_lockout_message(remaining_seconds):
    minutes = max(1, math.ceil(remaining_seconds / 60))
    return (
        f"Too many consecutive failed login attempts. "
        f"Please wait {minutes} minute(s) before trying again."
    )


def _render_lockout_response(request, template_name, form, remaining_seconds, extra_context=None):
    msg = _format_lockout_message(remaining_seconds)
    messages.error(request, msg)
    if not hasattr(form, 'cleaned_data'):
        form.cleaned_data = {}
    form.add_error(None, msg)
    context = extra_context if extra_context is not None else {'form': form}
    return render(request, template_name, context, status=429)


def sign_in(request):
    remaining = _get_login_lockout_remaining(request)
    if request.method == 'POST':
        if remaining > 0:
            return _render_lockout_response(request, 'registration/login.html', LoginForm(request), remaining)

        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            _clear_login_rate_limit(request)
            user = form.get_user()
            login(request, user)
            return redirect('home')

        lockout = _record_failed_login_attempt(request)
        if lockout > 0:
            return _render_lockout_response(request, 'registration/login.html', form, lockout)
    else:
        form = LoginForm()

    return render(request, 'registration/login.html', {'form': form})


class CustomLoginView(LoginView):
    form_class = LoginForm

    def post(self, request, *args, **kwargs):
        remaining = _get_login_lockout_remaining(request)
        if remaining > 0:
            form = self.get_form_class()(request)
            return _render_lockout_response(
                request,
                self.template_name,
                form,
                remaining,
                extra_context=self.get_context_data(form=form),
            )
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        _clear_login_rate_limit(self.request)
        return super().form_valid(form)

    def form_invalid(self, form):
        lockout = _record_failed_login_attempt(self.request)
        if lockout > 0:
            return _render_lockout_response(
                self.request,
                self.template_name,
                form,
                lockout,
                extra_context=self.get_context_data(form=form),
            )
        return super().form_invalid(form)

    def get_success_url(self):
        next_url = self.request.GET.get('next') or self.request.POST.get('next')
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={self.request.get_host()},
            require_https=self.request.is_secure(),
        ):
            return next_url
        return super().get_success_url()


DEMO_ROLE_CONFIG = {
    'admin': {
        'username': 'demo_admin',
        'first_name': 'Demo',
        'last_name': 'Admin',
        'group_name': 'Admin',
        'is_staff': True,
        'is_superuser': True,
    },
    'manager': {
        'username': 'demo_manager',
        'first_name': 'Demo',
        'last_name': 'Manager',
        'group_name': 'Manager',
        'is_staff': False,
        'is_superuser': False,
    },
    'employee': {
        'username': 'demo_employee',
        'first_name': 'Demo',
        'last_name': 'Employee',
        'group_name': 'Employee',
        'is_staff': False,
        'is_superuser': False,
    },
}


def demo_login(request, role):
    if request.method != 'POST':
        return redirect('sign_in')

    config = DEMO_ROLE_CONFIG.get((role or '').lower())
    if not config:
        messages.error(request, 'Invalid demo role requested.')
        return redirect('sign_in')

    user, created = User.objects.get_or_create(
        username=config['username'],
        defaults={
            'first_name': config['first_name'],
            'last_name': config['last_name'],
            'email': '',
            'is_active': True,
            'is_staff': config['is_staff'],
            'is_superuser': config['is_superuser'],
        },
    )
    if created:
        user.set_unusable_password()
        user.save(update_fields=['password'])
    else:
        changed_fields = []
        if not user.is_active:
            user.is_active = True
            changed_fields.append('is_active')
        for field in ('is_staff', 'is_superuser'):
            if getattr(user, field) != config[field]:
                setattr(user, field, config[field])
                changed_fields.append(field)
        if changed_fields:
            user.save(update_fields=changed_fields)

    role_group, _ = Group.objects.get_or_create(name=config['group_name'])
    user.groups.set([role_group])

    from django.core.management import call_command
    from tasks.models import Project, Task

    if not Project.objects.exists():
        call_command('seed_demo_data')

    if config['group_name'] == 'Manager':
        Project.objects.filter(manager__isnull=True).update(manager=user)
        first_project = Project.objects.first()
        if first_project and not first_project.members.filter(pk=user.pk).exists():
            first_project.members.add(user)
    elif config['group_name'] == 'Employee' and not Task.objects.filter(assigned_to=user).exists():
        for task in Task.objects.order_by('id')[:3]:
            task.assigned_to.add(user)

    _clear_login_rate_limit(request)
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    messages.success(request, f"Signed in as {config['first_name']} {config['last_name']}!")
    return redirect('dashboard')

class ChangePassword(PasswordChangeView):
    template_name = 'accounts/password_change.html'
    form_class = CustomPasswordChangeForm

@login_required
def sign_out(request):
    if request.method == 'POST':
        logout(request)
        return redirect('sign_in')

def activate_user(request, user_id, token):
    try:
        user = User.objects.get(id=user_id)
        if default_token_generator.check_token(user, token):
            user.is_active = True
            user.save()
            return redirect('sign_in')
        else:
            return HttpResponse("Activation link is invalid!")
    except User.DoesNotExist:
        return HttpResponse("User not valid")

@admin_required
def admin_dashboard(request):
    users = User.objects.prefetch_related(
        Prefetch('groups', queryset=Group.objects.all(), to_attr='all_groups')
    ).all()

    for user in users:
        if user.all_groups:
            user.group_name = user.all_groups[0].name
        else:
            user.group_name = 'No Group Assigned'        
    return render(request, 'admin/dashboard.html', {'users': users})

# class based view for admin dashboard

class AdminDashboardView(LoginRequiredMixin, UserPassesTestMixin, ListView):
    model = User
    template_name = "admin/dashboard.html"
    context_object_name = "users"

    def test_func(self):
        return is_admin(self.request.user)

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return super().handle_no_permission()
        return render(
            self.request,
            'no_permission.html',
            {'denied_reason': 'Only Administrators can access the Admin Dashboard.'},
            status=403,
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from tasks.models import Project, Task, TaskActivityLog
        from tasks.services import get_team_workload_summary
        from tasks.views import _get_task_counts, _get_status_breakdown, _filter_tasks_by_type
        from django.utils import timezone
        today = timezone.localdate()
        all_tasks = Task.objects.select_related('project').order_by('due_date', '-update_at')
        task_type = self.request.GET.get('type', 'all')
        counts = _get_task_counts(Task.objects.all())
        context['counts'] = counts
        context['breakdown'] = _get_status_breakdown(counts)
        context['tasks'] = _filter_tasks_by_type(all_tasks, task_type)
        context['active_filter'] = task_type
        context['today'] = today
        context['team_workload'] = get_team_workload_summary(today=today)
        context['recent_activity'] = list(
            TaskActivityLog.objects.select_related('task', 'task__project', 'actor').order_by('-timestamp', '-id')[:6]
        )
        context['admin_stats'] = {
            'total_users': len(self.object_list),
            'total_groups': Group.objects.count(),
            'total_projects': Project.objects.count(),
            'total_tasks': counts['total'],
            'overdue_tasks': counts['overdue'],
        }
        return context

    def get_queryset(self):
        users = User.objects.prefetch_related(
            Prefetch(
                'groups',
                queryset=Group.objects.all(),
                to_attr='all_groups'
            )
        )

        for user in users:
            if user.all_groups:
                user.group_name = user.all_groups[0].name
            else:
                user.group_name = 'No Group Assigned'

        return users

@admin_required
def assign_role(request, user_id):
    user = get_object_or_404(User, id=user_id)
    form = AssignRoleForm()

    if request.method == 'POST':
        form = AssignRoleForm(request.POST)
        if form.is_valid():
            role = form.cleaned_data.get('role')
            user.groups.clear()  # remove old roles
            user.groups.add(role)
            messages.success(request, f'Role {role.name} assigned to {user.username} successfully!')
            return redirect('admin-dashboard')
    return render(request, 'admin/assign_role.html', {'form': form, 'user': user})

@admin_required
def create_group(request):
    form = CreateGroupForm()
    if request.method =='POST':
        form = CreateGroupForm(request.POST)

        if form.is_valid():
            group = form.save()
            messages.success(request, f'Group {group.name} created successfully!')
            return redirect('create-group')
    return render(request, 'admin/create_group.html', {'form': form})

@admin_required
def group_list(request):
    groups = Group.objects.prefetch_related('permissions').all()
    return render(request, 'admin/group_list.html', {'groups': groups})


class ProfileView(LoginRequiredMixin, TemplateView):
    template_name = 'accounts/profile.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        context['username'] = user.username 
        context['email'] = user.email 
        context['name'] = user.get_full_name()
        context['bio'] = user.bio
        context['profile_image'] = user.profile_image

        context['member_since'] = user.date_joined 
        context['last_login'] = user.last_login 

        return context 

class CustomPasswordResetView(PasswordResetView):
    form_class = CustomPasswordResetForm 
    template_name = 'registration/reset_password.html'
    success_url = reverse_lazy('sign_in') 
    html_email_template_name = 'registration/reset_email.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['protocol'] = 'https' if self.request.is_secure() else 'http' 
        context['domain'] = self.request.get_host()
        return context

    def form_valid(self, form):
        messages.success(self.request, 'A Resent email sent. Please check your email')

        return super().form_valid(form)

class CustomPasswordResetConfirmView(PasswordResetConfirmView):
    form_class = CustomPasswordResetConfirmForm 
    template_name = 'registration/reset_password.html'
    success_url = reverse_lazy('sign_in') 

    def form_valid(self, form):
        messages.success(self.request, 'Password reset successfully')

        return super().form_valid(form)
    
