from enum import Enum


class TreasuryAccountType(str, Enum):

    CASH = "cash"
    BANK = "bank"
    INSTAPAY = "instapay"