# -*- coding: utf-8 -*-
"""
Формы (WTForms) для приложения.
Используются Flask-WTF и WTForms.
"""

from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileAllowed
from wtforms import (
    StringField, PasswordField, BooleanField, SubmitField,
    TextAreaField, FloatField, IntegerField, SelectField,
    DateField, TimeField,
)
from wtforms.validators import (
    DataRequired, Email, EqualTo, Length, Optional, NumberRange,
)


# ============== АУТЕНТИФИКАЦИЯ ==============

class RegisterForm(FlaskForm):
    """Форма регистрации клиента."""
    name = StringField("Имя", validators=[DataRequired(), Length(max=100)])
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=120)])
    phone = StringField("Телефон", validators=[Optional(), Length(max=30)])
    password = PasswordField(
        "Пароль",
        validators=[DataRequired(), Length(min=4, message="Минимум 4 символа")],
    )
    password2 = PasswordField(
        "Повторите пароль",
        validators=[DataRequired(), EqualTo("password", message="Пароли не совпадают")],
    )
    submit = SubmitField("Зарегистрироваться")


class LoginForm(FlaskForm):
    """Форма входа."""
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Пароль", validators=[DataRequired()])
    remember = BooleanField("Запомнить меня")
    submit = SubmitField("Войти")


# ============== ЛИЧНЫЙ КАБИНЕТ ==============

# Допустимые расширения для аватарки
ALLOWED_AVATAR_EXTENSIONS = {"jpg", "jpeg", "png", "gif", "webp"}


class ProfileEditForm(FlaskForm):
    """Редактирование профиля клиента: имя, телефон, аватар."""
    name = StringField("Имя", validators=[DataRequired(), Length(max=100)])
    phone = StringField("Телефон", validators=[Optional(), Length(max=30)])
    avatar = FileField(
        "Аватар",
        validators=[
            Optional(),
            FileAllowed(ALLOWED_AVATAR_EXTENSIONS,
                        "Только изображения: JPG, PNG, GIF, WEBP"),
        ],
    )
    remove_avatar = BooleanField("Удалить текущий аватар")
    submit = SubmitField("Сохранить")


class PasswordChangeForm(FlaskForm):
    """Смена пароля пользователем."""
    current_password = PasswordField("Текущий пароль", validators=[DataRequired()])
    new_password = PasswordField(
        "Новый пароль",
        validators=[DataRequired(), Length(min=4, message="Минимум 4 символа")],
    )
    new_password2 = PasswordField(
        "Повторите новый пароль",
        validators=[DataRequired(),
                    EqualTo("new_password", message="Пароли не совпадают")],
    )
    submit = SubmitField("Сменить пароль")


class CarForm(FlaskForm):
    """Сохранённое авто клиента."""
    brand = StringField("Марка", validators=[DataRequired(), Length(max=60)])
    model = StringField("Модель", validators=[DataRequired(), Length(max=60)])
    number = StringField("Госномер", validators=[Optional(), Length(max=20)])
    note = StringField("Заметка (опционально)", validators=[Optional(), Length(max=200)])
    submit = SubmitField("Сохранить")


# ============== ЗАЯВКА КЛИЕНТА ==============

class OrderForm(FlaskForm):
    """
    Форма создания заявки клиентом.
    Поле slot_id заполняется через AJAX (выбор свободного окна),
    поэтому это hidden-поле + проверка в маршруте.
    """
    service_id = SelectField("Услуга", coerce=int, validators=[DataRequired()])
    # Выбор сохранённого авто (опционально). 0 = «другое авто» — данные вводятся вручную.
    saved_car_id = SelectField("Из моих авто", coerce=int, validators=[Optional()], default=0)
    car_brand = StringField("Марка авто", validators=[DataRequired(), Length(max=60)])
    car_model = StringField("Модель авто", validators=[DataRequired(), Length(max=60)])
    car_number = StringField("Госномер (опционально)", validators=[Optional(), Length(max=20)])
    # Дата нужна, чтобы подтянуть свободные слоты на эту дату
    date = DateField("Дата", validators=[DataRequired()])
    # ID выбранного слота. Рендерится в шаблоне как <select name="slot_id">,
    # поэтому здесь используем обычный StringField (а не HiddenField) — иначе
    # form.hidden_tag() добавил бы пустой дублирующий <input type="hidden">.
    slot_id = StringField("Слот", validators=[DataRequired(message="Выберите время")])
    comment = TextAreaField("Комментарий", validators=[Optional(), Length(max=1000)])
    submit = SubmitField("Записаться")


# ============== АДМИНКА: УСЛУГИ ==============

class ServiceForm(FlaskForm):
    """Создание/редактирование услуги."""
    name = StringField("Название", validators=[DataRequired(), Length(max=120)])
    description = TextAreaField("Описание", validators=[Optional(), Length(max=2000)])
    price = FloatField(
        "Цена (₽)",
        validators=[DataRequired(), NumberRange(min=0, message="Цена не может быть отрицательной")],
    )
    is_active = BooleanField("Активна", default=True)
    submit = SubmitField("Сохранить")


# ============== АДМИНКА: СЛОТЫ ==============

class SlotForm(FlaskForm):
    """Создание рабочего слота администратором."""
    date = DateField("Дата", validators=[DataRequired()])
    start_time = TimeField("Время начала", validators=[DataRequired()])
    duration_minutes = IntegerField(
        "Длительность (минут)",
        validators=[DataRequired(), NumberRange(min=15, max=600)],
        default=60,
    )
    max_orders = IntegerField(
        "Макс. заявок на слот",
        validators=[DataRequired(), NumberRange(min=1, max=10)],
        default=1,
    )
    is_blocked = BooleanField("Заблокирован")
    submit = SubmitField("Сохранить")


# ============== АДМИНКА: ЗАЯВКА (редактирование) ==============

class OrderAdminForm(FlaskForm):
    """Админ-форма редактирования заявки (статус + мастер)."""
    status = SelectField("Статус", validators=[DataRequired()])
    master = StringField("Мастер", validators=[Optional(), Length(max=120)])
    submit = SubmitField("Сохранить")


# ============== ОТЗЫВЫ ==============

class ReviewForm(FlaskForm):
    """Форма добавления отзыва клиентом."""
    rating = SelectField(
        "Оценка",
        choices=[
            (5, "★★★★★ — отлично"),
            (4, "★★★★☆ — хорошо"),
            (3, "★★★☆☆ — нормально"),
            (2, "★★☆☆☆ — плохо"),
            (1, "★☆☆☆☆ — ужасно"),
        ],
        coerce=int,
        default=5,
        validators=[DataRequired(), NumberRange(min=1, max=5)],
    )
    text = TextAreaField(
        "Ваш отзыв",
        validators=[DataRequired(), Length(min=5, max=2000,
                                           message="От 5 до 2000 символов")],
    )
    submit = SubmitField("Оставить отзыв")
