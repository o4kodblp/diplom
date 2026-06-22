# -*- coding: utf-8 -*-
"""
JSON API для AJAX.

Сейчас один эндпоинт — список свободных слотов на конкретную дату.
Используется на странице создания заявки.
"""

from datetime import date as date_cls

from flask import Blueprint, jsonify, request

from models import WorkingSlot

api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.route("/slots")
def free_slots():
    """
    GET /api/slots?date=YYYY-MM-DD
    Возвращает список свободных (и не заблокированных, и не в прошлом) слотов
    на указанную дату.
    """
    date_str = request.args.get("date", "")
    try:
        target_date = date_cls.fromisoformat(date_str)
    except ValueError:
        return jsonify({"error": "Неверный формат даты, ожидается YYYY-MM-DD"}), 400

    slots = (
        WorkingSlot.query
        .filter(WorkingSlot.date == target_date)
        .order_by(WorkingSlot.start_time)
        .all()
    )

    result = []
    for s in slots:
        # Показываем клиенту только свободные слоты
        if not s.is_free or s.is_in_past:
            continue
        result.append({
            "id": s.id,
            "start_time": s.start_time.strftime("%H:%M"),
            "end_time": s.end_time.strftime("%H:%M"),
            "duration_minutes": s.duration_minutes,
        })

    return jsonify({"date": target_date.isoformat(), "slots": result})
