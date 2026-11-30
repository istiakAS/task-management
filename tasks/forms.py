
from dataclasses import field
from django import forms
from tasks.models import Task, TaskDetails, Project

class TaskForm(forms.Form):
    title = forms.CharField(max_length=250, label="Task Title")
    description = forms.CharField(widget=forms.Textarea, label='Task Description')
    due_date = forms.DateField(widget=forms.SelectDateWidget, label='Due Date')
    assigned_to = forms.MultipleChoiceField(widget=forms.CheckboxSelectMultiple, choices=[], label='Assign To')

    def __init__(self, *args, **kwargs):
        employees = kwargs.pop('employees', [])
        print(employees)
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
                    "rows": 5
                })
            elif isinstance(field.widget, forms.SelectDateWidget):
                field.widget.attrs.update({
                    "class": "bg-slate-900/80 border border-white/15 text-slate-100 p-3 rounded-lg shadow-sm focus:outline-none focus:border-cyan-400"
                })
            elif isinstance(field.widget, forms.CheckboxSelectMultiple):
                field.widget.attrs.update({
                    "class": "space-y-2 text-slate-200"  # added space between checkboxes
                })
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs.update({
                    "class": self.default_classes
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


# Django model form 
class TaskModelForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model  = Task
        fields = ['project', 'title', 'description', 'due_date', 'assigned_to'] #add assigned_to
        widgets = {
            'due_date': forms.SelectDateWidget,
            'assigned_to': forms.CheckboxSelectMultiple
        }

        # widgets = {
        #     'title': forms.TextInput(attrs={"class": "border-2 border-gray-300 w-full p-3 rounded-lg shadow-sm focus:outline-none focus:border-rose-400 focus:ring-rose-500", 
        #     'placeholder': 'Enter task title'}),

        #     'description': forms.Textarea(attrs={"class": "border-2 border-gray-300 w-full p-3 rounded-lg resize-none shadow-sm focus:outline-none focus:border-rose-400 focus:ring-rose-500",
        #     'placeholder': 'Enter task description',
        #     'rows': 5, #added define a consitent textarea height
        #     }),

        #     'due_date': forms.SelectDateWidget(attrs={"class": "border-2 border-gray-300 p-2 rounded-lg shadow-sm focus:outline-none focus:border-rose-400 focus:ring-rose-500"}),

        #     'assigned_to': forms.CheckboxSelectMultiple(attrs={"class": "space-y-2" #added space between checkboxes
        #     }),
        # }

    

class TaskDetailModelForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = TaskDetails
        fields = ['priority', 'notes', 'asset']


class ProjectModelForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Project
        fields = ['name', 'description', 'start_date']
        widgets = {
            'start_date': forms.SelectDateWidget,
        }
    
    

        

