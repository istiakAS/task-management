from django.urls import path
from core.views import no_permissions
from tasks.views import (
    manager_dashboard,
    employee_dashboard,
    create_task,
    view_task,
    task_details,
    update_task,
    delete_task,
    dashboard, 
    CreateTask,
    UpdateTask,
    ViewProject,
    TaskDetail, ManagerDashboardView, EmployeeDashboardView, DeleteTaskView,
    ProjectListView, CreateProjectView
)

urlpatterns = [
    path("manager-dashboard/", ManagerDashboardView.as_view(), name="manager-dashboard"),
    # path("user-dashboard/", employee_dashboard, name="user-dashboard"),
    path("user-dashboard/", EmployeeDashboardView.as_view(), name="user-dashboard"),
    # path("create-task/", create_task, name="create-task"),
    path("create-task/", CreateTask.as_view(), name="create-task"),
    # path("view-task/", view_task, name="view-task"),
    path("view-task/", ViewProject.as_view(), name="view-task"),
    path("projects/", ProjectListView.as_view(), name="project-list"),
    path("projects/create/", CreateProjectView.as_view(), name="create-project"),
    # path('task/<int:task_id>/details/', task_details, name='task-details'),
    path('task/<int:task_id>/details/', TaskDetail.as_view(), name='task-details'),
    # path("update-task/<int:id>/", update_task, name="update-task"),
    path("update-task/<int:id>/", UpdateTask.as_view(), name="update-task"),
    # path("delete-task/<int:id>/", delete_task, name="delete-task"),
    path("delete-task/<int:id>/", DeleteTaskView.as_view(), name="delete-task"),
    path('dashboard/', dashboard, name='dashboard'),
    path('no-permission/', no_permissions, name='no-permission')
]