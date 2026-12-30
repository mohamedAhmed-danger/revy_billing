from enum import Enum


class AdjustmentType(str, Enum):

    VARIABLE_PAY = "variable_pay"
    BONUS = "bonus"
    ALLOWANCE = "allowance"
    OVERTIME = "overtime"
    DEDUCTION = "deduction"