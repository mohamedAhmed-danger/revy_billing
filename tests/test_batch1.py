from concurrent.futures import ThreadPoolExecutor
from datetime import date
from uuid import uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from flask_migrate import upgrade
from sqlalchemy import text

from app.extensions import db
from app.modules.employees.models import Employee
from app.modules.expenses.models import Expense
from app.modules.expenses.service import add_category, record_expense
from app.modules.ledger.service import LedgerService
from app.modules.ledger.settlement import finalize, pay
from app.modules.payroll.adjustment_service import PayrollAdjustmentService
from app.modules.payroll.advance_service import SalaryAdvanceService
from app.modules.payroll.models import PayrollRecord, SalaryAdvance
from app.modules.payroll.service import PayrollService
from app.modules.salary_contracts.models import SalaryContract
from app.modules.salary_contracts.service import SalaryContractService
from app.modules.treasury.models import TreasuryAccount
from app.modules.users.models import User


def seed(legacy=False):
    for i, role in enumerate(("accountant", "admin", "sales"), 1):
        db.session.add(User(id=i, full_name=role, email=role+"@test.local",
                            password_hash="unused", role=role))
    db.session.flush()
    db.session.add(Employee(employee_code="E1", full_name="Tester", position="Engineer",
                            hire_date=date(2024, 2, 10)))
    if legacy:
        db.session.execute(text("""INSERT INTO treasury_accounts
            (name, account_type, created_by_user_id, created_at, is_active)
            VALUES ('Cash', 'cash', 1, CURRENT_TIMESTAMP, 1)"""))
    else:
        db.session.add(TreasuryAccount(name="Cash", account_type="cash", created_by_user_id=1))
    db.session.flush()
    db.session.add(SalaryContract(employee_id=1, salary_type="fixed", base_salary_minor=29000,
                                  effective_from=date(2024, 2, 1), created_by_user_id=1))
    LedgerService.record_opening_balance(1, 50000, "Opening", 1)
    db.session.commit()


@pytest.fixture
def finance(app):
    with app.app_context():
        upgrade()
        seed()
        add_category("Cloud", 1)
        record_expense(1, "supplier-1", "Storage", "P1", "2024-02-10", "100", 1)
    return app


def test_upgrade_populated(app):
    with app.app_context():
        upgrade(revision="eff1bd543ff4")
        seed(legacy=True)
        db.session.execute(text("""
            INSERT INTO payroll_periods (month, status, created_at, created_by_user_id)
            VALUES ('2024-02-01', 'draft', CURRENT_TIMESTAMP, 1)
        """))
        db.session.execute(text("""
            INSERT INTO payroll_records (period_id, employee_id, salary_contract_id, salary_type,
              contract_base_minor, base_salary_minor, eligible_days, calendar_days,
              hire_date_snapshot, created_at)
            VALUES (1,1,1,'fixed',29000,20000,20,29,'2024-02-10',CURRENT_TIMESTAMP)
        """))
        db.session.commit()
        upgrade()
        assert db.session.get(PayrollRecord, 1).net_salary_minor == 20000
        assert not db.session.execute(text("PRAGMA foreign_key_check")).all()
        assert not compare_metadata(MigrationContext.configure(db.session.connection()), db.metadata)


def test_expense(finance):
    with finance.app_context():
        assert LedgerService.get_balance(1) == 50000
        with pytest.raises(ValueError):
            record_expense(1, "SUPPLIER-1", "Storage", "", "2024-02-10", "100", 1)
        token = uuid4().hex
        pay(Expense, 1, 1, "40", token, 1)
        with pytest.raises(ValueError, match="reference"):
            pay(Expense, 1, 1, "40", token, 1)
        with pytest.raises(ValueError, match="outstanding"):
            pay(Expense, 1, 1, "60.01", uuid4().hex, 1)
        pay(Expense, 1, 1, "60", uuid4().hex, 1)
        assert db.session.get(Expense, 1).outstanding_minor == 0
        record_expense(1, "bill2", "Hosting", "", "2024-02-11", "401", 1)
        with pytest.raises(ValueError, match="Insufficient"):
            pay(Expense, 2, 1, "401", uuid4().hex, 1)
        assert LedgerService.get_balance(1) == 40000
        assert not db.session.get(Expense, 2).payments


def test_concurrent_payments(finance):
    def attempt(_):
        with finance.app_context():
            try:
                pay(Expense, 1, 1, "75", uuid4().hex, 1)
                return "paid"
            except ValueError as error:
                return str(error)

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt, range(2))) == ["Payment exceeds the outstanding amount.", "paid"]
    with finance.app_context():
        assert LedgerService.get_balance(1) == 42500


def test_payroll(finance):
    with finance.app_context():
        period = PayrollService.generate_month("2024-02", 1)
        record = period.records[0]
        assert record.base_salary_minor == 20000
        with pytest.raises(ValueError, match="Finalize"):
            pay(PayrollRecord, 1, 1, "10", uuid4().hex, 1)
        PayrollAdjustmentService.add_adjustment(1, "bonus", "20", "Delivery", uuid4().hex, 1)
        finalize(1, 1)
        assert record.finalized_net_minor == 22000
        with pytest.raises(ValueError):
            finalize(1, 1)
        with pytest.raises(ValueError):
            PayrollAdjustmentService.add_adjustment(1, "bonus", "5", "Late", uuid4().hex, 1)
        pay(PayrollRecord, 1, 1, "100", uuid4().hex, 1)
        assert record.outstanding_minor == 12000
        with pytest.raises(ValueError):
            pay(PayrollRecord, 1, 1, "121", uuid4().hex, 1)
        pay(PayrollRecord, 1, 1, "120", uuid4().hex, 1)
        assert record.outstanding_minor == 0
        assert len(record.payments) == 2
        assert LedgerService.get_balance(1) == 28000


def test_advance(finance):
    with finance.app_context():
        PayrollService.generate_month(date.today().strftime("%Y-%m"), 1)
        SalaryAdvanceService.issue_advance(1, 1, "50", "Advance", uuid4().hex, 1)
        SalaryAdvanceService.allocate_advance(1, 1, "20", uuid4().hex, 1)
        advance = db.session.get(SalaryAdvance, 1)
        assert advance.reserved_minor == 2000
        finalize(1, 1)
        assert advance.outstanding_minor == 3000
        assert db.session.get(PayrollRecord, 1).finalized_net_minor == 27000


@pytest.mark.parametrize("user", [1, 2, 3])
def test_views(finance, client, user):
    with finance.app_context():
        PayrollService.generate_month("2024-02", 1)
        finalize(1, 1)
    with client.session_transaction() as session:
        session["_user_id"] = f"{user}:1"
    assert client.get("/").status_code == 200
    for path in ("/expenses/", "/payroll/", "/payroll/1", "/payroll/records/1", "/treasury/", "/advances/"):
        assert client.get(path).status_code == (403 if user == 3 else 200)
    assert client.post("/expenses/1/pay").status_code == 400
    finance.config["WTF_CSRF_ENABLED"] = False
    for path in ("/expenses/1/pay", "/payroll/records/1/pay"):
        response = client.post(path, data=dict(account_id=1, amount="10", request_reference=uuid4().hex))
        assert response.status_code == (302 if user == 1 else 403)
    with finance.app_context():
        assert LedgerService.get_balance(1) == (48000 if user == 1 else 50000)


def test_contract_history_and_adjustments(finance):
    with finance.app_context():
        SalaryContractService.create_contract(1, "variable", "0", "2024-03-01", 1)
        SalaryContractService.create_contract(1, "hybrid", "100", "2024-04-01", 1)
        for month, base in (("2024-03", 0), ("2024-04", 10000)):
            period = PayrollService.generate_month(month, 1)
            record = period.records[0]
            assert record.base_salary_minor == base
            for kind in ("variable_pay", "allowance", "overtime", "deduction"):
                PayrollAdjustmentService.add_adjustment(
                    record.id, kind, "10", "Monthly adjustment", uuid4().hex, 1
                )
            finalize(period.id, 1)
            assert record.finalized_net_minor == base + 2000
        with pytest.raises(ValueError, match="existing payroll"):
            SalaryContractService.create_contract(1, "fixed", "80", "2024-03-01", 1)


def test_expense_forms(finance, client):
    finance.config["WTF_CSRF_ENABLED"] = False
    with client.session_transaction() as session:
        session["_user_id"] = "1:1"
    client.post("/expenses/categories", data={"name": "API"})
    response = client.post("/expenses/", data={
        "reference": "API-123", "description": "Monthly usage", "amount": "52.50",
        "incurred_on": "2024-03-01", "category_id": 2
    }, follow_redirects=True)
    assert b"API-123" in response.data and b"Company" in response.data
    response = client.post("/expenses/2/pay", data={
        "request_reference": uuid4().hex, "account_id": 1, "amount": "20"
    }, follow_redirects=True)
    assert b"Outstanding 32.50" in response.data
    assert b"Transaction #" in response.data
