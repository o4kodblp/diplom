# -*- coding: utf-8 -*-
"""
Модели базы данных (SQLAlchemy).

Сущности:
- User          — пользователи (клиенты и админ).
- Service       — услуги автосервиса (покраска, рихтовка, и т.д.).
- WorkingSlot   — рабочие слоты (дата + время начала + длительность).
- Order         — заявки клиентов на услугу в выбранный слот.
"""

from datetime import datetime, date, time, timedelta
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from flask_sqlalchemy import SQLAlchemy

# Объект SQLAlchemy создаётся здесь, чтобы его можно было импортировать в любом
# модуле проекта. Привязка к приложению происходит в app.py через db.init_app(app).
db = SQLAlchemy()


# Возможные статусы заявки.
# Хранятся как строки — это проще, чем городить Enum, и понятно для новичка.
ORDER_STATUSES = [
    ("new", "Новая"),
    ("accepted", "Принята"),
    ("in_progress", "В работе"),
    ("ready", "Готова"),
    ("completed", "Выполнена"),
    ("cancelled", "Отменена"),
]
# Удобный словарь для отображения статуса по коду
ORDER_STATUS_LABELS = dict(ORDER_STATUSES)
# Статусы, при которых клиент ещё может отменить заявку
CANCELABLE_STATUSES = {"new", "accepted"}


class User(UserMixin, db.Model):
    """Пользователь (клиент или админ)."""
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    name = db.Column(db.String(100), nullable=True)
    phone = db.Column(db.String(30), nullable=True)
    # Имя файла аватарки в static/uploads/avatars/. Если пусто — показываем стандартную иконку.
    avatar_filename = db.Column(db.String(200), nullable=True)
    # Роль: "client" или "admin"
    role = db.Column(db.String(20), nullable=False, default="client")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Связь: у пользователя много заявок
    orders = db.relationship("Order", backref="user", lazy=True, cascade="all, delete-orphan")
    # Связь: у пользователя могут быть сохранённые авто
    cars = db.relationship("Car", backref="owner", lazy=True, cascade="all, delete-orphan")

    # ----- Работа с паролем -----
    def set_password(self, password: str) -> None:
        """Сохранить хэш пароля."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Проверить пароль."""
        return check_password_hash(self.password_hash, password)

    # ----- Удобные проверки роли -----
    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def __repr__(self) -> str:
        return f"<User {self.email} ({self.role})>"


class Service(db.Model):
    """Услуга автосервиса."""
    __tablename__ = "services"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=True)
    # Цена — храним как float, для простоты. В реальной системе лучше Decimal.
    price = db.Column(db.Float, nullable=False, default=0.0)
    # URL картинки (https://... или /static/img/...). Опционально.
    image_url = db.Column(db.String(500), nullable=True)
    # Иконка из Bootstrap Icons (например "bi-droplet"). Опционально, как фоллбек.
    icon = db.Column(db.String(60), nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Связь: услуга может фигурировать во множестве заявок
    orders = db.relationship("Order", backref="service", lazy=True)

    def __repr__(self) -> str:
        return f"<Service {self.name}>"


class WorkingSlot(db.Model):
    """
    Рабочий слот — конкретная дата+время, на которое можно записаться.
    """
    __tablename__ = "working_slots"

    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False, index=True)
    start_time = db.Column(db.Time, nullable=False)
    duration_minutes = db.Column(db.Integer, nullable=False, default=60)
    # Сколько заявок одновременно можно принять на слот (обычно 1).
    max_orders = db.Column(db.Integer, nullable=False, default=1)
    # Админ может вручную заблокировать слот (выходной, форс-мажор и т.д.).
    is_blocked = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Связь: на слот могут быть привязаны заявки
    orders = db.relationship("Order", backref="slot", lazy=True)

    # ----- Вспомогательные свойства -----
    @property
    def end_time(self) -> time:
        """Время окончания слота (start_time + duration)."""
        dt = datetime.combine(self.date, self.start_time) + timedelta(minutes=self.duration_minutes)
        return dt.time()

    @property
    def active_orders_count(self) -> int:
        """Количество активных (не отменённых) заявок на этот слот."""
        return sum(1 for o in self.orders if o.status != "cancelled")

    @property
    def is_free(self) -> bool:
        """Свободен ли слот для новой заявки."""
        if self.is_blocked:
            return False
        return self.active_orders_count < self.max_orders

    @property
    def is_in_past(self) -> bool:
        """Слот уже в прошлом?"""
        slot_dt = datetime.combine(self.date, self.start_time)
        return slot_dt < datetime.now()

    def __repr__(self) -> str:
        return f"<WorkingSlot {self.date} {self.start_time}>"


class Order(db.Model):
    """Заявка клиента."""
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)

    # Внешние ключи
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    service_id = db.Column(db.Integer, db.ForeignKey("services.id"), nullable=False)
    slot_id = db.Column(db.Integer, db.ForeignKey("working_slots.id"), nullable=False)

    # Информация об автомобиле
    car_brand = db.Column(db.String(60), nullable=False)
    car_model = db.Column(db.String(60), nullable=False)
    car_number = db.Column(db.String(20), nullable=True)

    # Дополнительный комментарий клиента
    comment = db.Column(db.Text, nullable=True)

    # Назначенный мастер (заполняет админ)
    master = db.Column(db.String(120), nullable=True)

    # Статус заявки
    status = db.Column(db.String(20), nullable=False, default="new")

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def status_label(self) -> str:
        """Человеческое название статуса."""
        return ORDER_STATUS_LABELS.get(self.status, self.status)

    @property
    def can_be_cancelled(self) -> bool:
        """Может ли клиент отменить заявку прямо сейчас."""
        return self.status in CANCELABLE_STATUSES

    def __repr__(self) -> str:
        return f"<Order #{self.id} {self.status}>"


class Car(db.Model):
    """Сохранённое авто клиента — чтобы быстро подставлять данные в заявку."""
    __tablename__ = "cars"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    brand = db.Column(db.String(60), nullable=False)
    model = db.Column(db.String(60), nullable=False)
    number = db.Column(db.String(20), nullable=True)
    # Короткая заметка: «жена ездит», «зимняя резина» и т.п.
    note = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def display_name(self) -> str:
        """Человеческое название авто для выпадающих списков."""
        base = f"{self.brand} {self.model}"
        if self.number:
            base += f" ({self.number})"
        return base

    def __repr__(self) -> str:
        return f"<Car #{self.id} {self.brand} {self.model}>"


class Review(db.Model):
    """Отзыв клиента об автосервисе."""
    __tablename__ = "reviews"

    id = db.Column(db.Integer, primary_key=True)
    # Автор может быть зарегистрированным пользователем (тогда user_id заполнен)
    # или демо-отзывом из init_database (тогда user_id = NULL).
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # Имя автора сохраняем отдельно, чтобы отзыв не "ломался",
    # если пользователь сменит имя или удалит аккаунт.
    author_name = db.Column(db.String(100), nullable=False)
    # Оценка от 1 до 5
    rating = db.Column(db.Integer, nullable=False, default=5)
    text = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Обратная связь к пользователю (необязательная)
    user = db.relationship("User", backref="reviews")

    def __repr__(self) -> str:
        return f"<Review #{self.id} {self.rating}★ by {self.author_name}>"
