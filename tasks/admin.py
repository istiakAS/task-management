from django.contrib import admin
from tasks.models import Task, TaskDetails, TaskComment, Project, SubTask, TaskActivityLog

# Register your models here.
admin.site.register(Task)
admin.site.register(TaskDetails)
admin.site.register(TaskComment)
admin.site.register(Project)
admin.site.register(SubTask)
admin.site.register(TaskActivityLog)
