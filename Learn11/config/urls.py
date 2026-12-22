"""Новые страницы подключаются здесь. Конвертер int передаёт первичный ключ в обработчик."""

from django.contrib import admin
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from study import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.catalog, name="home"),
    path("saved/", login_required(views.catalog), {"saved": True}, name="saved"),
    path("login/", LoginView.as_view(template_name="form.html"), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("register/", views.register, name="register"),
    path("desk/", views.desk, name="desk"),
    path("report/", views.report, name="report"),
    path("courses/new/", views.course_edit, name="new"),
    path("courses/<int:pk>/", views.course, name="course"),
    path("courses/<int:pk>/edit/", views.course_edit, name="course_edit"),
    path("courses/<int:pk>/join/", views.join, name="join"),
    path("courses/<int:pk>/save/", views.favorite, name="favorite"),
    path("courses/<int:course_id>/lessons/new/", views.lesson_edit, name="lesson_new"),
    path(
        "courses/<int:course_id>/lessons/<int:pk>/edit/",
        views.lesson_edit,
        name="lesson_edit",
    ),
    path("lessons/<int:pk>/", views.lesson, name="lesson"),
    path(
        "lessons/<int:lesson_id>/materials/new/",
        views.material_edit,
        name="material_new",
    ),
    path(
        "lessons/<int:lesson_id>/materials/<int:pk>/edit/",
        views.material_edit,
        name="material_edit",
    ),
    path("materials/<int:pk>/download/", views.download, name="download"),
    path("delete/<str:kind>/<int:pk>/", views.remove, name="remove"),
    path("answers/<int:pk>/", views.answer, name="answer"),
    path("progress/<int:pk>/", views.history, name="history"),
]
