-- Платформа онлайн-обучения. Все запросы только читают данные.
-- В каталоге с manage.py выполнить sqlite3 -readonly -header -column db.sqlite3 < database.sql
-- 1. Двенадцать основных таблиц (без служебных связей групп и прав).
SELECT name AS "Таблица" FROM sqlite_master
WHERE type='table' AND name GLOB 'study_*' AND name NOT GLOB 'study_user_*' ORDER BY name;

-- 2. Программа курса, его автор и продолжительность. Задание есть только у практики.
SELECT c.title AS "Курс", u.username AS "Автор", k.name AS "Направление",
       l.number AS "№", l.title AS "Урок", l.minutes AS "Минут",
       CASE WHEN a.id IS NULL THEN 'Теория' ELSE 'Практика' END AS "Тип"
FROM study_course c JOIN study_user u ON u.id=c.teacher_id
JOIN study_category k ON k.id=c.category_id
JOIN study_lesson l ON l.course_id=c.id LEFT JOIN study_assignment a ON a.lesson_id=l.id
ORDER BY c.id DESC,l.number;

-- 3. Прогресс. Отдельно считаются все уроки и уникальные отметки о прохождении.
WITH progress AS (
 SELECT e.id, u.username, c.title, COUNT(DISTINCT l.id) total, COUNT(DISTINCT d.id) done
 FROM study_enrollment e JOIN study_user u ON u.id=e.student_id
 JOIN study_course c ON c.id=e.course_id LEFT JOIN study_lesson l ON l.course_id=c.id
 LEFT JOIN study_completion d ON d.enrollment_id=e.id AND d.lesson_id=l.id
 GROUP BY e.id,u.username,c.title
)
SELECT *, COALESCE(100*done/NULLIF(total,0),0) AS "Процент" FROM progress ORDER BY id;

-- 4. Все попытки и оценки. LEFT JOIN сохраняет ещё не проверенные ответы.
SELECT s.id, u.username, l.title, s.attempt, s.status, g.score, g.feedback
FROM study_submission s JOIN study_enrollment e ON e.id=s.enrollment_id
JOIN study_user u ON u.id=e.student_id JOIN study_assignment a ON a.id=s.assignment_id
JOIN study_lesson l ON l.id=a.lesson_id LEFT JOIN study_grade g ON g.submission_id=s.id
ORDER BY e.id,a.id,s.attempt;

-- 5. Хронология. В БД время хранится в UTC, интерфейс показывает московское время.
SELECT h.id,h.enrollment_id,u.username,h.before,h.after,h.created
FROM study_event h JOIN study_user u ON u.id=h.actor_id ORDER BY h.id;

-- 6. Итоги администратора. Средний балл учитывает все проверенные попытки.
SELECT COUNT(s.id) AS "Попытки", COUNT(CASE WHEN s.status='sent' THEN 1 END) AS "На проверке",
       ROUND(AVG(g.score),2) AS "Средний балл"
FROM study_submission s LEFT JOIN study_grade g ON g.submission_id=s.id;

-- 7. Конспекты и имена прикреплённых файлов.
SELECT lesson_id, title, file FROM study_material ORDER BY lesson_id;

-- 8. Избранные курсы каждого пользователя.
SELECT u.username,c.title FROM study_favorite f JOIN study_user u ON f.user_id=u.id
JOIN study_course c ON f.course_id=c.id ORDER BY u.username,c.title;
