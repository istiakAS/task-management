from functools import wraps
from django.shortcuts import render, redirect, HttpResponse, get_object_or_404
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import  Group
from django.contrib.auth import authenticate, login, logout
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


def sign_in(request):
    form = LoginForm()

    if request.method == 'POST':
        form = LoginForm(request, data=request.POST)

        if form.is_valid():
            user = form.get_user()
            login(request, user)
            return redirect('home')
    return render(request, 'registration/login.html', {'form': form})

# def sign_in(request):
#     form = LoginForm()

#     if request.method == 'POST':
#         form = LoginForm(request, data=request.POST)

#         if form.is_valid():
#             user = form.get_user()
#             login(request, user)

#             if user.groups.filter(name='Admin').exists():
#                 return redirect('dashboard')

#             elif user.groups.filter(name='Manager').exists():
#                 return redirect('manager-dashboard')

#             else:
#                 return redirect('user-dashboard')

#     return render(request, 'registration/login.html', {'form': form})

class CustomLoginView(LoginView):
    form_class = LoginForm

    def get_success_url(self):
        next_url = self.request.GET.get('next')
        return next_url if next_url else super().get_success_url()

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
    
