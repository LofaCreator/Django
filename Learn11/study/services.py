"""Правила обучения. Все изменения вместе с историей записываем в одной транзакции."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .models import Completion, Course, Enrollment, Event, Grade, Submission

State = Submission.State


def teaches(user, course):
    return user.is_authenticated and (
        user.manager or (user.teacher and course.teacher_id == user.pk)
    )


def history(entry, user, after, lesson=None, answer=None, before=""):
    return Event.objects.create(
        enrollment=entry,
        actor=user,
        lesson=lesson,
        submission=answer,
        before=before,
        after=after,
    )


@transaction.atomic
def enroll(user, pk):
    if not user.student:
        raise PermissionDenied
    course = Course.objects.select_for_update().get(pk=pk)
    if not course.published or not course.lessons.exists():
        raise ValidationError("Запись пока закрыта.")
    entry, created = Enrollment.objects.get_or_create(course=course, student=user)
    if not created:
        raise ValidationError("Вы уже записаны на этот курс.")
    history(entry, user, "Запись на курс")
    return entry


def membership(user, lesson):
    # Студент и курс берутся на сервере. Номер чужой записи нельзя передать через форму.
    if not user.student:
        raise PermissionDenied
    try:
        return Enrollment.objects.select_for_update().get(
            student=user, course_id=lesson.course_id
        )
    except Enrollment.DoesNotExist:
        raise PermissionDenied


@transaction.atomic
def complete(user, lesson):
    entry = membership(user, lesson)
    if hasattr(lesson, "task"):
        raise ValidationError("Для зачёта нужна положительная оценка за задание.")
    _, new = Completion.objects.get_or_create(enrollment=entry, lesson=lesson)
    if not new:
        raise ValidationError("Урок уже пройден.")
    history(entry, user, "Урок пройден", lesson)


@transaction.atomic
def submit(user, lesson, body):
    entry = membership(user, lesson)
    if not hasattr(lesson, "task"):
        raise ValidationError("В этом уроке нет задания.")
    task = lesson.task
    if task.due and task.due < timezone.localdate():
        raise ValidationError("Срок сдачи истёк. Обратитесь к преподавателю.")
    if not 1 <= len(body.strip()) <= 8000:
        raise ValidationError("Введите ответ длиной от 1 до 8 000 символов.")
    # Повтор разрешён только после возврата на доработку. Старый текст и оценка остаются в истории.
    last = entry.answers.filter(assignment=task).order_by("-attempt").first()
    if last and last.status != State.REVISE:
        raise ValidationError("Задание уже отправлено или зачтено.")
    answer = Submission.objects.create(
        enrollment=entry,
        assignment=task,
        body=body.strip(),
        attempt=last.attempt + 1 if last else 1,
    )
    history(
        entry,
        user,
        answer.get_status_display(),
        lesson,
        answer,
        last.get_status_display() if last else "Нет ответа",
    )
    return answer


@transaction.atomic
def review(user, pk, score, feedback):
    # При ошибке откатятся и оценка, и смена статуса, и отметка в прогрессе.
    answer = (
        Submission.objects.select_for_update()
        .select_related("enrollment__course", "assignment__lesson")
        .get(pk=pk)
    )
    entry, lesson = answer.enrollment, answer.assignment.lesson
    if not teaches(user, entry.course) or lesson.course_id != entry.course_id:
        raise PermissionDenied
    if answer.status != State.SENT:
        raise ValidationError("Работа уже проверена. Обновите страницу.")
    if not 1 <= score <= 5 or not feedback.strip():
        raise ValidationError("Укажите оценку от 1 до 5 и комментарий.")
    old = answer.get_status_display()
    Grade.objects.create(
        submission=answer, reviewer=user, score=score, feedback=feedback.strip()
    )
    # Если меняется шкала, обнови Grade, ReviewForm, подсказку шаблона и тесты.
    answer.status = State.PASSED if score >= 3 else State.REVISE
    answer.save(update_fields=["status"])
    if answer.status == State.PASSED:
        Completion.objects.create(enrollment=entry, lesson=lesson)
    history(entry, user, answer.get_status_display(), lesson, answer, old)
    return answer
