"""HTTP-обработчики. Правила смены статусов лежат в services.py."""

from django.contrib import admin, messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Exists, F, Func, OuterRef, Q, Sum
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import forms, services
from .models import (
    Assignment,
    Category,
    Course,
    Enrollment,
    Favorite,
    Lesson,
    Material,
    Submission,
)


# Размер каталога можно менять здесь. Кабинет отдельно передаёт размер списка работ.
def page(request, items, size=8):
    return Paginator(items, size).get_page(request.GET.get("page"))


def register(request):
    form = forms.Register(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        login(request, form.save())
        return redirect("desk")
    return render(
        request,
        "form.html",
        {"title": "Регистрация", "form": form, "submit": "Создать аккаунт"},
    )


def courses(user):
    # Счётчики строятся по урокам. Отдельный подзапрос Exists не размножает строки при суммировании.
    qs = Course.objects.select_related("teacher", "category").annotate(
        duration=Sum("lessons__minutes", default=0), quantity=Count("lessons")
    )
    if user.is_authenticated:
        qs = qs.annotate(
            marked=Exists(Favorite.objects.filter(user=user, course_id=OuterRef("pk"))),
            joined=Exists(
                Enrollment.objects.filter(student=user, course_id=OuterRef("pk"))
            ),
        )
    return qs


def catalog(request, saved=False):
    items = courses(request.user).filter(published=True)
    if saved:
        items = items.filter(marked=True)
    form = forms.Search(request.GET)
    sort = "-pk"
    if form.is_valid():
        data = form.cleaned_data
        # Поиск без учёта регистра через функцию SQLite из apps.py. Q объединяет поля по ИЛИ.
        if data["q"]:
            q = data["q"].casefold()
            items = items.alias(
                **{
                    key: Func(field, function="casefold")
                    for key, field in {
                        "name_text": "title",
                        "topic": "description",
                        "first": "teacher__first_name",
                        "last": "teacher__last_name",
                        "author": "teacher__username",
                    }.items()
                }
            ).filter(
                Q(name_text__contains=q)
                | Q(topic__contains=q)
                | Q(first__contains=q)
                | Q(last__contains=q)
                | Q(author__contains=q)
            )
        for key, lookup in [
            ("category", "category"),
            ("level", "level"),
            ("minutes", "duration__lte"),
        ]:
            if data[key]:
                items = items.filter(**{lookup: data[key]})
        if data["order"] == "popular":
            # Подсчёт студентов через отдельный подзапрос сохраняет сумму минут.
            items = items.annotate(
                popularity=Enrollment.objects.filter(course_id=OuterRef("pk"))
                .values("course")
                .annotate(n=Count("id"))
                .values("n")
            )
        sort = {"short": "duration", "popular": "-popularity", "abc": "title"}.get(
            data["order"], "-pk"
        )
    else:
        items = items.none()
    return render(
        request,
        "catalog.html",
        {
            "page": page(request, items.order_by(sort, "-pk")),
            "categories": Category.objects.all(),
            "form": form,
            "saved": saved,
        },
    )


@login_required
@require_POST
@transaction.atomic
def favorite(request, pk):
    course = get_object_or_404(Course, pk=pk, published=True)
    mark, created = Favorite.objects.get_or_create(course=course, user=request.user)
    if not created:
        mark.delete()
    target = request.POST.get("next", "")
    return redirect(
        target
        if url_has_allowed_host_and_scheme(target, {request.get_host()})
        else "home"
    )


def enrollments(user):
    # Общая граница доступа к прогрессу и журналу. Проверка не зависит от кнопок на странице.
    qs = Enrollment.objects.select_related(
        "course", "student", "course__teacher"
    ).annotate(
        total=Count("course__lessons", distinct=True),
        passed=Count("completions", distinct=True),
    )
    if user.manager:
        return qs
    if user.teacher:
        return qs.filter(course__teacher=user)
    return qs.filter(student=user)


def answers(user):
    # Ограничиваем и список, и получение по прямому адресу.
    return (
        Submission.objects.filter(enrollment__in=enrollments(user).values("pk"))
        .select_related(
            "enrollment__student",
            "enrollment__course",
            "assignment__lesson",
            "grade__reviewer",
        )
        .order_by("-pk")
    )


def course(request, pk):
    item = get_object_or_404(courses(request.user), pk=pk)
    manage = services.teaches(request.user, item)
    if not (item.published or manage or getattr(item, "joined", False)):
        raise Http404
    entry = (
        enrollments(request.user).filter(course=item).first()
        if getattr(item, "joined", False)
        else None
    )
    lessons = item.lessons.select_related("task")
    done = (
        set(entry.completions.values_list("lesson_id", flat=True)) if entry else set()
    )
    return render(
        request,
        "course.html",
        {
            "course": item,
            "manage": manage,
            "entry": entry,
            "lessons": lessons,
            "done": done,
            "resume": next((l for l in lessons if l.pk not in done), None),
            "students": enrollments(request.user).filter(course=item) if manage else [],
        },
    )


@login_required
@require_POST
def join(request, pk):
    try:
        services.enroll(request.user, pk)
    except Course.DoesNotExist:
        raise Http404
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    else:
        messages.success(request, "Вы записаны. Откройте первый урок.")
    return redirect("course", pk)


def lesson_access(user, pk):
    item = get_object_or_404(Lesson.objects.select_related("course", "task"), pk=pk)
    if services.teaches(user, item.course):
        return item, None
    return item, get_object_or_404(enrollments(user), course=item.course)


@login_required
@transaction.atomic
def lesson(request, pk):
    # GET отдаёт текст и материалы. POST проверяет действие и передаёт его в сервис.
    item, entry = lesson_access(request.user, pk)
    post = request.method == "POST"
    form = forms.AnswerForm(request.POST if post else None)
    if post:
        if not entry:
            raise PermissionDenied
        try:
            if request.POST.get("action") == "complete":
                services.complete(request.user, item)
                messages.success(request, "Урок пройден.")
                return redirect("course", item.course_id)
            if form.is_valid():
                result = services.submit(request.user, item, **form.cleaned_data)
                messages.success(request, "Ответ отправлен преподавателю.")
                return redirect("answer", result.pk)
        except ValidationError as exc:
            form.add_error(None, exc)
    attempts = answers(request.user).filter(assignment__lesson=item)
    return render(
        request,
        "lesson.html",
        {
            "lesson": item,
            "entry": entry,
            "form": form,
            "attempts": attempts,
            "last": attempts.first(),
            "done": entry and entry.completions.filter(lesson=item).exists(),
            "next_lesson": item.course.lessons.filter(number__gt=item.number).first(),
        },
    )


@login_required
def download(request, pk):
    note = get_object_or_404(Material, pk=pk)
    lesson_access(request.user, note.lesson_id)
    if not note.file:
        raise Http404
    try:
        return FileResponse(
            note.file.open("rb"), as_attachment=True, content_type="application/pdf"
        )
    except FileNotFoundError:
        raise Http404


@login_required
def answer(request, pk):
    item = get_object_or_404(answers(request.user), pk=pk)
    form = forms.ReviewForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        if not services.teaches(request.user, item.enrollment.course):
            raise PermissionDenied
        if form.is_valid():
            try:
                services.review(request.user, pk, **form.cleaned_data)
            except ValidationError as exc:
                messages.error(request, exc.messages[0])
            else:
                messages.success(request, "Проверка сохранена.")
            return redirect("answer", pk)
    return render(
        request,
        "answer.html",
        {
            "answer": item,
            "form": form,
            "attempts": answers(request.user)
            .filter(assignment=item.assignment, enrollment=item.enrollment)
            .exclude(pk=item.pk),
        },
    )


@login_required
def history(request, pk):
    entry = get_object_or_404(enrollments(request.user), pk=pk)
    return render(
        request,
        "history.html",
        {
            "entry": entry,
            "events": entry.events.select_related(
                "actor", "lesson", "submission__grade"
            ),
        },
    )


@login_required
def desk(request):
    user = request.user
    works = answers(user)
    state = request.GET.get("status")
    if state:
        works = works.filter(status=state)
    owned = (
        Course.objects.select_related("teacher")
        .annotate(audience=Count("enrollments"))
        .order_by("-pk")
    )
    if not user.manager:
        owned = owned.filter(teacher=user)
    return render(
        request,
        "desk.html",
        {
            "owned": owned,
            "entries": enrollments(user).order_by("-pk"),
            "page": page(request, works, 10),
            "states": Submission.State.choices,
        },
    )


def owned_course(user, pk):
    if not (user.teacher or user.manager):
        raise PermissionDenied
    return get_object_or_404(
        Course.objects.all() if user.manager else Course.objects.filter(teacher=user),
        pk=pk,
    )


def editor(request, form, title, course=None, hint=""):
    return render(
        request,
        "form.html",
        {
            "title": title,
            "form": form,
            "course": course,
            "hint": hint,
            "submit": "Сохранить",
        },
    )


@login_required
@transaction.atomic
def course_edit(request, pk=None):
    if pk:
        item = owned_course(request.user, pk)
    elif request.user.teacher:
        item = Course(teacher=request.user)
    else:
        raise PermissionDenied
    form = forms.CourseForm(
        request.POST if request.method == "POST" else None, instance=item
    )
    if not pk:
        form.fields["published"].disabled = True
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Курс сохранён.")
        return redirect("course", item.pk)
    return editor(
        request,
        form,
        "Изменить курс" if pk else "Новый курс",
        item if pk else None,
        "Сначала создайте черновик, добавьте урок и опубликуйте курс."
        if not pk
        else "Снятый с публикации курс останется доступен записанным студентам.",
    )


@login_required
@transaction.atomic
def lesson_edit(request, course_id, pk=None):
    course = owned_course(request.user, course_id)
    locked = course.enrollments.exists()
    # Нельзя менять знаменатель прогресса и условия уже выданных заданий.
    if not pk and locked:
        raise PermissionDenied
    item = (
        get_object_or_404(Lesson, course=course, pk=pk) if pk else Lesson(course=course)
    )
    form = forms.LessonForm(
        request.POST if request.method == "POST" else None, instance=item, locked=locked
    )
    if request.method == "POST" and form.is_valid():
        item = form.save()
        data = form.cleaned_data
        if data["prompt"]:
            Assignment.objects.update_or_create(
                lesson=item, defaults={"prompt": data["prompt"], "due": data["due"]}
            )
        elif not locked:
            Assignment.objects.filter(lesson=item).delete()
        messages.success(request, "Урок сохранён.")
        return redirect("lesson", item.pk)
    return editor(
        request,
        form,
        "Изменить урок" if pk else "Новый урок",
        course,
        "После первой записи номер и задание зафиксированы. Срок можно продлить или снять."
        if locked
        else "Оставьте задание пустым для теоретического урока.",
    )


@login_required
@transaction.atomic
def material_edit(request, lesson_id, pk=None):
    lesson = get_object_or_404(Lesson, pk=lesson_id)
    owned_course(request.user, lesson.course_id)
    item = (
        get_object_or_404(Material, lesson=lesson, pk=pk)
        if pk
        else Material(lesson=lesson)
    )
    form = forms.MaterialForm(
        request.POST if request.method == "POST" else None,
        request.FILES or None,
        instance=item,
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Материал сохранён.")
        return redirect("lesson", lesson.pk)
    return editor(request, form, "Учебный материал", lesson.course)


@login_required
@transaction.atomic
def remove(request, kind, pk):
    # GET только спрашивает подтверждение. Курс с историей скрывают через поле published.
    model = {"course": Course, "lesson": Lesson, "material": Material}.get(kind)
    if not model:
        raise Http404
    obj = get_object_or_404(model, pk=pk)
    course = (
        obj
        if kind == "course"
        else obj.course
        if kind == "lesson"
        else obj.lesson.course
    )
    owned_course(request.user, course.pk)
    if request.method == "POST":
        if kind != "material" and course.enrollments.exists():
            messages.error(request, "Удаление запрещено. На курсе есть студенты.")
        elif kind == "lesson" and course.published and course.lessons.count() == 1:
            messages.error(
                request, "До удаления последнего урока снимите курс с публикации."
            )
        else:
            obj.delete()
            messages.success(request, "Удалено.")
            if kind == "course":
                return redirect("desk")
            if kind == "material":
                return redirect("lesson", obj.lesson_id)
        return redirect("course", course.pk)
    return render(request, "delete.html", {"object": obj, "course": course})


@login_required
def report(request):
    # Фильтр прав применяется ДО подсчётов. Средний балл учитывает все проверенные попытки.
    user = request.user
    if not (user.teacher or user.manager):
        raise PermissionDenied
    entries = enrollments(user)
    works = answers(user)
    totals = works.aggregate(
        count=Count("pk"),
        waiting=Count("pk", filter=Q(status="sent")),
        average=Avg("grade__score"),
    )
    totals["students"] = entries.values("student").distinct().count()
    totals["finished"] = entries.filter(total__gt=0, passed=F("total")).count()
    # Каждая строка — один курс. distinct предотвращает повторный подсчёт студента по числу попыток.
    scope = (
        Course.objects.all() if user.manager else Course.objects.filter(teacher=user)
    )
    rows = scope.annotate(
        audience=Count("enrollments", distinct=True),
        works=Count("enrollments__answers"),
        waiting=Count(
            "enrollments__answers", filter=Q(enrollments__answers__status="sent")
        ),
        average=Avg("enrollments__answers__grade__score"),
    ).order_by("-audience", "title")
    return render(
        request,
        "report.html",
        {
            "totals": totals,
            "rows": rows,
            "entries": entries.order_by("course__title", "student__username"),
            "tables": report_tables(request),
        },
    )


def report_tables(request):
    if not request.user.manager:
        return []
    tables = []
    # Готовые адреса и права предоставляет Django Admin, имена таблиц берём из метаданных моделей.
    for app in admin.site.get_app_list(request, app_label="study"):
        for item in app["models"]:
            if not item["perms"]["view"] or not item.get("admin_url"):
                continue
            meta = item["model"]._meta
            links = [
                f"{f.column} → {f.related_model._meta.db_table}"
                for f in meta.fields
                if f.many_to_one or f.one_to_one
            ]
            tables.append(
                {
                    "name": meta.db_table,
                    "label": item["name"],
                    "url": item["admin_url"],
                    "links": links,
                }
            )
    return tables
