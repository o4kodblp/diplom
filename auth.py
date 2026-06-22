# -*- coding: utf-8 -*-
"""
Blueprint аутентификации: регистрация, вход, выход.
"""

from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user

from models import db, User
from forms import RegisterForm, LoginForm

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Регистрация нового клиента."""
    # Если уже залогинен — отправляем на главную
    if current_user.is_authenticated:
        return redirect(url_for("client.index"))

    form = RegisterForm()
    if form.validate_on_submit():
        # Проверяем, что email ещё не занят
        existing = User.query.filter_by(email=form.email.data.lower().strip()).first()
        if existing:
            flash("Пользователь с таким email уже существует.", "danger")
            return render_template("auth/register.html", form=form)

        user = User(
            email=form.email.data.lower().strip(),
            name=form.name.data.strip(),
            phone=(form.phone.data or "").strip() or None,
            role="client",
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()

        flash("Регистрация прошла успешно. Войдите в систему.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Вход по email + пароль."""
    if current_user.is_authenticated:
        return redirect(url_for("client.index"))

    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.lower().strip()).first()
        if user is None or not user.check_password(form.password.data):
            flash("Неверный email или пароль.", "danger")
            return render_template("auth/login.html", form=form)

        login_user(user, remember=form.remember.data)
        flash(f"Добро пожаловать, {user.name or user.email}!", "success")

        # Поддерживаем редирект на ?next=...
        next_page = request.args.get("next")
        if next_page and next_page.startswith("/"):
            return redirect(next_page)

        # Админа отправляем в админку
        if user.is_admin:
            return redirect(url_for("admin.dashboard"))
        return redirect(url_for("client.index"))

    return render_template("auth/login.html", form=form)


@auth_bp.route("/logout")
@login_required
def logout():
    """Выход."""
    logout_user()
    flash("Вы вышли из системы.", "info")
    return redirect(url_for("client.index"))
