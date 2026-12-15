"""Пресеты качества записи: FPS и разрешение.

Захват всегда идёт в нативном разрешении экрана (так RAW-запись не тратит CPU
на масштабирование). Выбранное разрешение применяется при кодировании в MP4.
"""

FPS_OPTIONS = (15, 24, 25, 30, 48, 60)
DEFAULT_FPS = 30

NATIVE_RESOLUTION = "native"
DEFAULT_RESOLUTION = NATIVE_RESOLUTION
RESOLUTION_PRESETS = ("1280x720", "1600x900", "1920x1080", "2560x1440")
RESOLUTION_CHOICES = (NATIVE_RESOLUTION,) + RESOLUTION_PRESETS

_PRESET_LABELS = {
    "1280x720": "720p",
    "1600x900": "900p",
    "1920x1080": "1080p",
    "2560x1440": "1440p",
}


def _even(value):
    """yuv420p требует чётных размеров кадра."""
    return max(2, int(value) // 2 * 2)


def parse_resolution(text):
    """Вернуть (ширина, высота) из строки вида '1920x1080' или None."""
    try:
        width, height = str(text).lower().split("x")
        return int(width), int(height)
    except (ValueError, AttributeError):
        return None


def screen_capture_size(screen_width, screen_height):
    """Нативное разрешение экрана, приведённое к чётным размерам."""
    return _even(screen_width), _even(screen_height)


def output_size(choice, native_size):
    """Итоговое разрешение MP4 для выбранного пресета."""
    if choice == NATIVE_RESOLUTION:
        return native_size
    parsed = parse_resolution(choice)
    if parsed is None:
        return native_size
    return _even(parsed[0]), _even(parsed[1])


def available_resolution_choices(native_size):
    """Варианты, которые не больше экрана (апскейл не имеет смысла)."""
    native_width, native_height = native_size
    choices = [NATIVE_RESOLUTION]
    for preset in RESOLUTION_PRESETS:
        width, height = parse_resolution(preset)
        if width <= native_width and height <= native_height:
            choices.append(preset)
    return choices


def coerce_resolution_choice(choice, native_size):
    """Вернуть выбор, если он доступен для экрана, иначе нативное разрешение."""
    if choice in available_resolution_choices(native_size):
        return choice
    return NATIVE_RESOLUTION


def describe_resolution(choice, native_size):
    """Подпись для выпадающего списка."""
    width, height = output_size(choice, native_size)
    if choice == NATIVE_RESOLUTION:
        return f"Как у экрана ({width}×{height})"
    label = _PRESET_LABELS.get(choice)
    return f"{width}×{height}" + (f" ({label})" if label else "")


def raw_megabytes_per_second(native_size, fps):
    """Примерная скорость записи RAW yuv420p (1.5 байта на пиксель)."""
    width, height = native_size
    return width * height * 1.5 * fps / 1_000_000
