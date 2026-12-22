"""The language switch: Chinese (the default) or English.

The Chinese text itself is the key: t("首頁") returns it unchanged in Chinese, and
looks it up in translations.py in English. The choice lives in a cookie, so it
survives logging in and out (both clear the session).
"""

from flask import (
    Blueprint,
    abort,
    has_request_context,
    redirect,
    request,
    url_for,
)

from .translations import ENGLISH, SCRIPT_ENGLISH

bp = Blueprint("language", __name__)

LANGUAGES = ("zh", "en")
COOKIE = "language"
COOKIE_MAX_AGE = 365 * 24 * 60 * 60


def current_language():
    """ "zh" or "en". Outside a request (tests, commands) it is Chinese."""
    if has_request_context() and request.cookies.get(COOKIE) == "en":
        return "en"
    return "zh"


def t(text, context=None, **values):
    """`text` in the current language, with {name} placeholders filled in.

    A missing translation shows the Chinese text. `context` tells apart two uses
    of the same Chinese text that need different English. An English entry that is
    a (singular, plural) pair is chosen by the value `n`.
    """
    if current_language() == "en":
        key = f"{text}|{context}" if context else text
        english = ENGLISH.get(key, text)
        if isinstance(english, tuple):
            english = english[0 if values.get("n") == 1 else 1]
        text = english
    return text.format(**values) if values else text


def is_local_path(target):
    """Only same-site paths, so a form cannot send people to another site."""
    return target.startswith("/") and not target.startswith(("//", "/\\"))


@bp.record_once
def add_template_globals(state):
    # Globals, not context variables, so imported macros can use them too.
    state.app.jinja_env.globals.update(
        t=t, current_language=current_language, SCRIPT_ENGLISH=SCRIPT_ENGLISH
    )


@bp.post("/language")
def switch():
    """Remember the chosen language and go back to the page the button was on."""
    language = request.form.get("language")
    if language not in LANGUAGES:
        abort(400)
    target = request.form.get("next", "")
    response = redirect(target if is_local_path(target) else url_for("main.index"))
    response.set_cookie(
        COOKIE, language, max_age=COOKIE_MAX_AGE, httponly=True, samesite="Lax"
    )
    return response
