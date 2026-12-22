"""Данные платформы. После изменения полей нужны makemigrations study и migrate."""

from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


class User(AbstractUser):
    # Вход даёт сессию. Права на конкретный курс дополнительно проверяют views и services.
    class Role(models.TextChoices):
        STUDENT = "student", "Студент"
        TEACHER = "teacher", "Преподаватель"
        ADMIN = "admin", "Администратор"

    role = models.CharField("Роль", max_length=10, choices=Role, default=Role.STUDENT)

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMIN
        super().save(*args, **kwargs)

    @property
    def manager(self):
        return self.is_staff and self.role == self.Role.ADMIN

    @property
    def teacher(self):
        return self.role == self.Role.TEACHER

    @property
    def student(self):
        return self.role == self.Role.STUDENT

    def __str__(self):
        return self.get_full_name() or self.username


class Category(models.Model):
    # Новое направление добавляется в /admin/, фильтр каталога подхватит его автоматически.
    name = models.CharField("Направление", max_length=50, unique=True)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "Направление"
        verbose_name_plural = "Направления"
        ordering = ["id"]


class Course(models.Model):
    class Level(models.TextChoices):
        BASIC = "basic", "Начальный"
        MIDDLE = "middle", "Средний"
        PRO = "pro", "Продвинутый"

    # Значения хранятся без пути. Для новой обложки добавь SVG в static/covers и вариант здесь.
    COVERS = [
        ("code", "Код"),
        ("shape", "Форма"),
        ("camera", "Фотография"),
        ("data", "Аналитика"),
        ("letters", "Буквы"),
        ("globe", "Языки"),
        ("sound", "Звук"),
        ("space", "Космос"),
        ("pen", "Иллюстрация"),
        ("web", "Интерфейс"),
    ]
    teacher = models.ForeignKey(
        User,
        models.PROTECT,
        related_name="teaching",
        verbose_name="Преподаватель",
        limit_choices_to={"role": "teacher"},
    )
    category = models.ForeignKey(Category, models.PROTECT, verbose_name="Направление")
    title = models.CharField("Название курса", max_length=100)
    description = models.TextField("О курсе", max_length=3000)
    level = models.CharField(
        "Уровень", max_length=10, choices=Level, default=Level.BASIC
    )
    cover = models.CharField("Обложка", max_length=20, choices=COVERS, default="code")
    published = models.BooleanField("Показывать в каталоге", default=False)
    # Промежуточная модель хранит дату записи и связывает прогресс с конкретным слушателем.
    students = models.ManyToManyField(
        User, through="Enrollment", related_name="courses", verbose_name="Студенты"
    )

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = "Курс"
        verbose_name_plural = "Курсы"
        constraints = [
            models.UniqueConstraint(
                fields=["teacher", "title"], name="unique_teacher_title"
            )
        ]


class Lesson(models.Model):
    course = models.ForeignKey(
        Course, models.CASCADE, related_name="lessons", verbose_name="Курс"
    )
    number = models.PositiveSmallIntegerField(
        "Порядковый номер", validators=[MinValueValidator(1)]
    )
    title = models.CharField("Тема урока", max_length=100)
    content = models.TextField("Текст урока", max_length=12000)
    minutes = models.PositiveSmallIntegerField(
        "Длительность, мин", validators=[MinValueValidator(1), MaxValueValidator(600)]
    )

    def __str__(self):
        return f"{self.course} · {self.number}. {self.title}"

    class Meta:
        ordering = ["number", "pk"]
        verbose_name = "Урок"
        verbose_name_plural = "Уроки"
        constraints = [
            models.UniqueConstraint(fields=["course", "number"], name="lesson_order"),
            models.CheckConstraint(
                condition=Q(number__gt=0, minutes__range=(1, 600)), name="lesson_limits"
            ),
        ]


class Material(models.Model):
    # Файлы выдаёт только защищённое представление download, прямого маршрута /media/ нет.
    lesson = models.ForeignKey(
        Lesson, models.CASCADE, related_name="materials", verbose_name="Урок"
    )
    title = models.CharField("Название", max_length=120)
    text = models.TextField("Конспект", max_length=10000, blank=True)
    file = models.FileField("PDF до 5 МБ", upload_to="notes/%Y/%m", blank=True)

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = "Материал"
        verbose_name_plural = "Материалы"


class Assignment(models.Model):
    # У урока есть одно практическое задание либо только теория.
    lesson = models.OneToOneField(
        Lesson, models.CASCADE, related_name="task", verbose_name="Урок"
    )
    prompt = models.TextField("Условие задания", max_length=4000)
    due = models.DateField("Сдать до конца дня", null=True, blank=True)

    def __str__(self):
        return self.lesson.title

    class Meta:
        verbose_name = "Задание"
        verbose_name_plural = "Задания"


class Enrollment(models.Model):
    course = models.ForeignKey(
        Course, models.PROTECT, related_name="enrollments", verbose_name="Курс"
    )
    student = models.ForeignKey(
        User, models.PROTECT, related_name="enrollments", verbose_name="Студент"
    )
    created = models.DateTimeField("Дата записи", auto_now_add=True)

    @property
    def progress(self):
        # В кабинете total и passed рассчитаны annotate. Деление на ноль исключено.
        total = self.total if hasattr(self, "total") else self.course.lessons.count()
        passed = self.passed if hasattr(self, "passed") else self.completions.count()
        return 100 * passed // total if total else 0

    def __str__(self):
        return f"{self.student} · {self.course}"

    class Meta:
        verbose_name = "Запись на курс"
        verbose_name_plural = "Записи на курсы"
        constraints = [
            models.UniqueConstraint(
                fields=["student", "course"], name="single_enrollment"
            )
        ]


class Submission(models.Model):
    class State(models.TextChoices):
        SENT = "sent", "На проверке"
        REVISE = "revise", "На доработке"
        PASSED = "passed", "Зачтено"

    # Каждая попытка — отдельная строка. Исходный ответ после отправки не переписывается.
    enrollment = models.ForeignKey(
        Enrollment, models.PROTECT, related_name="answers", verbose_name="Запись"
    )
    assignment = models.ForeignKey(
        Assignment, models.PROTECT, related_name="answers", verbose_name="Задание"
    )
    attempt = models.PositiveSmallIntegerField("Попытка", default=1)
    body = models.TextField("Ответ", max_length=8000)
    status = models.CharField(
        "Статус", max_length=10, choices=State, default=State.SENT
    )
    created = models.DateTimeField("Отправлено", auto_now_add=True)

    def __str__(self):
        return f"№ {self.pk} · {self.assignment} · {self.enrollment.student}"

    class Meta:
        verbose_name = "Ответ"
        verbose_name_plural = "Ответы студентов"
        constraints = [
            models.UniqueConstraint(
                fields=["enrollment", "assignment", "attempt"], name="single_attempt"
            ),
            models.UniqueConstraint(
                fields=["enrollment", "assignment"],
                condition=Q(status__in=["sent", "passed"]),
                name="one_active_answer",
            ),
            models.CheckConstraint(
                condition=Q(attempt__gt=0, status__in=["sent", "revise", "passed"]),
                name="answer_limits",
            ),
        ]


class Grade(models.Model):
    # Один ответ проверяется один раз. Порог зачёта задаёт services.review.
    submission = models.OneToOneField(
        Submission, models.PROTECT, related_name="grade", verbose_name="Ответ"
    )
    reviewer = models.ForeignKey(User, models.PROTECT, verbose_name="Проверил")
    score = models.PositiveSmallIntegerField(
        "Оценка", validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    feedback = models.TextField("Комментарий", max_length=2000)
    created = models.DateTimeField("Дата проверки", auto_now_add=True)

    def __str__(self):
        return f"{self.submission_id} · {self.score}"

    class Meta:
        verbose_name = "Оценка"
        verbose_name_plural = "Оценки"
        constraints = [
            models.CheckConstraint(condition=Q(score__range=(1, 5)), name="grade_range")
        ]


class Completion(models.Model):
    # Теорию отмечает студент, практику засчитывает сервер при положительной оценке.
    enrollment = models.ForeignKey(
        Enrollment, models.PROTECT, related_name="completions", verbose_name="Запись"
    )
    lesson = models.ForeignKey(Lesson, models.PROTECT, verbose_name="Урок")
    created = models.DateTimeField("Завершено", auto_now_add=True)

    def __str__(self):
        return str(self.lesson)

    class Meta:
        verbose_name = "Пройденный урок"
        verbose_name_plural = "Пройденные уроки"
        constraints = [
            models.UniqueConstraint(fields=["enrollment", "lesson"], name="count_once")
        ]


class Event(models.Model):
    enrollment = models.ForeignKey(
        Enrollment, models.PROTECT, related_name="events", verbose_name="Запись"
    )
    actor = models.ForeignKey(User, models.PROTECT, verbose_name="Участник")
    lesson = models.ForeignKey(
        Lesson, models.PROTECT, null=True, blank=True, verbose_name="Урок"
    )
    submission = models.ForeignKey(
        Submission, models.PROTECT, null=True, blank=True, verbose_name="Ответ"
    )
    before = models.CharField("Было", max_length=40, blank=True)
    after = models.CharField("Стало", max_length=40)
    created = models.DateTimeField("Время", auto_now_add=True)

    def __str__(self):
        return self.after

    class Meta:
        ordering = ["-pk"]
        verbose_name = "Событие"
        verbose_name_plural = "История обучения"


class Favorite(models.Model):
    user = models.ForeignKey(User, models.CASCADE, verbose_name="Пользователь")
    course = models.ForeignKey(Course, models.CASCADE, verbose_name="Курс")

    def __str__(self):
        return f"{self.user} · {self.course}"

    class Meta:
        verbose_name = "Закладка"
        verbose_name_plural = "Избранное"
        constraints = [
            models.UniqueConstraint(fields=["user", "course"], name="unique_favorite")
        ]
