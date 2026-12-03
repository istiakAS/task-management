import os
from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q
from tasks.models import (
    ALLOWED_ASSET_EXTENSIONS,
    MAX_ASSET_FILE_SIZE_BYTES,
    Task,
    TaskDetails,
    TaskComment,
    Project,
)
from tasks.services import get_workload_annotated_users
from users.roles import is_admin, is_manager, is_team_lead

User = get_user_model()


class TaskForm(forms.Form):
    title = forms.CharField(max_length=250, label="Task Title")
    description = forms.CharField(widget=forms.Textarea, label='Task Description')
    due_date = forms.DateField(widget=forms.SelectDateWidget, label='Due Date')
    assigned_to = forms.MultipleChoiceField(widget=forms.CheckboxSelectMultiple, choices=[], label='Assign To')

    def __init__(self, *args, **kwargs):
        employees = kwargs.pop('employees', [])
        super().__init__(*args, **kwargs)
        self.fields['assigned_to'].choices = [(emp.id, emp.name) for emp in employees]


class StyledFormMixin:
    """mixin to apply styling to form fields"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.applied_styled_widgets()

    default_classes = "w-full p-3 rounded-lg bg-slate-900/80 border border-white/15 text-slate-100 placeholder-slate-400 shadow-sm focus:outline-none focus:border-cyan-400 focus:ring-1 focus:ring-cyan-400"

    def applied_styled_widgets(self):
        for field_name, field in self.fields.items():
            label_text = (field.label or field_name).lower()
            if isinstance(field.widget, forms.TextInput):
                field.widget.attrs.update({
                    "class": self.default_classes,
                    "placeholder": f"Enter {label_text}"
                })
            elif isinstance(field.widget, forms.Textarea):
                field.widget.attrs.update({
                    "class": f"{self.default_classes} resize-none",
                    "placeholder": f"Enter {label_text}",
                    "rows": 4
                })
            elif isinstance(field.widget, forms.SelectDateWidget):
                field.widget.attrs.update({
                    "class": "bg-slate-900/80 border border-white/15 text-slate-100 p-3 rounded-lg shadow-sm focus:outline-none focus:border-cyan-400"
                })
            elif isinstance(field.widget, forms.CheckboxSelectMultiple):
                field.widget.attrs.update({
                    "class": "space-y-2 text-slate-200"
                })
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs.update({
                    "class": self.default_classes
                })
            elif isinstance(field.widget, forms.SelectMultiple):
                field.widget.attrs.update({
                    "class": f"{self.default_classes} min-h-[120px]"
                })
            elif isinstance(field.widget, forms.PasswordInput):
                field.widget.attrs.update({
                    "class": self.default_classes,
                    "placeholder": f"Enter {label_text}"
                })
            elif isinstance(field.widget, forms.EmailInput):
                field.widget.attrs.update({
                    "class": self.default_classes,
                    "placeholder": f"Enter {label_text}"
                })
            elif isinstance(field.widget, forms.FileInput):
                field.widget.attrs.update({
                    "class": "w-full p-3 bg-slate-900/80 rounded-lg border border-white/15 text-slate-200 cursor-pointer file:mr-4 file:py-1.5 file:px-3 file:rounded-md file:border-0 file:bg-sky-500/20 file:text-cyan-300 hover:file:bg-sky-500/30"
                })


class WorkloadSelectMultiple(forms.SelectMultiple):
    """Multi-select widget that attaches active/overdue task counts as data-* attributes."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        user_obj = getattr(value, 'instance', None)
        if user_obj is not None:
            active_count = (getattr(user_obj, 'pending_count', 0) or 0) + (
                getattr(user_obj, 'in_progress_count', 0) or 0
            )
            overdue_count = getattr(user_obj, 'overdue_count', 0) or 0
            is_overloaded = active_count > 5 or overdue_count >= 2
            option['attrs'].update({
                'data-active': str(active_count),
                'data-overdue': str(overdue_count),
                'data-overloaded': 'true' if is_overloaded else 'false',
            })
        return option


class TaskModelForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Task
        fields = ['project', 'title', 'description', 'due_date', 'assigned_to']
        widgets = {
            'due_date': forms.SelectDateWidget,
            'assigned_to': WorkloadSelectMultiple(attrs={'data-multiselect': 'assigned_to'}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)

        self.fields['assigned_to'].queryset = get_workload_annotated_users()

        if user and not is_admin(user):
            if is_manager(user):
                self.fields['project'].queryset = Project.objects.filter(
                    Q(manager=user) | Q(members=user) | Q(manager__isnull=True)
                ).distinct()
            elif is_team_lead(user):
                self.fields['project'].queryset = Project.objects.filter(
                    Q(members=user) | Q(task__assigned_to=user)
                ).distinct()


class TaskDetailModelForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = TaskDetails
        fields = ['priority', 'notes', 'asset']

    def clean_asset(self):
        asset = self.cleaned_data.get('asset')
        if not asset:
            return asset

        ext = os.path.splitext(getattr(asset, 'name', ''))[1].lstrip('.').lower()
        if ext and ext not in ALLOWED_ASSET_EXTENSIONS:
            allowed = ", ".join(f".{item}" for item in ALLOWED_ASSET_EXTENSIONS)
            raise forms.ValidationError(
                f"Unsupported file type '.{ext}'. Allowed formats: {allowed}."
            )

        if getattr(asset, 'size', 0) > MAX_ASSET_FILE_SIZE_BYTES:
            raise forms.ValidationError("File size must not exceed 5 MB.")

        return asset


class TaskCommentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = TaskComment
        fields = ['content']
        labels = {
            'content': 'Add Comment',
        }
        widgets = {
            'content': forms.Textarea(attrs={'rows': 3}),
        }


class ProjectModelForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Project
        fields = ['name', 'description', 'start_date', 'manager', 'members']
        widgets = {
            'start_date': forms.SelectDateWidget,
            'members': forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        if 'manager' in self.fields:
            self.fields['manager'].queryset = User.objects.filter(
                Q(is_superuser=True) | Q(groups__name__in=['Admin', 'Manager'])
            ).distinct()
            self.fields['manager'].required = False
        if user and not is_admin(user):
            self.fields.pop('manager', None)
