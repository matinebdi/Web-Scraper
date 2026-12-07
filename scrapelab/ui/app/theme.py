from enum import Enum


class Theme(Enum):
    """The window's colour theme.

    Attributes:
        LIGHT: Dark text on light surfaces; the default.
        DARK: Light text on dark surfaces.
    """

    LIGHT = "light"
    DARK = "dark"
