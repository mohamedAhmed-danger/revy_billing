
from enum import Enum


class SalaryType(str, Enum):

    FIXED = "fixed"
    VARIABLE = "variable"
    HYBRID = "hybrid"
