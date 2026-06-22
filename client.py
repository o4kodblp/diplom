# -*- coding: utf-8 -*-
"""
Blueprint клиентской части:
- главная страница
- список услуг
- создание заявки
- "мои заявки"
- отмена заявки
- личный кабинет (профиль, аватар, пароль, сохранённые авто)
"""

import os
import uuid
from datetime import date as date_cls

from flask import (
    Blueprint, render_template, redirect, url_for, flash,
    request, current_app, abort,
)
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename

from models import db, Service, WorkingSlot, Order, Review, Car
from forms import (
    OrderForm, ReviewForm, ProfileEditForm, PasswordChangeForm, CarForm,
    ALLOWED_AVATAR_EXTENSIONS,
)

client_bp = Blueprint("client", __name__)


# ----- Утилиты для аватарок -----

def _avatars_dir() -> str:
    """Папка для сохранения аватарок. Создаётся при первом обращении."""
    path = os.path.join(current_app.root_path, "static", "uploads", "avatars")
    os.makedirs(path, exist_ok=True)
    return path


def _delete_avatar_file(filename: str) -> None:
    """Удалить файл аватарки из static/uploads/avatars (если он существует)."""
    if not filename:
        return
    path = os.path.join(_avatars_dir(), filename)
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        # Не критично — если не получилось удалить, просто игнорируем
        pass


@client_bp.route("/")
def index():
    """Главная страница: краткая информация + ссылки."""
    # Покажем первые несколько активных услуг
    services = Service.query.filter_by(is_active=True).order_by(Service.name).limit(4).all()
    return render_template("index.html", services=services)


@client_bp.route("/services")
def services():
    """Список всех активных услуг."""
    items = Service.query.filter_by(is_active=True).order_by(Service.name).all()
    return render_template("client/services.html", services=items)


@client_bp.route("/orders/new", methods=["GET", "POST"])
@login_required
def new_order():
    """Создание новой заявки клиентом."""
    form = OrderForm()

    # Подгружаем активные услуги в выпадающий список
    active_services = Service.query.filter_by(is_active=True).order_by(Service.name).all()
    form.service_id.choices = [(s.id, f"{s.name} — от {s.price:.0f} ₽") for s in active_services]

    # Сохранённые авто пользователя — для выбора из выпадающего списка
    user_cars = Car.query.filter_by(user_id=current_user.id).order_by(Car.brand, Car.model).all()
    form.saved_car_id.choices = [(0, "— Ввести данные вручную —")] + [
        (c.id, c.display_name) for c in user_cars
    ]

    # Если услуги нет, ничего не выйдет
    if not active_services:
        flash("Сейчас нет доступных услуг. Загляните позже.", "warning")
        return redirect(url_for("client.services"))

    # Если в URL передали ?service_id=… (например, из карточки услуги), подставим
    requested_service = request.args.get("service_id", type=int)
    if requested_service and request.method == "GET":
        if any(s.id == requested_service for s in active_services):
            form.service_id.data = requested_service

    # Если передан ?car_id=… (например, со страницы "Мои авто"), подставим
    requested_car = request.args.get("car_id", type=int)
    if requested_car and request.method == "GET":
        car = next((c for c in user_cars if c.id == requested_car), None)
        if car:
            form.saved_car_id.data = car.id
            form.car_brand.data = car.brand
            form.car_model.data = car.model
            form.car_number.data = car.number or ""

    # По умолчанию дата = сегодня (но не в прошлом при сабмите)
    if request.method == "GET" and form.date.data is None:
        form.date.data = date_cls.today()

    if form.validate_on_submit():
        # Если выбрано сохранённое авто — берём его данные (на случай, если поля
        # были перетёрты или скрыты JS-ом в шаблоне).
        chosen_car = None
        if form.saved_car_id.data:
            chosen_car = next((c for c in user_cars if c.id == form.saved_car_id.data), None)

        if chosen_car:
            car_brand = chosen_car.brand
            car_model = chosen_car.model
            car_number = chosen_car.number
        else:
            car_brand = form.car_brand.data.strip()
            car_model = form.car_model.data.strip()
            car_number = (form.car_number.data or "").strip() or None

        # Проверяем выбранный слот
        slot = WorkingSlot.query.get(form.slot_id.data)
        if slot is None:
            flash("Выбранный слот не найден. Попробуйте ещё раз.", "danger")
            return render_template("client/new_order.html", form=form)
        if slot.is_blocked or slot.is_in_past or not slot.is_free:
            flash("Это время уже недоступно. Выберите другое.", "danger")
            return render_template("client/new_order.html", form=form)
        # Слот должен совпадать с выбранной датой (на всякий случай)
        if slot.date != form.date.data:
            flash("Слот не соответствует выбранной дате.", "danger")
            return render_template("client/new_order.html", form=form)

        order = Order(
            user_id=current_user.id,
            service_id=form.service_id.data,
            slot_id=slot.id,
            car_brand=car_brand,
            car_model=car_model,
            car_number=car_number,
            comment=(form.comment.data or "").strip() or None,
            status="new",
        )
        db.session.add(order)
        db.session.commit()
        flash("Заявка успешно создана. Ожидайте подтверждения.", "success")
        return redirect(url_for("client.my_orders"))

    return render_template("client/new_order.html", form=form)


@client_bp.route("/orders")
@login_required
def my_orders():
    """
    Список заявок текущего клиента.
    Поддерживает фильтр ?tab=active / completed / all (по умолчанию all).
    «Активные» = всё, кроме completed и cancelled.
    «Завершённые» = completed + cancelled.
    """
    tab = request.args.get("tab", "all")
    base_q = Order.query.filter_by(user_id=current_user.id)

    if tab == "active":
        filtered = base_q.filter(~Order.status.in_(["completed", "cancelled"]))
    elif tab == "completed":
        filtered = base_q.filter(Order.status.in_(["completed", "cancelled"]))
    else:
        filtered = base_q
        tab = "all"

    orders = filtered.order_by(Order.created_at.desc()).all()

    # Счётчики для вкладок
    all_orders = base_q.all()
    counts = {
        "all": len(all_orders),
        "active": sum(1 for o in all_orders if o.status not in ("completed", "cancelled")),
        "completed": sum(1 for o in all_orders if o.status in ("completed", "cancelled")),
    }

    return render_template(
        "client/my_orders.html",
        orders=orders,
        tab=tab,
        counts=counts,
    )


@client_bp.route("/reviews", methods=["GET", "POST"])
def reviews():
    """
    Страница отзывов: список всех отзывов + форма добавления.
    Читать отзывы могут все; оставить — только авторизованные клиенты.
    """
    form = ReviewForm()
    # POST принимаем только от авторизованного клиента (не админа).
    if form.validate_on_submit():
        if not current_user.is_authenticated:
            flash("Чтобы оставить отзыв, войдите или зарегистрируйтесь.", "warning")
            return redirect(url_for("auth.login"))
        if current_user.is_admin:
            flash("Администратор не может оставлять отзывы.", "warning")
            return redirect(url_for("client.reviews"))

        review = Review(
            user_id=current_user.id,
            author_name=(current_user.name or current_user.email),
            rating=form.rating.data,
            text=form.text.data.strip(),
        )
        db.session.add(review)
        db.session.commit()
        flash("Спасибо за отзыв!", "success")
        return redirect(url_for("client.reviews"))

    items = Review.query.order_by(Review.created_at.desc()).all()
    # Средняя оценка (для шапки страницы)
    if items:
        avg_rating = round(sum(r.rating for r in items) / len(items), 1)
    else:
        avg_rating = None
    return render_template(
        "client/reviews.html",
        reviews=items,
        form=form,
        avg_rating=avg_rating,
    )


@client_bp.route("/orders/<int:order_id>/cancel", methods=["POST"])
@login_required
def cancel_order(order_id: int):
    """Отмена заявки клиентом (если ещё можно)."""
    order = Order.query.get_or_404(order_id)
    # Чужие заявки отменять нельзя
    if order.user_id != current_user.id:
        flash("Это не ваша заявка.", "danger")
        return redirect(url_for("client.my_orders"))

    if not order.can_be_cancelled:
        flash("Эту заявку уже нельзя отменить.", "warning")
        return redirect(url_for("client.my_orders"))

    order.status = "cancelled"
    db.session.commit()
    flash("Заявка отменена.", "info")
    return redirect(url_for("client.my_orders"))


# ============== ЛИЧНЫЙ КАБИНЕТ ==============

@client_bp.route("/profile")
@login_required
def profile():
    """
    Главная страница личного кабинета: краткая сводка о клиенте,
    последние заявки и сохранённые авто.
    Админу здесь делать нечего — отправляем в админку.
    """
    if current_user.is_admin:
        return redirect(url_for("admin.dashboard"))

    user_orders = (
        Order.query
        .filter_by(user_id=current_user.id)
        .order_by(Order.created_at.desc())
        .all()
    )
    cars = (
        Car.query
        .filter_by(user_id=current_user.id)
        .order_by(Car.brand, Car.model)
        .all()
    )
    stats = {
        "orders_total": len(user_orders),
        "orders_active": sum(1 for o in user_orders if o.status not in ("completed", "cancelled")),
        "orders_completed": sum(1 for o in user_orders if o.status == "completed"),
        "cars_total": len(cars),
    }
    return render_template(
        "client/profile.html",
        recent_orders=user_orders[:5],
        cars=cars,
        stats=stats,
    )


@client_bp.route("/profile/edit", methods=["GET", "POST"])
@login_required
def profile_edit():
    """Редактирование профиля: имя, телефон, аватар."""
    if current_user.is_admin:
        return redirect(url_for("admin.dashboard"))

    form = ProfileEditForm()

    if request.method == "GET":
        # Подставляем текущие значения
        form.name.data = current_user.name
        form.phone.data = current_user.phone

    if form.validate_on_submit():
        current_user.name = form.name.data.strip()
        current_user.phone = (form.phone.data or "").strip() or None

        # Удаление текущего аватара (если попросили)
        if form.remove_avatar.data and current_user.avatar_filename:
            _delete_avatar_file(current_user.avatar_filename)
            current_user.avatar_filename = None

        # Загрузка нового аватара (если выбрали файл)
        file = form.avatar.data
        if file and getattr(file, "filename", ""):
            ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
            if ext not in ALLOWED_AVATAR_EXTENSIONS:
                flash("Неподдерживаемый формат изображения.", "danger")
                return render_template("client/profile_edit.html", form=form)
            # Имя файла = uuid + расширение. Имя пользователя в имя файла не кладём,
            # чтобы не зависеть от кириллицы и не раскрывать email.
            safe_ext = secure_filename(ext) or "jpg"
            new_filename = f"user{current_user.id}_{uuid.uuid4().hex}.{safe_ext}"
            file.save(os.path.join(_avatars_dir(), new_filename))
            # Удаляем старый файл, если он был
            if current_user.avatar_filename:
                _delete_avatar_file(current_user.avatar_filename)
            current_user.avatar_filename = new_filename

        db.session.commit()
        flash("Профиль сохранён.", "success")
        return redirect(url_for("client.profile"))

    return render_template("client/profile_edit.html", form=form)


@client_bp.route("/profile/password", methods=["GET", "POST"])
@login_required
def profile_password():
    """Смена пароля."""
    if current_user.is_admin:
        return redirect(url_for("admin.dashboard"))

    form = PasswordChangeForm()
    if form.validate_on_submit():
        if not current_user.check_password(form.current_password.data):
            flash("Текущий пароль введён неверно.", "danger")
            return render_template("client/password.html", form=form)
        current_user.set_password(form.new_password.data)
        db.session.commit()
        flash("Пароль успешно изменён.", "success")
        return redirect(url_for("client.profile"))
    return render_template("client/password.html", form=form)


# ----- Сохранённые авто -----

@client_bp.route("/profile/cars")
@login_required
def cars_list():
    """Список сохранённых авто клиента."""
    if current_user.is_admin:
        return redirect(url_for("admin.dashboard"))
    cars = (
        Car.query
        .filter_by(user_id=current_user.id)
        .order_by(Car.brand, Car.model)
        .all()
    )
    return render_template("client/cars.html", cars=cars)


@client_bp.route("/profile/cars/new", methods=["GET", "POST"])
@login_required
def car_new():
    """Добавление нового авто."""
    if current_user.is_admin:
        return redirect(url_for("admin.dashboard"))
    form = CarForm()
    if form.validate_on_submit():
        car = Car(
            user_id=current_user.id,
            brand=form.brand.data.strip(),
            model=form.model.data.strip(),
            number=(form.number.data or "").strip() or None,
            note=(form.note.data or "").strip() or None,
        )
        db.session.add(car)
        db.session.commit()
        flash("Авто добавлено.", "success")
        return redirect(url_for("client.cars_list"))
    return render_template("client/car_form.html", form=form, car=None)


@client_bp.route("/profile/cars/<int:car_id>/edit", methods=["GET", "POST"])
@login_required
def car_edit(car_id: int):
    """Редактирование авто."""
    car = Car.query.get_or_404(car_id)
    if car.user_id != current_user.id:
        abort(403)

    form = CarForm(obj=car)
    if form.validate_on_submit():
        car.brand = form.brand.data.strip()
        car.model = form.model.data.strip()
        car.number = (form.number.data or "").strip() or None
        car.note = (form.note.data or "").strip() or None
        db.session.commit()
        flash("Авто обновлено.", "success")
        return redirect(url_for("client.cars_list"))
    return render_template("client/car_form.html", form=form, car=car)


@client_bp.route("/profile/cars/<int:car_id>/delete", methods=["POST"])
@login_required
def car_delete(car_id: int):
    """Удаление сохранённого авто."""
    car = Car.query.get_or_404(car_id)
    if car.user_id != current_user.id:
        abort(403)
    db.session.delete(car)
    db.session.commit()
    flash("Авто удалено.", "info")
    return redirect(url_for("client.cars_list"))
