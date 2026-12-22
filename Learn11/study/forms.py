from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.utils import timezone

from .models import Category, Course, Lesson, Material, User


class Register(UserCreationForm):
    # Привилегированную роль через публичную форму выдать нельзя.
    role = forms.ChoiceField(
        label="Роль",
        choices=[(User.Role.STUDENT, "Студент"), (User.Role.TEACHER, "Преподаватель")],
    )

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "role"]


class Search(forms.Form):
    # Для нового фильтра добавь поле, условие в views.catalog и элемент в catalog.html.
    q = forms.CharField(
        label="Поиск",
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={
                "aria-label": "Поиск",
                "placeholder": "Название, тема или преподаватель",
            }
        ),
    )
    category = forms.ModelChoiceField(
        label="Направление",
        queryset=Category.objects.all(),
        required=False,
        empty_label="Все направления",
    )
    level = forms.ChoiceField(
        label="Уровень",
        choices=[("", "Все уровни")] + Course.Level.choices,
        required=False,
    )
    minutes = forms.IntegerField(
        label="До минут", min_value=1, max_value=100000, required=False
    )
    order = forms.ChoiceField(
        label="Сначала",
        choices=[
            ("", "Новые"),
            ("short", "Короче"),
            ("popular", "Популярные"),
            ("abc", "По названию"),
        ],
        required=False,
    )


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = ["title", "category", "level", "description", "cover", "published"]
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}

    def clean_title(self):
        title = self.cleaned_data["title"]
        if (
            Course.objects.filter(teacher_id=self.instance.teacher_id, title=title)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError("У вас уже есть курс с таким названием.")
        return title

    def clean_published(self):
        val = self.cleaned_data["published"]
        if val and (not self.instance.pk or not self.instance.lessons.exists()):
            raise forms.ValidationError("Сначала сохраните черновик и добавьте урок.")
        return val


class LessonForm(forms.ModelForm):
    # Задание сохраняется отдельной моделью в views.lesson_edit. Пустое условие означает теорию.
    prompt = forms.CharField(
        label="Задание (необязательно)",
        required=False,
        max_length=4000,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    due = forms.DateField(
        label="Сдать до конца дня",
        required=False,
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )

    class Meta:
        model = Lesson
        fields = ["number", "title", "minutes", "content"]
        widgets = {"content": forms.Textarea(attrs={"rows": 6})}

    def __init__(self, *args, locked=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.locked = locked
        if hasattr(self.instance, "task"):
            self.initial.update(
                prompt=self.instance.task.prompt, due=self.instance.task.due
            )
        if locked:
            self.fields["prompt"].disabled = True
            self.fields["number"].disabled = True

    def clean_number(self):
        n = self.cleaned_data["number"]
        if (
            Lesson.objects.filter(course=self.instance.course, number=n)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError("Этот номер урока занят.")
        return n

    def clean(self):
        data = super().clean()
        due = data.get("due")
        if due and not data.get("prompt"):
            self.add_error("due", "Срок можно задать только для задания.")
        if due and due != self.initial.get("due") and due < timezone.localdate():
            self.add_error("due", "Выберите сегодня или более позднюю дату.")
        if (
            self.locked
            and due
            and (not self.initial.get("due") or due < self.initial["due"])
        ):
            self.add_error("due", "После записи можно только продлить или снять срок.")
        return data


class MaterialForm(forms.ModelForm):
    class Meta:
        model = Material
        fields = ["title", "text", "file"]
        # Файл скачивается только со страницы урока через views.download.
        widgets = {
            "text": forms.Textarea(attrs={"rows": 4}),
            "file": forms.FileInput(attrs={"accept": ".pdf"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.file:
            self.fields[
                "file"
            ].help_text = "PDF уже прикреплён. Оставьте поле пустым, чтобы сохранить его, или выберите замену."

    def clean_file(self):
        f = self.cleaned_data.get("file")
        if f and "file" in self.files:
            if (
                f.size > 5 * 1024 * 1024
                or not f.name.lower().endswith(".pdf")
                or f.read(5) != b"%PDF-"
            ):
                raise forms.ValidationError("Загрузите PDF размером до 5 МБ.")
            f.seek(0)
        return f

    def clean(self):
        data = super().clean()
        if not self.errors and not data.get("text") and not data.get("file"):
            raise forms.ValidationError("Добавьте конспект или PDF.")
        return data


class AnswerForm(forms.Form):
    body = forms.CharField(
        label="Ваш ответ",
        max_length=8000,
        widget=forms.Textarea(
            attrs={"rows": 5, "placeholder": "Напишите решение и объясните ход работы"}
        ),
    )


class ReviewForm(forms.Form):
    score = forms.TypedChoiceField(
        label="Оценка", coerce=int, choices=[(v, str(v)) for v in range(5, 0, -1)]
    )
    feedback = forms.CharField(
        label="Комментарий студенту",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 4}),
    )
