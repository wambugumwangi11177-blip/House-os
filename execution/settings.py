from app.models import Setting


def get(s, key, default=None):
    row = s.get(Setting, key)
    return row.value if row else default


def get_float(s, key, default=None):
    v = get(s, key)
    try:
        return float(v) if v not in (None, "") else default
    except ValueError:
        return default


def put(s, key, value):
    row = s.get(Setting, key)
    if row:
        row.value = str(value)
    else:
        s.add(Setting(key=key, value=str(value)))
