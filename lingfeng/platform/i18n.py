"""Explicit Chinese/English UI catalog. Musical data is never translated."""
import json
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

LANGUAGE='zh'
EN=json.loads((Path(__file__).parent/'en.json').read_text(encoding='utf-8'))
ZH={}
_english_scope=ContextVar('lingfeng_english_ui',default=False)


def tr_en(source,*args):
    text=EN.get(source,source)
    return text.format(*args) if args else text


@contextmanager
def english_ui():
    """Render a shared widget in English without changing the application language."""
    token=_english_scope.set(True)
    try:yield
    finally:_english_scope.reset(token)


def set_language(language):
    global LANGUAGE
    LANGUAGE='en' if language=='en' else 'zh'

def tr(source,*args):
    text=EN.get(source,source) if LANGUAGE=='en' or _english_scope.get() else ZH.get(source,source)
    return text.format(*args) if args else text
