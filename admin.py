# -*- coding: utf-8 -*-
"""
Blueprint админ-панели.

Доступ — только для пользователей с role='admin'.
"""

from datetime import date as date_cls, timedelta
from functools import wraps
from collections import Counter

from flask import Blueprint, render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user
from sqlalchemy import func

from models import db, User, Service, WorkingSlot, Order, Review, ORDER_STATUSES, ORDER_STATUS_LABELS
from forms import ServiceForm, SlotForm, OrderAdminForm


# Русские названия дней недели и месяцев (родительный падеж) — для приветствия в админке.
_WEEKDAYS_RU = [
    "Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье",
]
_MONTHS_RU_GENITIVE = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]


def _format_date_ru(d) -> str:
    """Возвращает строку вида «Понедельник, 25 мая 2026 г.»."""
    return f"{_WEEKDAYS_RU[d.weekday()]}, {d.day} {_MONTHS_RU_GENITIVE[d.month - 1]} {d.year} г."

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


# ---------- Декоратор: только для админа ----------
def admin_required(view):
    """Пускаем только пользователей с role='admin'."""
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapper


# ============== ГЛАВНАЯ АДМИНКИ ==============

@admin_bp.route("/")
@admin_required
def dashboard():
    """
    Дашборд — операционный экран администратора:
    что делать сегодня, какие заявки требуют внимания, что в работе.
    Все агрегаты/графики живут на странице /admin/stats — здесь только actionable-данные.
    """
    today = date_cls.today()
    tomorrow = today + timedelta(days=1)

    # ---- Расписание на сегодня: слоты + заявки на них ----
    today_slots = (
        WorkingSlot.query
        .filter(WorkingSlot.date == today)
        .order_by(WorkingSlot.start_time)
        .all()
    )

    # ---- Сводка по сегодняшним заявкам (для chip-ов в шапке) ----
    today_orders_all = (
        Order.query.join(WorkingSlot)
        .filter(WorkingSlot.date == today, Order.status != "cancelled")
        .all()
    )
    today_counts = {
        "total":       len(today_orders_all),
        "new":         sum(1 for o in today_orders_all if o.status == "new"),
        "accepted":    sum(1 for o in today_orders_all if o.status == "accepted"),
        "in_progress": sum(1 for o in today_orders_all if o.status == "in_progress"),
        "ready":       sum(1 for o in today_orders_all if o.status == "ready"),
        "completed":   sum(1 for o in today_orders_all if o.status == "completed"),
    }

    tomorrow_orders_count = (
        Order.query.join(WorkingSlot)
        .filter(WorkingSlot.date == tomorrow, Order.status != "cancelled")
        .count()
    )

    # ---- Требуют внимания: новые заявки в порядке поступления ----
    new_orders = (
        Order.query
        .filter(Order.status == "new")
        .order_by(Order.created_at.asc())
        .limit(6)
        .all()
    )

    # ---- В работе ----
    in_progress_orders = (
        Order.query
        .filter(Order.status == "in_progress")
        .order_by(Order.updated_at.desc())
        .limit(5)
        .all()
    )

    # ---- Готовы к выдаче ----
    ready_orders = (
        Order.query
        .filter(Order.status == "ready")
        .order_by(Order.updated_at.desc())
        .limit(5)
        .all()
    )

    # ---- Последние зарегистрировавшиеся клиенты ----
    recent_clients = (
        User.query
        .filter_by(role="client")
        .order_by(User.created_at.desc())
        .limit(5)
        .all()
    )

    # ---- Последний отзыв ----
    latest_review = (
        Review.query
        .order_by(Review.created_at.desc())
        .first()
    )

    return render_template(
        "admin/dashboard.html",
        admin_name=current_user.name or "Администратор",
        today_str=_format_date_ru(today),
        today=today,
        tomorrow=tomorrow,
        today_slots=today_slots,
        today_counts=today_counts,
        tomorrow_orders_count=tomorrow_orders_count,
        new_orders=new_orders,
        in_progress_orders=in_progress_orders,
        ready_orders=ready_orders,
        recent_clients=recent_clients,
        latest_review=latest_review,
    )


@admin_bp.route("/orders/<int:order_id>/quick_accept", methods=["POST"])
@admin_required
def order_quick_accept(order_id: int):
    """Одно-кликовое принятие новой заявки прямо с дашборда."""
    order = Order.query.get_or_404(order_id)
    if order.status != "new":
        flash("Эту заявку уже нельзя принять (статус изменился).", "warning")
    else:
        order.status = "accepted"
        db.session.commit()
        flash(f"Заявка №{order.id} принята.", "success")
    # Возвращаемся туда, откуда пришли (по умолчанию — на дашборд).
    next_url = request.form.get("next") or url_for("admin.dashboard")
    return redirect(next_url)


# ============== ЗАЯВКИ ==============

@admin_bp.route("/orders")
@admin_required
def orders_list():
    """Список заявок с фильтрами по статусу и дате."""
    status_filter = request.args.get("status", "").strip()
    date_filter = request.args.get("date", "").strip()

    query = Order.query.join(WorkingSlot)
    if status_filter:
        query = query.filter(Order.status == status_filter)
    if date_filter:
        try:
            d = date_cls.fromisoformat(date_filter)
            query = query.filter(WorkingSlot.date == d)
        except ValueError:
            flash("Неверный формат даты.", "warning")

    orders = query.order_by(WorkingSlot.date.desc(), WorkingSlot.start_time.desc()).all()

    return render_template(
        "admin/orders.html",
        orders=orders,
        statuses=ORDER_STATUSES,
        status_filter=status_filter,
        date_filter=date_filter,
    )


@admin_bp.route("/orders/<int:order_id>", methods=["GET", "POST"])
@admin_required
def order_detail(order_id: int):
    """Просмотр и редактирование заявки админом."""
    order = Order.query.get_or_404(order_id)
    form = OrderAdminForm(obj=order)
    form.status.choices = ORDER_STATUSES

    if form.validate_on_submit():
        order.status = form.status.data
        order.master = (form.master.data or "").strip() or None
        db.session.commit()
        flash("Заявка обновлена.", "success")
        return redirect(url_for("admin.order_detail", order_id=order.id))

    return render_template("admin/order_detail.html", order=order, form=form)


@admin_bp.route("/orders/<int:order_id>/delete", methods=["POST"])
@admin_required
def order_delete(order_id: int):
    """Удаление заявки."""
    order = Order.query.get_or_404(order_id)
    db.session.delete(order)
    db.session.commit()
    flash("Заявка удалена.", "info")
    return redirect(url_for("admin.orders_list"))


# ============== УСЛУГИ ==============

@admin_bp.route("/services")
@admin_required
def services_list():
    items = Service.query.order_by(Service.name).all()
    return render_template("admin/services.html", services=items)


@admin_bp.route("/services/new", methods=["GET", "POST"])
@admin_required
def service_new():
    form = ServiceForm()
    if form.validate_on_submit():
        service = Service(
            name=form.name.data.strip(),
            description=(form.description.data or "").strip() or None,
            price=form.price.data,
            is_active=form.is_active.data,
        )
        db.session.add(service)
        db.session.commit()
        flash("Услуга создана.", "success")
        return redirect(url_for("admin.services_list"))
    return render_template("admin/service_form.html", form=form, title="Новая услуга")


@admin_bp.route("/services/<int:service_id>/edit", methods=["GET", "POST"])
@admin_required
def service_edit(service_id: int):
    service = Service.query.get_or_404(service_id)
    form = ServiceForm(obj=service)
    if form.validate_on_submit():
        service.name = form.name.data.strip()
        service.description = (form.description.data or "").strip() or None
        service.price = form.price.data
        service.is_active = form.is_active.data
        db.session.commit()
        flash("Услуга обновлена.", "success")
        return redirect(url_for("admin.services_list"))
    return render_template("admin/service_form.html", form=form, title="Редактирование услуги")


@admin_bp.route("/services/<int:service_id>/delete", methods=["POST"])
@admin_required
def service_delete(service_id: int):
    service = Service.query.get_or_404(service_id)
    # Если по услуге уже есть заявки — лучше деактивировать, а не удалять
    if service.orders:
        service.is_active = False
        db.session.commit()
        flash("По услуге есть заявки — она была деактивирована, а не удалена.", "info")
    else:
        db.session.delete(service)
        db.session.commit()
        flash("Услуга удалена.", "info")
    return redirect(url_for("admin.services_list"))


# ============== СЛОТЫ ==============

@admin_bp.route("/slots")
@admin_required
def slots_list():
    """Список слотов на ближайшие 30 дней (и прошлые тоже доступны через фильтр)."""
    show_past = request.args.get("past") == "1"
    query = WorkingSlot.query
    if not show_past:
        query = query.filter(WorkingSlot.date >= date_cls.today())
    slots = query.order_by(WorkingSlot.date, WorkingSlot.start_time).all()
    return render_template("admin/slots.html", slots=slots, show_past=show_past)


@admin_bp.route("/slots/new", methods=["GET", "POST"])
@admin_required
def slot_new():
    form = SlotForm()
    if form.validate_on_submit():
        # Проверим, что нет точного дубликата
        existing = WorkingSlot.query.filter_by(
            date=form.date.data, start_time=form.start_time.data
        ).first()
        if existing:
            flash("Слот на эту дату и время уже существует.", "warning")
            return render_template("admin/slot_form.html", form=form, title="Новый слот")

        slot = WorkingSlot(
            date=form.date.data,
            start_time=form.start_time.data,
            duration_minutes=form.duration_minutes.data,
            max_orders=form.max_orders.data,
            is_blocked=form.is_blocked.data,
        )
        db.session.add(slot)
        db.session.commit()
        flash("Слот создан.", "success")
        return redirect(url_for("admin.slots_list"))
    return render_template("admin/slot_form.html", form=form, title="Новый слот")


@admin_bp.route("/slots/<int:slot_id>/edit", methods=["GET", "POST"])
@admin_required
def slot_edit(slot_id: int):
    slot = WorkingSlot.query.get_or_404(slot_id)
    form = SlotForm(obj=slot)
    if form.validate_on_submit():
        slot.date = form.date.data
        slot.start_time = form.start_time.data
        slot.duration_minutes = form.duration_minutes.data
        slot.max_orders = form.max_orders.data
        slot.is_blocked = form.is_blocked.data
        db.session.commit()
        flash("Слот обновлён.", "success")
        return redirect(url_for("admin.slots_list"))
    return render_template("admin/slot_form.html", form=form, title="Редактирование слота")


@admin_bp.route("/slots/<int:slot_id>/toggle_block", methods=["POST"])
@admin_required
def slot_toggle_block(slot_id: int):
    """Быстрая блокировка/разблокировка слота."""
    slot = WorkingSlot.query.get_or_404(slot_id)
    slot.is_blocked = not slot.is_blocked
    db.session.commit()
    flash(
        "Слот заблокирован." if slot.is_blocked else "Слот разблокирован.",
        "info",
    )
    return redirect(url_for("admin.slots_list"))


@admin_bp.route("/slots/<int:slot_id>/delete", methods=["POST"])
@admin_required
def slot_delete(slot_id: int):
    slot = WorkingSlot.query.get_or_404(slot_id)
    if slot.active_orders_count > 0:
        flash("Нельзя удалить слот, на который есть активные заявки.", "warning")
        return redirect(url_for("admin.slots_list"))
    db.session.delete(slot)
    db.session.commit()
    flash("Слот удалён.", "info")
    return redirect(url_for("admin.slots_list"))


# ============== СТАТИСТИКА ==============

@admin_bp.route("/stats")
@admin_required
def stats():
    """Статистика по заявкам, услугам и загрузке слотов."""
    today = date_cls.today()

    # ---------- KPI ----------
    total_orders = Order.query.count()
    completed_orders = Order.query.filter_by(status="completed").count()
    cancelled_orders = Order.query.filter_by(status="cancelled").count()
    # «В работе» — все, кроме completed и cancelled
    in_work_orders = Order.query.filter(~Order.status.in_(["completed", "cancelled"])).count()

    # Выручка считаем по выполненным заявкам как сумму цен соответствующих услуг.
    # Прайс мог меняться, поэтому это приблизительная оценка — отмечаем это в UI.
    revenue = (
        db.session.query(func.coalesce(func.sum(Service.price), 0.0))
        .select_from(Order)
        .join(Service, Service.id == Order.service_id)
        .filter(Order.status == "completed")
        .scalar()
    ) or 0.0
    avg_check = (revenue / completed_orders) if completed_orders else 0.0

    # Активные клиенты — те, у кого есть хотя бы одна заявка
    active_clients = (
        db.session.query(func.count(func.distinct(Order.user_id))).scalar() or 0
    )
    total_clients = User.query.filter_by(role="client").count()

    # ---------- 1) По статусам ----------
    # Сохраняем порядок и цвет статусов (тот же, что в Bootstrap-бейджах в шаблонах)
    status_color_map = {
        "new":         "#6c757d",   # secondary
        "accepted":    "#0dcaf0",   # info
        "in_progress": "#ffc107",   # warning
        "ready":       "#0d6efd",   # primary
        "completed":   "#198754",   # success
        "cancelled":   "#dc3545",   # danger
    }
    status_counts_raw = dict(
        db.session.query(Order.status, func.count(Order.id))
        .group_by(Order.status)
        .all()
    )
    # Сохраняем порядок из ORDER_STATUSES — даже если по какому-то статусу 0 заявок,
    # на диаграмме его не показываем, но в таблице — да.
    status_breakdown = []
    for code, label in ORDER_STATUSES:
        cnt = status_counts_raw.get(code, 0)
        pct = round(cnt / total_orders * 100, 1) if total_orders else 0.0
        status_breakdown.append({
            "code": code,
            "label": label,
            "count": cnt,
            "percent": pct,
            "color": status_color_map.get(code, "#adb5bd"),
        })

    # ---------- 2) Топ услуг ----------
    popular_services_raw = (
        db.session.query(Service.name, func.count(Order.id).label("cnt"))
        .join(Order, Order.service_id == Service.id)
        .filter(Order.status != "cancelled")
        .group_by(Service.id)
        .order_by(func.count(Order.id).desc())
        .limit(5)
        .all()
    )
    top_max = popular_services_raw[0][1] if popular_services_raw else 0
    popular_services = [
        {
            "name": name,
            "count": cnt,
            "percent": round(cnt / top_max * 100) if top_max else 0,
        }
        for name, cnt in popular_services_raw
    ]

    # ---------- 3) Заявки по дням за последние 14 дней ----------
    days_back = 14
    start_date = today - timedelta(days=days_back - 1)
    orders_by_day_raw = dict(
        db.session.query(WorkingSlot.date, func.count(Order.id))
        .join(Order, Order.slot_id == WorkingSlot.id)
        .filter(WorkingSlot.date >= start_date, WorkingSlot.date <= today)
        .group_by(WorkingSlot.date)
        .all()
    )
    daily_labels = []
    daily_counts = []
    for i in range(days_back):
        d = start_date + timedelta(days=i)
        daily_labels.append(d.strftime("%d.%m"))
        daily_counts.append(orders_by_day_raw.get(d, 0))

    # ---------- 4) Загрузка слотов на 7 дней ----------
    week_ahead = today + timedelta(days=6)
    upcoming_slots = (
        WorkingSlot.query
        .filter(WorkingSlot.date >= today, WorkingSlot.date <= week_ahead)
        .order_by(WorkingSlot.date, WorkingSlot.start_time)
        .all()
    )
    total_upcoming = len(upcoming_slots)
    busy_upcoming = sum(1 for s in upcoming_slots if not s.is_free)
    free_upcoming = total_upcoming - busy_upcoming
    load_percent = round(busy_upcoming / total_upcoming * 100, 1) if total_upcoming else 0.0

    # Разбивка загрузки по дням (для столбчатого графика)
    load_by_day = {}
    for s in upcoming_slots:
        d = s.date
        bucket = load_by_day.setdefault(d, {"total": 0, "busy": 0})
        bucket["total"] += 1
        if not s.is_free:
            bucket["busy"] += 1
    load_breakdown = []
    for i in range(7):
        d = today + timedelta(days=i)
        b = load_by_day.get(d, {"total": 0, "busy": 0})
        load_breakdown.append({
            "date": d,
            "label": d.strftime("%a %d.%m"),
            "total": b["total"],
            "busy": b["busy"],
            "percent": round(b["busy"] / b["total"] * 100) if b["total"] else 0,
        })

    return render_template(
        "admin/stats.html",
        # KPI
        total_orders=total_orders,
        completed_orders=completed_orders,
        cancelled_orders=cancelled_orders,
        in_work_orders=in_work_orders,
        revenue=revenue,
        avg_check=avg_check,
        active_clients=active_clients,
        total_clients=total_clients,
        # Статусы
        status_breakdown=status_breakdown,
        # Топ услуг
        popular_services=popular_services,
        # График по дням
        daily_labels=daily_labels,
        daily_counts=daily_counts,
        # Слоты
        total_upcoming=total_upcoming,
        busy_upcoming=busy_upcoming,
        free_upcoming=free_upcoming,
        load_percent=load_percent,
        load_breakdown=load_breakdown,
    )
