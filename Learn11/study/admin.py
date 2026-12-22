from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import (
    Assignment,
    Category,
    Completion,
    Course,
    Enrollment,
    Event,
    Favorite,
    Grade,
    Lesson,
    Material,
    Submission,
    User,
)

admin.site.site_header = "Среда · Платформа онлайн-обучения"
admin.site.site_title = "Среда"


@admin.register(User)
class Account(UserAdmin):
    list_display = ["username", "role", "is_staff", "is_active"]
    fieldsets = UserAdmin.fieldsets + (("Обучение", {"fields": ["role"]}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("Обучение", {"fields": ["role"]}),)

    def get_readonly_fields(self, request, obj=None):
        return ["role"] if obj else []


# Оценки и ход обучения меняются через сервисы. В админке разрешены просмотр и фильтрация.
class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Submission)
class Answers(ReadOnly):
    list_display = ["id", "assignment", "enrollment", "attempt", "status", "created"]
    list_filter = ["status", "assignment__lesson__course"]


@admin.register(Course)
class Courses(ReadOnly):
    list_display = ["id", "title", "teacher", "published"]
    search_fields = ["title", "teacher__username"]
    list_filter = ["published", "category"]


@admin.register(Grade)
class Grades(ReadOnly):
    list_display = ["id", "submission", "score", "reviewer", "created"]
    list_filter = ["score"]


@admin.register(Event)
class Events(ReadOnly):
    list_display = ["id", "actor", "enrollment", "before", "after", "created"]


# Здесь можно зарегистрировать ещё один справочник.
admin.site.register(Category)
for cls in (Lesson, Assignment, Enrollment, Material, Favorite, Completion):
    admin.site.register(cls, ReadOnly)
