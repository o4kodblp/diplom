# -*- coding: utf-8 -*-
"""
Конфигурация Flask-приложения.
Здесь задаются базовые настройки: секретный ключ, путь к БД и т.п.
"""
import os

# Корневая папка проекта (где лежит этот файл)
BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    # Секретный ключ для подписи сессий и CSRF-токенов.
    # В продакшене обязательно нужно задавать через переменную окружения.
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")

    # SQLite-база, файл app.db рядом с приложением
    SQLALCHEMY_DATABASE_URI = "sqlite:///" + os.path.join(BASE_DIR, "app.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Учётка администратора (создаётся автоматически при первом запуске)
    ADMIN_EMAIL = "admin@admin.com"
    ADMIN_PASSWORD = "admin"
