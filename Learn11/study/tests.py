"""Запуск из каталога с manage.py: python manage.py test. Демо-база при этом не меняется."""

from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.utils import timezone

from .forms import MaterialForm
from .models import (
    Assignment,
    Category,
    Course,
    Enrollment,
    Favorite,
    Grade,
    Lesson,
    Material,
    Submission,
    User,
)
from .services import complete, enroll, review, submit


class StudyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.s = User.objects.create_user("teststudent")
        cls.t = User.objects.create_user("testteacher", role="teacher")
        cls.other = User.objects.create_user("second", role="teacher")
        cls.a = User.objects.create_superuser("root", password="demo_test123")
        cls.cat = Category.objects.create(name="Код")
        cls.c = Course.objects.create(
            title="Цикл",
            category=cls.cat,
            teacher=cls.t,
            published=True,
            description="Перебор",
        )
        cls.url = f"/courses/{cls.c.pk}/"
        cls.l = Lesson.objects.create(
            title="Список", course=cls.c, number=1, minutes=20, content="Текст"
        )
        cls.p = Lesson.objects.create(
            title="Задача", course=cls.c, number=2, minutes=30, content="Практика"
        )
        Assignment.objects.create(lesson=cls.p, prompt="Найдите сумму")
        cls.data = dict(
            title="Новый",
            category=cls.cat.pk,
            level="basic",
            description="Обзор",
            cover="code",
        )

    def send(self):
        enroll(self.s, self.c.pk)
        return submit(self.s, self.p, "Решение")

    def test_guest(self):
        """Гость открывает кабинет|Перенаправление на вход"""
        self.assertIn("/login/", self.client.get("/desk/").url)

    def test_register(self):
        """Регистрация студента|Вход выполнен, пароль хранится в виде хеша"""
        password = "GiveMe5!42q"
        self.client.post(
            "/register/",
            dict(
                username="sam", role="student", password1=password, password2=password
            ),
        )
        u = User.objects.get(username="sam")
        self.assertTrue(u.check_password(password))
        self.assertEqual(self.client.session["_auth_user_id"], str(u.pk))

    def test_privilege(self):
        """Регистрация с ролью admin|Учётная запись не создана"""
        self.client.post(
            "/register/",
            dict(
                username="sam",
                role="admin",
                password1="GiveMe5!42q",
                password2="GiveMe5!42q",
            ),
        )
        self.assertFalse(User.objects.filter(username="sam").exists())

    def test_search(self):
        """Поиск «цИКЛ» с лимитом 50 и 49 минут|Курс найден только при лимите 50"""
        for limit, n in [(49, 0), (50, 1)]:
            r = self.client.get(
                "/",
                dict(
                    q="цИКЛ",
                    minutes=limit,
                    category=self.cat.pk,
                    level="basic",
                    order="popular",
                ),
            )
            self.assertEqual(len(r.context["page"]), n)

    def test_page(self):
        """Девять курсов, вторая страница|Одна карточка, на первой восемь"""
        for i in range(8):
            Course.objects.create(
                title=str(i), category=self.cat, teacher=self.t, published=True
            )
        for i, n in [(1, 8), (2, 1)]:
            self.assertEqual(len(self.client.get("/", dict(page=i)).context["page"]), n)

    def test_save(self):
        """Два нажатия на сердце|Добавление в избранное и удаление из него"""
        self.client.force_login(self.s)
        for n in [1, 0]:
            self.client.post(self.url + "save/")
            self.assertEqual(Favorite.objects.count(), n)
            self.assertEqual(len(self.client.get("/saved/").context["page"]), n)

    def test_crud(self):
        """Создание, правка и удаление курса|Автор задан сервером, удаление только по POST"""
        self.client.force_login(self.t)
        self.client.post("/courses/new/", dict(self.data, teacher=self.other.pk))
        draft = Course.objects.get(title="Новый", teacher=self.t)
        self.client.post(f"/courses/{draft.pk}/edit/", dict(self.data, title="Правка"))
        url = f"/delete/course/{draft.pk}/"
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertTrue(Course.objects.filter(title="Правка").exists())
        self.client.post(url)
        self.assertFalse(Course.objects.filter(pk=draft.pk).exists())

    def test_publish(self):
        """Публикация курса до и после добавления урока|В каталоге появляется только курс с уроком"""
        self.client.force_login(self.t)
        self.client.post("/courses/new/", self.data)
        c = Course.objects.get(title="Новый")
        url = f"/courses/{c.pk}/"
        for expected in [False, True]:
            if expected:
                self.client.post(
                    url + "lessons/new/",
                    dict(
                        number=1,
                        title="Тема",
                        minutes=5,
                        content="Текст",
                        prompt="Задание",
                    ),
                )
            self.client.post(url + "edit/", dict(self.data, published="on"))
            c.refresh_from_db()
            self.assertEqual(c.published, expected)
        self.assertTrue(Assignment.objects.filter(lesson__course=c).exists())

    def test_other(self):
        """Чужой преподаватель и студент правят курс|Обе попытки отклонены"""
        for u in [self.s, self.other]:
            self.client.force_login(u)
            self.assertIn(
                self.client.post(self.url + "edit/", self.data).status_code, [403, 404]
            )

    def test_double(self):
        """Повторная запись студента|Одна запись и одно событие"""
        e = enroll(self.s, self.c.pk)
        with self.assertRaises(ValidationError):
            enroll(self.s, self.c.pk)
        self.assertEqual(e.events.count(), 1)
        self.assertEqual(Enrollment.objects.count(), 1)

    def test_db(self):
        """Дубль записи через ORM|Ограничение UNIQUE отклоняет вставку"""
        enroll(self.s, self.c.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Enrollment.objects.create(student=self.s, course=self.c)

    def test_lock(self):
        """Удаление курса и добавление урока после записи|Курс сохранён, состав программы зафиксирован"""
        enroll(self.s, self.c.pk)
        self.client.force_login(self.t)
        self.client.post(f"/delete/course/{self.c.pk}/")
        self.assertTrue(Course.objects.filter(pk=self.c.pk).exists())
        self.assertEqual(self.client.get(self.url + "lessons/new/").status_code, 403)

    def test_noentry(self):
        """Ответ без записи на курс|Отказ в доступе, ответ не сохранён"""
        with self.assertRaises(PermissionDenied):
            submit(self.s, self.p, "Текст")
        self.assertFalse(Submission.objects.exists())

    def test_theory(self):
        """Теория отмечена дважды|Зачтён один урок из двух, прогресс 50 %"""
        e = enroll(self.s, self.c.pk)
        complete(self.s, self.l)
        with self.assertRaises(ValidationError):
            complete(self.s, self.l)
        self.assertEqual(e.progress, 50)

    def test_skip(self):
        """Самостоятельный зачёт практики|Отказ, прогресс 0 %"""
        e = enroll(self.s, self.c.pk)
        with self.assertRaises(ValidationError):
            complete(self.s, self.p)
        self.assertEqual(e.progress, 0)

    def test_blank(self):
        """Ответ из пробелов или 8001 символа|Оба ответа отклонены"""
        enroll(self.s, self.c.pk)
        self.client.force_login(self.s)
        for body in ["   ", "x" * 8001]:
            r = self.client.post(f"/lessons/{self.p.pk}/", {"body": body})
            self.assertContains(r, "errorlist")
        self.assertFalse(Submission.objects.exists())

    def test_deadline(self):
        """Срок вчера и сегодня|Просроченный ответ отклонён, сегодня принят"""
        enroll(self.s, self.c.pk)
        self.p.task.due = timezone.localdate() - timedelta(days=1)
        self.p.task.save()
        with self.assertRaises(ValidationError):
            submit(self.s, self.p, "Текст")
        self.p.task.due = timezone.localdate()
        self.p.task.save()
        self.assertEqual(submit(self.s, self.p, "Ответ").attempt, 1)

    def test_wait(self):
        """Повтор до проверки|Сохраняется первая попытка"""
        self.send()
        with self.assertRaises(ValidationError):
            submit(self.s, self.p, "Повтор")
        self.assertEqual(Submission.objects.count(), 1)

    def test_self(self):
        """Студент выставляет себе 5 через POST|Код 403, оценок нет"""
        a = self.send()
        self.client.force_login(self.s)
        self.assertEqual(
            self.client.post(
                f"/answers/{a.pk}/", dict(score=5, feedback="Да")
            ).status_code,
            403,
        )
        self.assertFalse(Grade.objects.exists())

    def test_scope(self):
        """Чужой преподаватель открывает ответ и журнал|Код 404, в отчёте нет чужих попыток"""
        a = self.send()
        self.client.force_login(self.other)
        for url in [f"/answers/{a.pk}/", f"/progress/{a.enrollment_id}/"]:
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get("/report/").context["totals"]["count"], 0)

    def test_grade(self):
        """Баллы 0, 6 и пустой отзыв|Ни одна проверка не записана"""
        a = self.send()
        for score, comment in [(0, "Нет"), (6, "Да"), (5, " ")]:
            with self.assertRaises(ValidationError):
                review(self.t, a.pk, score, comment)
        self.assertFalse(Grade.objects.exists())

    def test_revise(self):
        """Доработка после 2 и зачёт на 3|Две попытки, пять событий с записью, прогресс 50 %"""
        a = self.send()
        self.assertEqual(review(self.t, a.pk, 2, "Поправьте").status, "revise")
        self.assertEqual(a.enrollment.progress, 0)
        b = submit(self.s, self.p, "Исправлено")
        self.assertEqual(b.attempt, 2)
        self.assertEqual(review(self.t, b.pk, 3, "Верно").status, "passed")
        self.assertEqual(a.enrollment.events.count(), 5)
        self.assertEqual(a.enrollment.progress, 50)
        self.assertEqual(Grade.objects.count(), 2)

    def test_repeat(self):
        """Повторная проверка и ответ после зачёта|Остаётся единственная оценка 5"""
        a = self.send()
        review(self.t, a.pk, 5, "Верно")
        with self.assertRaises(ValidationError):
            review(self.t, a.pk, 4, "Ещё раз")
        with self.assertRaises(ValidationError):
            submit(self.s, self.p, "Повтор")
        self.assertEqual(Grade.objects.get().score, 5)

    def test_rollback(self):
        """Сбой записи события при проверке|Откат оценки, зачёта и статуса"""
        a = self.send()
        with (
            patch("study.services.history", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            review(self.t, a.pk, 5, "Да")
        a.refresh_from_db()
        self.assertEqual(a.status, "sent")
        self.assertFalse(Grade.objects.exists())
        self.assertEqual(a.enrollment.progress, 0)

    def test_totals(self):
        """Теория, оценки 2 и 5, отчёт преподавателя|Один студент, две работы, среднее 3,5, курс завершён"""
        a = self.send()
        complete(self.s, self.l)
        review(self.t, a.pk, 2, "Ошибка")
        b = submit(self.s, self.p, "Вторая")
        review(self.t, b.pk, 5, "Да")
        self.client.force_login(self.t)
        r = self.client.get("/report/")
        self.assertEqual(
            r.context["totals"],
            dict(students=1, count=2, waiting=0, average=3.5, finished=1),
        )
        self.assertEqual(r.context["rows"][0].audience, 1)
        self.assertFalse(r.context["tables"])

    def test_tables(self):
        """Администратор переходит по ссылкам из отчёта|Все 12 списков открываются"""
        self.client.force_login(self.a)
        tabs = self.client.get("/report/").context["tables"]
        self.assertEqual(len(tabs), 12)
        for table in tabs:
            self.assertEqual(self.client.get(table["url"]).status_code, 200)

    def test_no_report(self):
        """Студент запрашивает сводный отчёт|Код 403"""
        self.client.force_login(self.s)
        self.assertEqual(self.client.get("/report/").status_code, 403)

    def test_pdf(self):
        """Подмена PDF, неверное расширение, файл свыше 5 МБ|Форма отклоняет все три файла"""
        for name, data in [
            ("a.pdf", b"no"),
            ("a.txt", b"%PDF-"),
            ("a.pdf", b"%PDF-" + b"a" * 5242880),
        ]:
            self.assertFalse(
                MaterialForm(
                    {"title": "A"}, {"file": SimpleUploadedFile(name, data)}
                ).is_valid()
            )

    def test_download(self):
        """Скачивание до и после записи|Сначала код 404, затем файл доступен"""
        with TemporaryDirectory() as tmp, self.settings(MEDIA_ROOT=tmp):
            self.client.force_login(self.t)
            self.client.post(
                f"/lessons/{self.l.pk}/materials/new/",
                dict(title="Файл", file=SimpleUploadedFile("a.pdf", b"%PDF-test")),
            )
            url = f"/materials/{Material.objects.get().pk}/download/"
            edit = f"/lessons/{self.l.pk}/materials/{Material.objects.get().pk}/edit/"
            self.assertNotContains(self.client.get(edit), "/media/")
            self.client.post(edit, {"title": "Обновлённый файл"})
            self.assertEqual(Material.objects.get().title, "Обновлённый файл")
            self.client.force_login(self.s)
            self.assertEqual(self.client.get(url).status_code, 404)
            enroll(self.s, self.c.pk)
            r = self.client.get(url)
            self.assertEqual(b"".join(r.streaming_content), b"%PDF-test")

    def test_csrf(self):
        """POST без CSRF-токена|Код 403, студент не записан"""
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.s)
        self.assertEqual(browser.post(self.url + "join/").status_code, 403)
        self.assertFalse(Enrollment.objects.exists())
