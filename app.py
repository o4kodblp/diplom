# -*- coding: utf-8 -*-
"""
Точка входа приложения.

Запуск:
    python app.py

При первом запуске:
- создаётся файл app.db (SQLite),
- создаются все таблицы,
- добавляется администратор (admin@admin.com / admin),
- добавляется набор тестовых услуг,
- генерируются тестовые слоты на ближайшие 3 дня (по 2 утром и днём).
"""

from datetime import datetime, date, time, timedelta

from flask import Flask, render_template
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import inspect, text

from config import Config
from models import db, User, Service, WorkingSlot, Review

# Blueprints
from auth import auth_bp
from client import client_bp
from admin import admin_bp
from api import api_bp


def create_app() -> Flask:
    """Фабрика приложения."""
    app = Flask(__name__)
    app.config.from_object(Config)

    # Инициализация расширений
    db.init_app(app)

    # CSRFProtect делает функцию csrf_token() доступной во всех шаблонах —
    # она нужна для маленьких форм-кнопок (например, "быстро принять" в админке),
    # где мы не используем WTForms-объект.
    CSRFProtect(app)

    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Войдите, чтобы продолжить."
    login_manager.login_message_category = "warning"

    @login_manager.user_loader
    def load_user(user_id: str):
        return User.query.get(int(user_id))

    # Регистрация blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(client_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)

    # Обработчики ошибок
    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html"), 404

    # Утилита для шаблонов: текущий год (для футера)
    @app.context_processor
    def inject_now():
        return {"current_year": datetime.utcnow().year}

    return app


# ============== ИНИЦИАЛИЗАЦИЯ ДАННЫХ ==============

def _migrate_db() -> None:
    """
    Простейшие миграции: при изменении модели добавляем недостающие колонки
    или таблицы в уже существующую БД (db.create_all() этого сам не делает).
    """
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())

    # ---- services: добавились картинка и иконка ----
    if "services" in tables:
        existing_cols = {c["name"] for c in inspector.get_columns("services")}
        with db.engine.begin() as conn:
            if "image_url" not in existing_cols:
                conn.execute(text("ALTER TABLE services ADD COLUMN image_url VARCHAR(500)"))
                print("[init] Добавлена колонка services.image_url")
            if "icon" not in existing_cols:
                conn.execute(text("ALTER TABLE services ADD COLUMN icon VARCHAR(60)"))
                print("[init] Добавлена колонка services.icon")

    # ---- users: добавилось поле аватарки ----
    if "users" in tables:
        existing_cols = {c["name"] for c in inspector.get_columns("users")}
        with db.engine.begin() as conn:
            if "avatar_filename" not in existing_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN avatar_filename VARCHAR(200)"))
                print("[init] Добавлена колонка users.avatar_filename")

    # Таблица cars создаётся автоматически в db.create_all() ниже,
    # поэтому отдельной миграции для неё не требуется.


def init_database(app: Flask) -> None:
    """Создать таблицы и заполнить тестовыми данными при первом запуске."""
    with app.app_context():
        # Сначала пробуем дотянуть схему (если БД уже была от прошлой версии)
        _migrate_db()
        db.create_all()

        # 1) Админ
        admin_email = app.config["ADMIN_EMAIL"]
        admin = User.query.filter_by(email=admin_email).first()
        if admin is None:
            admin = User(
                email=admin_email,
                name="Администратор",
                phone=None,
                role="admin",
            )
            admin.set_password(app.config["ADMIN_PASSWORD"])
            db.session.add(admin)
            print(f"[init] Создан администратор: {admin_email}")

        # 2) Тестовые услуги: справочник {название → (картинка, иконка, описание, цена)}.
        # Используется и при первичном заполнении пустой БД, и для дозаполнения
        # картинок у уже существующих услуг (если БД от старой версии).
        DEMO_SERVICES = {
            "Покраска элемента": {
                "description": "Покраска одного кузовного элемента (дверь, крыло, бампер) "
                               "с подбором цвета по коду или на месте.",
                "price": 8000,
                "image_url": "/static/img/painting.png",
                "icon": "bi-droplet-fill",
            },
            "Рихтовка": {
                "description": "Восстановление геометрии повреждённого элемента без замены. "
                               "Подходит для вмятин любой сложности.",
                "price": 5000,
                "image_url": "/static/img/dent.png",
                "icon": "bi-tools",
            },
            "Антикор": {
                "description": "Антикоррозийная обработка днища, арок и скрытых полостей. "
                               "Гарантия 2 года.",
                "price": 6500,
                "image_url": "/static/img/anticor.png",
                "icon": "bi-shield-fill-check",
            },
            "Полировка кузова": {
                "description": "Полная полировка с удалением мелких царапин и потёртостей. "
                               "Возвращает кузову заводской блеск.",
                "price": 4000,
                "image_url": "/static/img/polish.png",
                "icon": "bi-stars",
            },
            "Сварочные работы": {
                "description": "Сварка кузовных элементов и силовых деталей. "
                               "Замена порогов, ремонт лонжеронов, заварка сквозной коррозии.",
                "price": 7000,
                "image_url": "/static/img/svark.png",
                "icon": "bi-fire",
            },
            "Детейлинг автомобиля": {
                "description": "Комплексная детейлинг-обработка: химчистка салона, "
                               "глубокая очистка кузова, защитные покрытия.",
                "price": 12000,
                "image_url": "/static/img/detailing.png",
                "icon": "bi-gem",
            },
            "Перетяжка руля кожей": {
                "description": "Снятие старой оплётки и перетяжка руля натуральной кожей "
                               "с двойной прошивкой. Подбор цвета нити по салону.",
                "price": 5500,
                "image_url": "/static/img/rul.png",
                "icon": "bi-life-preserver",
            },
            "Замена лобового стекла": {
                "description": "Демонтаж старого и установка нового лобового стекла "
                               "с герметизацией и калибровкой датчиков (при наличии).",
                "price": 9000,
                "image_url": "/static/img/lobovoe.png",
                "icon": "bi-car-front-fill",
            },
        }

        # Старые URL, которые нужно заменить актуальными при следующем запуске
        # (если они уже попали в БД от прошлой версии).
        # Сюда же добавили домен unsplash — мы перешли на локальные картинки.
        BROKEN_IMAGE_FRAGMENTS = (
            "photo-1597007030739",
            "photo-1632823471565",
            "photo-1492144534655",
            "images.unsplash.com",
        )

        def _is_broken(url: str) -> bool:
            return bool(url) and any(frag in url for frag in BROKEN_IMAGE_FRAGMENTS)

        # Дозаливаем недостающие демо-услуги (по имени) — это нужно, чтобы
        # при добавлении новой услуги в DEMO_SERVICES она появилась
        # и у пользователей, у которых БД уже не пустая.
        existing_names = {s.name for s in Service.query.all()}
        added = 0
        for name, data in DEMO_SERVICES.items():
            if name not in existing_names:
                db.session.add(Service(name=name, **data))
                added += 1
        if added:
            print(f"[init] Добавлено новых демо-услуг: {added}.")

        # Дозаполняем картинки/иконки у существующих демо-услуг
        # (если поле пустое ИЛИ в нём остался старый "битый" URL).
        patched = 0
        for svc in Service.query.all():
            preset = DEMO_SERVICES.get(svc.name)
            if not preset:
                continue
            if not svc.image_url or _is_broken(svc.image_url):
                svc.image_url = preset["image_url"]
                patched += 1
            # Иконку синхронизируем всегда — админ её больше не редактирует,
            # а в БД могли остаться несуществующие имена классов из ранних версий.
            if svc.icon != preset["icon"]:
                svc.icon = preset["icon"]
        if patched:
            print(f"[init] Обновлены картинки у {patched} услуг(и).")

        # 3) Демо-отзывы (только если в БД ещё нет ни одного отзыва)
        if Review.query.count() == 0:
            demo_reviews = [
                ("Сергей", 5, "Покрасили крыло — цвет в цвет, никаких переходов не видно. "
                              "Сделали за день, как обещали. Спасибо мастерам!"),
                ("Анна", 5, "Долго искала, где сделать антикор по-человечески. "
                            "Здесь всё чётко, объяснили технологию, дали гарантию."),
                ("Игорь", 4, "Полировка — результат огонь, авто как новое. "
                             "Снял звезду за то, что пришлось подождать на приёмке."),
                ("Дмитрий", 5, "Рихтовали вмятину на двери после парковки. "
                               "Получилось идеально, замены не потребовалось. Рекомендую."),
            ]
            for name, rating, text_ in demo_reviews:
                db.session.add(Review(
                    user_id=None,
                    author_name=name,
                    rating=rating,
                    text=text_,
                ))
            print("[init] Добавлены демо-отзывы.")

        # 4) Тестовые слоты — на ближайшие 3 дня по 2 окна (утро + день)
        if WorkingSlot.query.count() == 0:
            today = date.today()
            slot_times = [time(10, 0), time(14, 0)]
            for day_offset in range(3):
                d = today + timedelta(days=day_offset)
                for st in slot_times:
                    slot = WorkingSlot(
                        date=d,
                        start_time=st,
                        duration_minutes=120,
                        max_orders=1,
                        is_blocked=False,
                    )
                    db.session.add(slot)
            print("[init] Добавлены тестовые слоты на 3 дня.")

        db.session.commit()


# ============== ТОЧКА ВХОДА ==============

app = create_app()

if __name__ == "__main__":
    init_database(app)
    print("=" * 60)
    print(" Сервис автозаписи запущен.")
    print(" Откройте в браузере: http://127.0.0.1:5000/")
    print(" Админ: admin@admin.com / admin")
    print("=" * 60)
    # debug=True — удобно при разработке. На проде нужно False.
    app.run(host="127.0.0.1", port=5000, debug=True)
