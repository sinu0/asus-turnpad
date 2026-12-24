"""What another program changes in config.json while the window is open (GTK-free)."""

from config.schema import CONFIG_FILE, _encoder, config_from_text


def _read():
    try:
        return CONFIG_FILE.read_text()
    except (OSError, UnicodeDecodeError):
        return None


def _sections(config):
    # The screen service saves its section all the time; screen_page.ScreenSync takes it over.
    return {name: value for name, value in _encoder(config).items() if name != "screen"}


class StoredConfig:
    """Remembers config.json as the window last read or wrote it."""

    def __init__(self):
        self._text = None

    def remember(self):
        self._text = _read()

    def outside_change(self):
        """The settings another program wrote since then, None without any.
        Raises ConfigError when the new file cannot be used."""
        text = _read()
        if text is None or self._text in (None, text):
            return None
        config = config_from_text(text)
        if _sections(config) == _sections(config_from_text(self._text)):
            self._text = text
            return None
        return config
