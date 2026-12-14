# -*- coding: utf-8 -*-
"""
MVP: Информационная система стоматологической клиники
Учебная практика — тема №14
Один файл. Flask + SQLite + Werkzeug.
"""

import os
import sqlite3
from datetime import datetime, date, timedelta
from functools import wraps

from flask import (
    Flask, g, render_template_string, request, redirect,
    url_for, session, flash, abort
)
from werkzeug.security import generate_password_hash, check_password_hash

# ============================================================
# КОНФИГУРАЦИЯ
# ============================================================
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "clinic.db")

app = Flask(__name__)
app.secret_key = "clinic-secret-key-change-in-production-2024"


# ============================================================
# РАБОТА С БД
# ============================================================
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Создаёт таблицы и засеивает тестовыми данными."""
    db = sqlite3.connect(DB_PATH)
    db.execute("PRAGMA foreign_keys = ON")
    cur = db.cursor()

    # ---------- СХЕМА ----------
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
        username      TEXT    NOT NULL UNIQUE,
        password_hash TEXT    NOT NULL,
        role          TEXT    NOT NULL CHECK (role IN ('admin','doctor')),
        full_name     TEXT    NOT NULL,
        created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS patients (
        patient_id    INTEGER PRIMARY KEY AUTOINCREMENT,
        full_name     TEXT    NOT NULL,
        birth_date    TEXT    NOT NULL,
        phone         TEXT,
        policy_number TEXT    UNIQUE,
        address       TEXT
    );

    CREATE TABLE IF NOT EXISTS doctors (
        doctor_id      INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id        INTEGER UNIQUE REFERENCES users(user_id) ON DELETE SET NULL,
        full_name      TEXT    NOT NULL,
        specialization TEXT    NOT NULL,
        cabinet        TEXT,
        phone          TEXT
    );

    CREATE TABLE IF NOT EXISTS services (
        service_id   INTEGER PRIMARY KEY AUTOINCREMENT,
        service_name TEXT    NOT NULL,
        price        REAL    NOT NULL CHECK (price >= 0),
        duration_min INTEGER CHECK (duration_min > 0)
    );

    CREATE TABLE IF NOT EXISTS appointments (
        appointment_id       INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_id           INTEGER NOT NULL REFERENCES patients(patient_id),
        doctor_id            INTEGER NOT NULL REFERENCES doctors(doctor_id),
        appointment_datetime TEXT    NOT NULL,
        status               TEXT    NOT NULL DEFAULT 'запланирован'
                             CHECK (status IN ('запланирован','завершён','отменён'))
    );

    CREATE TABLE IF NOT EXISTS appointment_services (
        appointment_id INTEGER NOT NULL REFERENCES appointments(appointment_id) ON DELETE CASCADE,
        service_id     INTEGER NOT NULL REFERENCES services(service_id),
        quantity       INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
        PRIMARY KEY (appointment_id, service_id)
    );

    CREATE TABLE IF NOT EXISTS diagnoses (
        diagnosis_id   INTEGER PRIMARY KEY AUTOINCREMENT,
        appointment_id INTEGER NOT NULL REFERENCES appointments(appointment_id) ON DELETE CASCADE,
        tooth_number   INTEGER CHECK (tooth_number BETWEEN 11 AND 48),
        diagnosis_text TEXT    NOT NULL,
        treatment_note TEXT
    );

    CREATE TABLE IF NOT EXISTS payments (
        payment_id     INTEGER PRIMARY KEY AUTOINCREMENT,
        appointment_id INTEGER NOT NULL REFERENCES appointments(appointment_id) ON DELETE CASCADE,
        amount         REAL    NOT NULL CHECK (amount > 0),
        payment_date   TEXT    NOT NULL DEFAULT (date('now')),
        method         TEXT    NOT NULL CHECK (method IN ('наличные','карта','перевод'))
    );
    """)

    # ---------- СИДЫ ----------
    # пользователи (только если пусто)
    if cur.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        users = [
            ("admin", "admin123", "admin", "Администратор Системы"),
            ("doctor_ivanov", "doc123", "doctor", "Иванов Иван Иванович"),
            ("doctor_petrova", "doc123", "doctor", "Петрова Анна Сергеевна"),
        ]
        for u, p, role, fn in users:
            cur.execute(
                "INSERT INTO users(username,password_hash,role,full_name) VALUES (?,?,?,?)",
                (u, generate_password_hash(p), role, fn)
            )

    # пациенты
    if cur.execute("SELECT COUNT(*) FROM patients").fetchone()[0] == 0:
        patients = [
            ("Сидоров Пётр Алексеевич", "1985-03-12", "+7-900-111-22-33", "POL-001", "г. Краснодар, ул. Ленина, 5"),
            ("Кузнецова Мария Игоревна", "1992-07-25", "+7-900-222-33-44", "POL-002", "г. Краснодар, ул. Мира, 12"),
            ("Смирнов Олег Владимирович", "1978-11-03", "+7-900-333-44-55", "POL-003", "г. Краснодар, ул. Гагарина, 8"),
            ("Волкова Елена Дмитриевна", "2000-01-18", "+7-900-444-55-66", "POL-004", "г. Краснодар, ул. Пушкина, 3"),
        ]
        cur.executemany(
            "INSERT INTO patients(full_name,birth_date,phone,policy_number,address) VALUES (?,?,?,?,?)",
            patients
        )

    # врачи (привязка к пользователям)
    if cur.execute("SELECT COUNT(*) FROM doctors").fetchone()[0] == 0:
        u_iv = cur.execute("SELECT user_id FROM users WHERE username='doctor_ivanov'").fetchone()
        u_pe = cur.execute("SELECT user_id FROM users WHERE username='doctor_petrova'").fetchone()
        doctors = [
            (u_iv[0] if u_iv else None, "Иванов Иван Иванович", "Терапевт", "101", "+7-861-200-10-01"),
            (u_pe[0] if u_pe else None, "Петрова Анна Сергеевна", "Ортодонт", "102", "+7-861-200-10-02"),
            (None, "Соколов Дмитрий Олегович", "Хирург", "103", "+7-861-200-10-03"),
        ]
        cur.executemany(
            "INSERT INTO doctors(user_id,full_name,specialization,cabinet,phone) VALUES (?,?,?,?,?)",
            doctors
        )

    # услуги
    if cur.execute("SELECT COUNT(*) FROM services").fetchone()[0] == 0:
        services = [
            ("Профессиональная чистка", 2500.00, 40),
            ("Лечение кариеса (пломба)", 3500.00, 60),
            ("Удаление зуба", 5000.00, 45),
            ("Рентгеновский снимок", 800.00, 15),
            ("Установка брекетов", 35000.00, 90),
            ("Отбеливание", 12000.00, 60),
        ]
        cur.executemany(
            "INSERT INTO services(service_name,price,duration_min) VALUES (?,?,?)",
            services
        )

    # приёмы (даты относительно сегодня)
    if cur.execute("SELECT COUNT(*) FROM appointments").fetchone()[0] == 0:
        today = date.today()
        appts = [
            (1, 1, (today - timedelta(days=5)).strftime("%Y-%m-%d 10:00"), "завершён"),
            (2, 2, (today - timedelta(days=3)).strftime("%Y-%m-%d 12:30"), "завершён"),
            (3, 1, (today - timedelta(days=1)).strftime("%Y-%m-%d 09:00"), "завершён"),
            (4, 3, (today + timedelta(days=1)).strftime("%Y-%m-%d 15:00"), "запланирован"),
            (1, 2, (today + timedelta(days=2)).strftime("%Y-%m-%d 11:00"), "запланирован"),
        ]
        cur.executemany(
            "INSERT INTO appointments(patient_id,doctor_id,appointment_datetime,status) VALUES (?,?,?,?)",
            appts
        )

    # услуги к приёмам
    if cur.execute("SELECT COUNT(*) FROM appointment_services").fetchone()[0] == 0:
        link = [
            (1, 1, 1), (1, 4, 1),   # приём 1: чистка + рентген
            (2, 2, 1),               # приём 2: пломба
            (3, 3, 1), (3, 4, 1),   # приём 3: удаление + рентген
            (4, 5, 1),               # приём 4: брекеты
            (5, 1, 1),               # приём 5: чистка
        ]
        cur.executemany(
            "INSERT INTO appointment_services(appointment_id,service_id,quantity) VALUES (?,?,?)",
            link
        )

    # диагнозы
    if cur.execute("SELECT COUNT(*) FROM diagnoses").fetchone()[0] == 0:
        diags = [
            (1, 16, "Кариес поверхностный", "Пломбирование, полировка"),
            (2, 26, "Кариес средний", "Пломба светового отверждения"),
            (3, 38, "Периодонтит", "Удаление зуба, антисептик"),
        ]
        cur.executemany(
            "INSERT INTO diagnoses(appointment_id,tooth_number,diagnosis_text,treatment_note) VALUES (?,?,?,?)",
            diags
        )

    # оплаты
    if cur.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 0:
        pays = [
            (1, 3300.00, "карта"),
            (2, 3500.00, "наличные"),
            (3, 5800.00, "перевод"),
        ]
        for appt_id, amount, method in pays:
            cur.execute(
                "INSERT INTO payments(appointment_id,amount,method,payment_date) VALUES (?,?,?,?)",
                (appt_id, amount, method, date.today().strftime("%Y-%m-%d"))
            )

    db.commit()
    db.close()


# ============================================================
# АУТЕНТИФИКАЦИЯ / АВТОРИЗАЦИЯ
# ============================================================
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Сначала войдите в систему", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("user_id"):
                return redirect(url_for("login"))
            if session.get("role") not in roles:
                flash("Недостаточно прав для этого действия", "danger")
                return redirect(url_for("dashboard"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


# ============================================================
# HTML-ШАБЛОНЫ (inline)
# ============================================================
BASE_TPL = """
<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<title>{{ title }} — Стоматологическая клиника</title>
<style>
* { box-sizing: border-box; }
body {
    font-family: 'Segoe UI', Tahoma, Arial, sans-serif;
    margin: 0; background: #eef2f7; color: #1a2332;
}
nav {
    background: #0b3d6b; color: #fff; padding: 14px 32px;
    display: flex; justify-content: space-between; align-items: center;
    box-shadow: 0 2px 10px rgba(0,0,0,.15);
}
nav .brand { font-weight: 700; font-size: 18px; letter-spacing: .3px; }
nav .links a {
    color: #cfe3f7; text-decoration: none; margin-left: 22px;
    font-size: 14px; transition: color .2s;
}
nav .links a:hover { color: #fff; }
nav .user { font-size: 13px; color: #a9c6e3; }
.container { max-width: 1200px; margin: 30px auto; padding: 0 24px; }
h1 { color: #0b3d6b; font-size: 26px; margin-bottom: 20px; }
h2 { color: #0b3d6b; font-size: 20px; margin-top: 0; }
.card {
    background: #fff; border-radius: 12px; padding: 24px;
    box-shadow: 0 3px 15px rgba(11,61,107,.08); margin-bottom: 22px;
}
.flash { padding: 12px 18px; border-radius: 8px; margin-bottom: 16px; font-size: 14px; }
.flash.success { background: #e8f5e9; color: #1b5e20; border-left: 4px solid #2e7d32; }
.flash.warning { background: #fff4d6; color: #8a6500; border-left: 4px solid #b8860b; }
.flash.danger  { background: #fdecea; color: #b71c1c; border-left: 4px solid #c62828; }
table { width: 100%; border-collapse: collapse; margin-top: 8px; }
th, td { padding: 10px 12px; text-align: left; font-size: 14px; border-bottom: 1px solid #e3eaf2; }
th { background: #f7fbff; color: #0b3d6b; font-weight: 600; }
tr:hover td { background: #f7fbff; }
.btn {
    display: inline-block; padding: 9px 18px; border-radius: 8px;
    background: #0b3d6b; color: #fff; text-decoration: none; border: none;
    cursor: pointer; font-size: 14px; transition: background .2s;
}
.btn:hover { background: #082c4e; }
.btn-sm { padding: 6px 12px; font-size: 13px; }
.btn-danger { background: #c62828; }
.btn-danger:hover { background: #a01e1e; }
.btn-success { background: #2e7d32; }
.btn-success:hover { background: #1b5e20; }
input, select, textarea {
    width: 100%; padding: 10px 12px; border: 1px solid #c5d3e0;
    border-radius: 8px; font-size: 14px; font-family: inherit;
    margin-bottom: 14px; background: #fff;
}
input:focus, select:focus { outline: none; border-color: #0b3d6b; }
label { font-size: 13px; color: #5a6b80; font-weight: 600; display: block; margin-bottom: 5px; }
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0 20px; }
.form-grid .full { grid-column: 1 / -1; }
.stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 18px; margin-bottom: 22px; }
.stat {
    background: #fff; padding: 20px; border-radius: 12px;
    box-shadow: 0 3px 15px rgba(11,61,107,.08);
    border-left: 5px solid #0b3d6b;
}
.stat .num { font-size: 28px; font-weight: 700; color: #0b3d6b; }
.stat .lbl { font-size: 13px; color: #5a6b80; margin-top: 4px; }
.badge { padding: 3px 10px; border-radius: 12px; font-size: 12px; font-weight: 600; }
.badge-plan { background: #fff4d6; color: #8a6500; }
.badge-done { background: #e8f5e9; color: #1b5e20; }
.badge-cancel { background: #fdecea; color: #b71c1c; }
.login-wrap { max-width: 420px; margin: 80px auto; }
.footer { text-align: center; color: #8a9bb0; font-size: 12px; padding: 30px 0; }
</style>
</head>
<body>
{% if session.user_id %}
<nav>
  <div class="brand">🦷 Стоматологическая клиника</div>
  <div class="links">
    <a href="{{ url_for('dashboard') }}">Панель</a>
    <a href="{{ url_for('patients_list') }}">Пациенты</a>
    <a href="{{ url_for('appointments_list') }}">Приёмы</a>
    <a href="{{ url_for('services_list') }}">Услуги</a>
    <a href="{{ url_for('reports') }}">Отчёты</a>
    <span class="user">👤 {{ session.full_name }} ({{ session.role }})</span>
    <a href="{{ url_for('logout') }}">Выйти</a>
  </div>
</nav>
{% endif %}
<div class="container">
  {% with messages = get_flashed_messages(with_categories=true) %}
    {% if messages %}
      {% for cat, msg in messages %}
        <div class="flash {{ cat }}">{{ msg }}</div>
      {% endfor %}
    {% endif %}
  {% endwith %}
  {{ body|safe }}
</div>
<div class="footer">MVP — Учебная практика, тема №14, ИМСИТ</div>
</body>
</html>
"""


def render_page(title, body):
    return render_template_string(BASE_TPL, title=title, body=body)


# ============================================================
# МАРШРУТЫ: ВХОД / РЕГИСТРАЦИЯ / ВЫХОД
# ============================================================
LOGIN_TPL = """
<div class="login-wrap">
  <div class="card">
    <h2 style="text-align:center;">Вход в систему</h2>
    <p style="text-align:center; color:#5a6b80; font-size:13px;">
      Демо: <b>admin / admin123</b> или <b>doctor_ivanov / doc123</b>
    </p>
    <form method="post">
      <label>Логин</label>
      <input name="username" required autofocus>
      <label>Пароль</label>
      <input type="password" name="password" required>
      <button class="btn" style="width:100%; margin-top:8px;">Войти</button>
    </form>
    <p style="text-align:center; margin-top:16px; font-size:13px;">
      Нет аккаунта? <a href="{{ url_for('register') }}">Зарегистрироваться</a>
    </p>
  </div>
</div>
"""


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        db = get_db()
        u = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if not u or not check_password_hash(u["password_hash"], password):
            flash("Неверный логин или пароль", "danger")
            return render_page("Вход", render_template_string(LOGIN_TPL))
        session["user_id"] = u["user_id"]
        session["role"] = u["role"]
        session["full_name"] = u["full_name"]
        session["username"] = u["username"]
        flash(f"Добро пожаловать, {u['full_name']}!", "success")
        return redirect(url_for("dashboard"))
    return render_page("Вход", render_template_string(LOGIN_TPL))


REGISTER_TPL = """
<div class="login-wrap">
  <div class="card">
    <h2 style="text-align:center;">Регистрация</h2>
    <form method="post">
      <label>Логин (мин. 3 символа)</label>
      <input name="username" required minlength="3" pattern="[a-zA-Z0-9_]+">
      <label>ФИО</label>
      <input name="full_name" required minlength="5">
      <label>Роль</label>
      <select name="role">
        <option value="admin">Администратор</option>
        <option value="doctor">Врач</option>
      </select>
      <label>Пароль (мин. 6 символов)</label>
      <input type="password" name="password" required minlength="6">
      <label>Повторите пароль</label>
      <input type="password" name="password2" required minlength="6">
      <button class="btn" style="width:100%; margin-top:8px;">Создать аккаунт</button>
    </form>
    <p style="text-align:center; margin-top:16px; font-size:13px;">
      Уже есть аккаунт? <a href="{{ url_for('login') }}">Войти</a>
    </p>
  </div>
</div>
"""


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        full_name = request.form.get("full_name", "").strip()
        role = request.form.get("role", "admin")
        p1 = request.form.get("password", "")
        p2 = request.form.get("password2", "")

        errors = []
        if len(username) < 3:
            errors.append("Логин — минимум 3 символа")
        if len(full_name) < 5:
            errors.append("ФИО — минимум 5 символов")
        if role not in ("admin", "doctor"):
            errors.append("Неверная роль")
        if len(p1) < 6:
            errors.append("Пароль — минимум 6 символов")
        if p1 != p2:
            errors.append("Пароли не совпадают")

        db = get_db()
        if db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            errors.append("Логин уже занят")

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_page("Регистрация", render_template_string(REGISTER_TPL))

        db.execute(
            "INSERT INTO users(username,password_hash,role,full_name) VALUES (?,?,?,?)",
            (username, generate_password_hash(p1), role, full_name)
        )
        db.commit()
        flash("Аккаунт создан. Войдите.", "success")
        return redirect(url_for("login"))

    return render_page("Регистрация", render_template_string(REGISTER_TPL))


@app.route("/logout")
def logout():
    session.clear()
    flash("Вы вышли из системы", "success")
    return redirect(url_for("login"))


# ============================================================
# ПАНЕЛЬ
# ============================================================
@app.route("/")
@app.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    stats = {
        "patients": db.execute("SELECT COUNT(*) FROM patients").fetchone()[0],
        "appointments": db.execute("SELECT COUNT(*) FROM appointments").fetchone()[0],
        "services": db.execute("SELECT COUNT(*) FROM services").fetchone()[0],
        "revenue": db.execute("SELECT COALESCE(SUM(amount),0) FROM payments").fetchone()[0],
    }
    upcoming = db.execute("""
        SELECT a.appointment_id, p.full_name AS patient, d.full_name AS doctor,
               a.appointment_datetime, a.status
        FROM appointments a
        JOIN patients p ON p.patient_id = a.patient_id
        JOIN doctors  d ON d.doctor_id  = a.doctor_id
        WHERE a.status = 'запланирован'
        ORDER BY a.appointment_datetime
        LIMIT 5
    """).fetchall()

    rows = "".join(f"""
        <tr>
          <td>{r['appointment_id']}</td>
          <td>{r['patient']}</td>
          <td>{r['doctor']}</td>
          <td>{r['appointment_datetime']}</td>
          <td><span class="badge badge-plan">{r['status']}</span></td>
        </tr>
    """ for r in upcoming) or '<tr><td colspan="5" style="text-align:center;color:#8a9bb0;">Нет запланированных приёмов</td></tr>'

    body = f"""
    <h1>Панель управления</h1>
    <div class="stats">
      <div class="stat"><div class="num">{stats['patients']}</div><div class="lbl">Пациентов</div></div>
      <div class="stat"><div class="num">{stats['appointments']}</div><div class="lbl">Приёмов</div></div>
      <div class="stat"><div class="num">{stats['services']}</div><div class="lbl">Услуг</div></div>
      <div class="stat"><div class="num">{stats['revenue']:.0f} ₽</div><div class="lbl">Выручка</div></div>
    </div>
    <div class="card">
      <h2>Ближайшие приёмы</h2>
      <table>
        <tr><th>ID</th><th>Пациент</th><th>Врач</th><th>Дата и время</th><th>Статус</th></tr>
        {rows}
      </table>
    </div>
    """
    return render_page("Панель", body)


# ============================================================
# ПАЦИЕНТЫ
# ============================================================
@app.route("/patients")
@login_required
def patients_list():
    db = get_db()
    q = request.args.get("q", "").strip()
    if q:
        rows = db.execute(
            "SELECT * FROM patients WHERE full_name LIKE ? OR phone LIKE ? ORDER BY full_name",
            (f"%{q}%", f"%{q}%")
        ).fetchall()
    else:
        rows = db.execute("SELECT * FROM patients ORDER BY full_name").fetchall()

    trs = "".join(f"""
        <tr>
          <td>{r['patient_id']}</td>
          <td>{r['full_name']}</td>
          <td>{r['birth_date']}</td>
          <td>{r['phone'] or '—'}</td>
          <td>{r['policy_number'] or '—'}</td>
          <td>
            <a class="btn btn-sm btn-danger" href="{url_for('patient_delete', pid=r['patient_id'])}"
               onclick="return confirm('Удалить пациента?')">Удалить</a>
          </td>
        </tr>
    """ for r in rows)

    body = f"""
    <h1>Пациенты</h1>
    <div class="card">
      <form method="get" style="display:flex; gap:10px; margin-bottom:14px;">
        <input name="q" value="{q}" placeholder="Поиск по ФИО или телефону" style="margin:0;">
        <button class="btn" style="white-space:nowrap;">Найти</button>
      </form>
      <table>
        <tr><th>ID</th><th>ФИО</th><th>Дата рождения</th><th>Телефон</th><th>Полис</th><th></th></tr>
        {trs or '<tr><td colspan="6" style="text-align:center;color:#8a9bb0;">Пусто</td></tr>'}
      </table>
    </div>
    <div class="card">
      <h2>Добавить пациента</h2>
      <form method="post" action="{url_for('patient_create')}" class="form-grid">
        <div><label>ФИО *</label><input name="full_name" required></div>
        <div><label>Дата рождения *</label><input type="date" name="birth_date" required></div>
        <div><label>Телефон</label><input name="phone"></div>
        <div><label>Полис</label><input name="policy_number"></div>
        <div class="full"><label>Адрес</label><input name="address"></div>
        <div class="full"><button class="btn btn-success">Сохранить</button></div>
      </form>
    </div>
    """
    return render_page("Пациенты", body)


@app.route("/patients/create", methods=["POST"])
@login_required
def patient_create():
    db = get_db()
    try:
        db.execute(
            "INSERT INTO patients(full_name,birth_date,phone,policy_number,address) VALUES (?,?,?,?,?)",
            (
                request.form["full_name"].strip(),
                request.form["birth_date"],
                request.form.get("phone", "").strip() or None,
                request.form.get("policy_number", "").strip() or None,
                request.form.get("address", "").strip() or None,
            )
        )
        db.commit()
        flash("Пациент добавлен", "success")
    except sqlite3.IntegrityError as e:
        flash(f"Ошибка: {e}", "danger")
    return redirect(url_for("patients_list"))


@app.route("/patients/<int:pid>/delete")
@login_required
@role_required("admin")
def patient_delete(pid):
    db = get_db()
    try:
        db.execute("DELETE FROM patients WHERE patient_id=?", (pid,))
        db.commit()
        flash("Пациент удалён", "success")
    except sqlite3.IntegrityError:
        flash("Нельзя удалить: есть связанные приёмы", "danger")
    return redirect(url_for("patients_list"))


# ============================================================
# УСЛУГИ
# ============================================================
@app.route("/services")
@login_required
def services_list():
    db = get_db()
    rows = db.execute("SELECT * FROM services ORDER BY service_name").fetchall()
    trs = "".join(f"""
        <tr>
          <td>{r['service_id']}</td>
          <td>{r['service_name']}</td>
          <td>{r['price']:.2f} ₽</td>
          <td>{r['duration_min']} мин</td>
        </tr>
    """ for r in rows)
    body = f"""
    <h1>Услуги</h1>
    <div class="card">
      <table>
        <tr><th>ID</th><th>Название</th><th>Цена</th><th>Длительность</th></tr>
        {trs or '<tr><td colspan="4" style="text-align:center;color:#8a9bb0;">Пусто</td></tr>'}
      </table>
    </div>
    <div class="card">
      <h2>Добавить услугу</h2>
      <form method="post" action="{url_for('service_create')}" class="form-grid">
        <div><label>Название *</label><input name="service_name" required></div>
        <div><label>Цена, ₽ *</label><input type="number" step="0.01" min="0" name="price" required></div>
        <div><label>Длительность, мин *</label><input type="number" min="1" name="duration_min" required></div>
        <div class="full"><button class="btn btn-success">Сохранить</button></div>
      </form>
    </div>
    """
    return render_page("Услуги", body)


@app.route("/services/create", methods=["POST"])
@login_required
@role_required("admin")
def service_create():
    db = get_db()
    try:
        db.execute(
            "INSERT INTO services(service_name,price,duration_min) VALUES (?,?,?)",
            (request.form["service_name"].strip(),
             float(request.form["price"]),
             int(request.form["duration_min"]))
        )
        db.commit()
        flash("Услуга добавлена", "success")
    except Exception as e:
        flash(f"Ошибка: {e}", "danger")
    return redirect(url_for("services_list"))


# ============================================================
# ПРИЁМЫ
# ============================================================
@app.route("/appointments")
@login_required
def appointments_list():
    db = get_db()
    rows = db.execute("""
        SELECT a.appointment_id, a.appointment_datetime, a.status,
               p.full_name AS patient, d.full_name AS doctor
        FROM appointments a
        JOIN patients p ON p.patient_id = a.patient_id
        JOIN doctors  d ON d.doctor_id  = a.doctor_id
        ORDER BY a.appointment_datetime DESC
    """).fetchall()

    def badge(s):
        if s == "завершён": return f'<span class="badge badge-done">{s}</span>'
        if s == "отменён":  return f'<span class="badge badge-cancel">{s}</span>'
        return f'<span class="badge badge-plan">{s}</span>'

    trs = "".join(f"""
        <tr>
          <td>{r['appointment_id']}</td>
          <td>{r['patient']}</td>
          <td>{r['doctor']}</td>
          <td>{r['appointment_datetime']}</td>
          <td>{badge(r['status'])}</td>
          <td>
            <a class="btn btn-sm" href="{url_for('appointment_detail', aid=r['appointment_id'])}">Детали</a>
          </td>
        </tr>
    """ for r in rows)

    patients = db.execute("SELECT patient_id, full_name FROM patients ORDER BY full_name").fetchall()
    doctors  = db.execute("SELECT doctor_id, full_name FROM doctors ORDER BY full_name").fetchall()
    services = db.execute("SELECT service_id, service_name, price FROM services ORDER BY service_name").fetchall()

    p_opts = "".join(f'<option value="{p["patient_id"]}">{p["full_name"]}</option>' for p in patients)
    d_opts = "".join(f'<option value="{d["doctor_id"]}">{d["full_name"]}</option>' for d in doctors)
    s_opts = "".join(f'<option value="{s["service_id"]}">{s["service_name"]} — {s["price"]:.0f} ₽</option>' for s in services)

    body = f"""
    <h1>Приёмы</h1>
    <div class="card">
      <table>
        <tr><th>ID</th><th>Пациент</th><th>Врач</th><th>Дата и время</th><th>Статус</th><th></th></tr>
        {trs or '<tr><td colspan="6" style="text-align:center;color:#8a9bb0;">Пусто</td></tr>'}
      </table>
    </div>
    <div class="card">
      <h2>Записать на приём</h2>
      <form method="post" action="{url_for('appointment_create')}" class="form-grid">
        <div><label>Пациент *</label><select name="patient_id" required>{p_opts}</select></div>
        <div><label>Врач *</label><select name="doctor_id" required>{d_opts}</select></div>
        <div><label>Дата и время *</label><input type="datetime-local" name="appointment_datetime" required></div>
        <div><label>Услуга</label><select name="service_id"><option value="">— без услуги —</option>{s_opts}</select></div>
        <div class="full"><button class="btn btn-success">Создать приём</button></div>
      </form>
    </div>
    """
    return render_page("Приёмы", body)


@app.route("/appointments/create", methods=["POST"])
@login_required
def appointment_create():
    db = get_db()
    dt = request.form["appointment_datetime"].replace("T", " ")
    try:
        cur = db.execute(
            "INSERT INTO appointments(patient_id,doctor_id,appointment_datetime) VALUES (?,?,?)",
            (int(request.form["patient_id"]), int(request.form["doctor_id"]), dt)
        )
        appt_id = cur.lastrowid
        sid = request.form.get("service_id")
        if sid:
            db.execute(
                "INSERT INTO appointment_services(appointment_id,service_id) VALUES (?,?)",
                (appt_id, int(sid))
            )
        db.commit()
        flash("Приём создан", "success")
    except Exception as e:
        flash(f"Ошибка: {e}", "danger")
    return redirect(url_for("appointments_list"))


@app.route("/appointments/<int:aid>")
@login_required
def appointment_detail(aid):
    db = get_db()
    a = db.execute("""
        SELECT a.*, p.full_name AS patient, d.full_name AS doctor, d.specialization
        FROM appointments a
        JOIN patients p ON p.patient_id = a.patient_id
        JOIN doctors  d ON d.doctor_id  = a.doctor_id
        WHERE a.appointment_id=?
    """, (aid,)).fetchone()
    if not a:
        abort(404)

    svcs = db.execute("""
        SELECT s.service_name, s.price, aps.quantity
        FROM appointment_services aps
        JOIN services s ON s.service_id = aps.service_id
        WHERE aps.appointment_id=?
    """, (aid,)).fetchall()
    svc_rows = "".join(f"<tr><td>{s['service_name']}</td><td>{s['quantity']}</td><td>{s['price']:.2f} ₽</td></tr>" for s in svcs)
    svc_total = sum(s["price"] * s["quantity"] for s in svcs)

    diags = db.execute("SELECT * FROM diagnoses WHERE appointment_id=?", (aid,)).fetchall()
    diag_rows = "".join(f"<tr><td>{d['tooth_number'] or '—'}</td><td>{d['diagnosis_text']}</td><td>{d['treatment_note'] or '—'}</td></tr>" for d in diags)

    pays = db.execute("SELECT * FROM payments WHERE appointment_id=?", (aid,)).fetchall()
    pay_rows = "".join(f"<tr><td>{p['payment_date']}</td><td>{p['amount']:.2f} ₽</td><td>{p['method']}</td></tr>" for p in pays)
    pay_total = sum(p["amount"] for p in pays)

    # действия
    actions = ""
    if a["status"] == "запланирован":
        actions = f"""
        <a class="btn btn-success" href="{url_for('appointment_status', aid=aid, st='завершён')}">Завершить</a>
        <a class="btn btn-danger" href="{url_for('appointment_status', aid=aid, st='отменён')}" onclick="return confirm('Отменить приём?')">Отменить</a>
        """
    actions += f' <a class="btn" href="{url_for("appointments_list")}">Назад</a>'

    body = f"""
    <h1>Приём №{aid}</h1>
    <div class="card">
      <p><b>Пациент:</b> {a['patient']}</p>
      <p><b>Врач:</b> {a['doctor']} ({a['specialization']})</p>
      <p><b>Дата и время:</b> {a['appointment_datetime']}</p>
      <p><b>Статус:</b> {a['status']}</p>
      <div style="margin-top:14px;">{actions}</div>
    </div>
    <div class="card">
      <h2>Услуги на приёме</h2>
      <table>
        <tr><th>Услуга</th><th>Кол-во</th><th>Цена</th></tr>
        {svc_rows or '<tr><td colspan="3" style="text-align:center;color:#8a9bb0;">Нет услуг</td></tr>'}
        <tr style="font-weight:700;"><td colspan="2">Итого</td><td>{svc_total:.2f} ₽</td></tr>
      </table>
    </div>
    <div class="card">
      <h2>Диагнозы</h2>
      <table>
        <tr><th>Зуб</th><th>Диагноз</th><th>Лечение</th></tr>
        {diag_rows or '<tr><td colspan="3" style="text-align:center;color:#8a9bb0;">Нет диагнозов</td></tr>'}
      </table>
    </div>
    <div class="card">
      <h2>Оплаты</h2>
      <table>
        <tr><th>Дата</th><th>Сумма</th><th>Способ</th></tr>
        {pay_rows or '<tr><td colspan="3" style="text-align:center;color:#8a9bb0;">Нет оплат</td></tr>'}
        <tr style="font-weight:700;"><td colspan="2">Итого</td><td>{pay_total:.2f} ₽</td></tr>
      </table>
      <form method="post" action="{url_for('payment_create', aid=aid)}" class="form-grid" style="margin-top:16px;">
        <div><label>Сумма, ₽ *</label><input type="number" step="0.01" min="0.01" name="amount" required></div>
        <div><label>Способ *</label>
          <select name="method" required>
            <option value="наличные">Наличные</option>
            <option value="карта">Карта</option>
            <option value="перевод">Перевод</option>
          </select>
        </div>
        <div class="full"><button class="btn btn-success">Добавить оплату</button></div>
      </form>
    </div>
    """
    return render_page(f"Приём №{aid}", body)


@app.route("/appointments/<int:aid>/status/<st>")
@login_required
def appointment_status(aid, st):
    if st not in ("завершён", "отменён"):
        abort(400)
    db = get_db()
    db.execute("UPDATE appointments SET status=? WHERE appointment_id=?", (st, aid))
    db.commit()
    flash(f"Статус изменён на «{st}»", "success")
    return redirect(url_for("appointment_detail", aid=aid))


@app.route("/appointments/<int:aid>/payment", methods=["POST"])
@login_required
def payment_create(aid):
    db = get_db()
    try:
        db.execute(
            "INSERT INTO payments(appointment_id,amount,method) VALUES (?,?,?)",
            (aid, float(request.form["amount"]), request.form["method"])
        )
        db.commit()
        flash("Оплата добавлена", "success")
    except Exception as e:
        flash(f"Ошибка: {e}", "danger")
    return redirect(url_for("appointment_detail", aid=aid))


# ============================================================
# ОТЧЁТЫ
# ============================================================
@app.route("/reports")
@login_required
def reports():
    db = get_db()

    # 1. Выручка по врачам
    by_doctor = db.execute("""
        SELECT d.full_name, COUNT(DISTINCT a.appointment_id) AS appts,
               COALESCE(SUM(p.amount),0) AS revenue
        FROM doctors d
        LEFT JOIN appointments a ON a.doctor_id = d.doctor_id
        LEFT JOIN payments p ON p.appointment_id = a.appointment_id
        GROUP BY d.doctor_id
        ORDER BY revenue DESC
    """).fetchall()

    # 2. Топ услуг
    top_services = db.execute("""
        SELECT s.service_name, COUNT(aps.appointment_id) AS cnt,
               SUM(s.price * aps.quantity) AS total
        FROM services s
        LEFT JOIN appointment_services aps ON aps.service_id = s.service_id
        GROUP BY s.service_id
        ORDER BY cnt DESC
    """).fetchall()

    # 3. Оплаты по способам
    by_method = db.execute("""
        SELECT method, COUNT(*) AS cnt, SUM(amount) AS total
        FROM payments GROUP BY method ORDER BY total DESC
    """).fetchall()

    d_rows = "".join(f"<tr><td>{r['full_name']}</td><td>{r['appts']}</td><td>{r['revenue']:.2f} ₽</td></tr>" for r in by_doctor)
    s_rows = "".join(f"<tr><td>{r['service_name']}</td><td>{r['cnt']}</td><td>{(r['total'] or 0):.2f} ₽</td></tr>" for r in top_services)
    m_rows = "".join(f"<tr><td>{r['method']}</td><td>{r['cnt']}</td><td>{r['total']:.2f} ₽</td></tr>" for r in by_method)

    body = f"""
    <h1>Отчёты</h1>
    <div class="card">
      <h2>Выручка по врачам</h2>
      <table>
        <tr><th>Врач</th><th>Приёмов</th><th>Выручка</th></tr>
        {d_rows or '<tr><td colspan="3" style="text-align:center;color:#8a9bb0;">Нет данных</td></tr>'}
      </table>
    </div>
    <div class="card">
      <h2>Популярность услуг</h2>
      <table>
        <tr><th>Услуга</th><th>Раз оказана</th><th>Сумма</th></tr>
        {s_rows or '<tr><td colspan="3" style="text-align:center;color:#8a9bb0;">Нет данных</td></tr>'}
      </table>
    </div>
    <div class="card">
      <h2>Оплаты по способам</h2>
      <table>
        <tr><th>Способ</th><th>Кол-во</th><th>Сумма</th></tr>
        {m_rows or '<tr><td colspan="3" style="text-align:center;color:#8a9bb0;">Нет данных</td></tr>'}
      </table>
    </div>
    """
    return render_page("Отчёты", body)


# ============================================================
# ЗАПУСК
# ============================================================
if __name__ == "__main__":
    if not os.path.exists(DB_PATH):
        print("🛠  Создаю базу данных и засеиваю тестовыми данными...")
        init_db()
        print("✅ База готова:", DB_PATH)
    else:
        print("✅ База уже существует:", DB_PATH)
    print("\n🔑 Демо-доступ:")
    print("   admin / admin123       (администратор)")
    print("   doctor_ivanov / doc123 (врач)")
    print("   doctor_petrova / doc123 (врач)")
    print("\n🌐 Открой: http://127.0.0.1:5000\n")
    app.run(debug=True, host="127.0.0.1", port=5000)
