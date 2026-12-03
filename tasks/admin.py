from django.contrib import admin
from tasks.models import Task, TaskDetails, TaskComment, Project

# Register your models here.
admin.site.register(Task)
admin.site.register(TaskDetails)
admin.site.register(TaskComment)
admin.site.register(Project)
