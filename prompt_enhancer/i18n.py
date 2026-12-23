"""Lightweight English / Ukrainian UI localization."""

from __future__ import annotations

from typing import Any

SUPPORTED_LANGUAGES = ("en", "uk")

TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": {
        "app_title": "Prompt Enhancer",
        "label_profile": "Profile:",
        "label_pipeline": "Pipeline:",
        "label_reply": "Reply:",
        "pipeline_fast": "Fast (1 call)",
        "pipeline_deep": "Deep (2 calls)",
        "btn_history": "History",
        "btn_profiles": "Profiles",
        "btn_settings": "Settings",
        "btn_clear": "Clear",
        "btn_enhance": "Enhance  (Ctrl+Enter)",
        "btn_cancel": "Cancel",
        "btn_retry": "Retry",
        "btn_copy_close": "Copy && Close  (Ctrl+Shift+Enter)",
        "btn_copy": "Copy",
        "btn_copied": "Copied",
        "btn_hide": "Hide  (Esc)",
        "btn_dismiss": "Dismiss",
        "section_source": "Source (UA / RU)",
        "section_output": "English prompt (editable)",
        "section_notes": "Pipeline notes (ambiguities / assumptions / fidelity)",
        "ph_source": "Write or paste your rough task description in Ukrainian or Russian...",
        "ph_output": "Enhanced English prompt will appear here...",
        "status_ready": "Ready. Press Ctrl+Enter to enhance.",
        "status_empty_source": "Source text is empty.",
        "status_nothing_to_copy": "Nothing to copy.",
        "status_copied": "Copied to clipboard.",
        "status_cancelled": (
            "Cancelled locally (remote provider may still complete an accepted request)."
        ),
        "status_cancelled_secret": "Cancelled — potential secret was not sent.",
        "status_error": "Error — see output area.",
        "status_settings_saved": "Settings saved.",
        "status_history_cleared": "Session history cleared.",
        "status_missing_key": "Add your {provider} API key in Settings.",
        "status_type_or_paste": "Type or paste your task, then press Ctrl+Enter.",
        "hotkey_label": "Hotkey: {hotkey}",
        "tray_open": "Open",
        "tray_grab": "Grab selection",
        "tray_settings": "Settings...",
        "tray_quit": "Quit",
        "menu_clear_history": "Clear session history",
        "notes_ambiguities": "Ambiguities:",
        "notes_assumptions": "Assumptions:",
        "notes_fidelity": "Fidelity warnings:",
    },
    "uk": {
        "app_title": "Prompt Enhancer",
        "label_profile": "Профіль:",
        "label_pipeline": "Режим:",
        "label_reply": "Відповідь:",
        "pipeline_fast": "Швидкий (1)",
        "pipeline_deep": "Глибокий (2)",
        "btn_history": "Історія",
        "btn_profiles": "Профілі",
        "btn_settings": "Налаштування",
        "btn_clear": "Очистити",
        "btn_enhance": "Покращити  (Ctrl+Enter)",
        "btn_cancel": "Скасувати",
        "btn_retry": "Повторити",
        "btn_copy_close": "Копіювати й сховати  (Ctrl+Shift+Enter)",
        "btn_copy": "Копіювати",
        "btn_copied": "Скопійовано",
        "btn_hide": "Сховати  (Esc)",
        "btn_dismiss": "Закрити",
        "section_source": "Чернетка (UA / RU)",
        "section_output": "Англійський промпт (можна редагувати)",
        "section_notes": "Нотатки пайплайну (неясності / припущення / перевірка)",
        "ph_source": "Введіть або вставте опис задачі українською чи російською...",
        "ph_output": "Покращений англійський промпт з'явиться тут...",
        "status_ready": "Готово. Натисніть Ctrl+Enter для покращення.",
        "status_empty_source": "Поле чернетки порожнє.",
        "status_nothing_to_copy": "Немає що копіювати.",
        "status_copied": "Скопійовано в буфер обміну.",
        "status_cancelled": (
            "Скасовано локально (віддалений провайдер може завершити вже прийнятий запит)."
        ),
        "status_cancelled_secret": "Скасовано — потенційний секрет не надіслано.",
        "status_error": "Помилка — див. поле результату.",
        "status_settings_saved": "Налаштування збережено.",
        "status_history_cleared": "Історію сесії очищено.",
        "status_missing_key": "Додайте API-ключ {provider} у Налаштуваннях.",
        "status_type_or_paste": "Введіть або вставте задачу та натисніть Ctrl+Enter.",
        "hotkey_label": "Хоткей: {hotkey}",
        "tray_open": "Відкрити",
        "tray_grab": "Взяти виділення",
        "tray_settings": "Налаштування...",
        "tray_quit": "Вийти",
        "menu_clear_history": "Очистити історію сесії",
        "notes_ambiguities": "Неясності:",
        "notes_assumptions": "Припущення:",
        "notes_fidelity": "Попередження вірності:",
    },
}


def tr(key: str, lang: str = "en", **fmt: Any) -> str:
    """Translate ``key`` into ``lang`` with English fallback."""
    table = TRANSLATIONS.get(lang, TRANSLATIONS["en"])
    text = table.get(key) or TRANSLATIONS["en"].get(key, key)
    return text.format(**fmt) if fmt else text
