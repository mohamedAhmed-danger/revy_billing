from datetime import date
from io import BytesIO
from uuid import uuid4

import pytest
from flask_migrate import upgrade
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.modules.employees.models import Employee
from app.modules.expenses.models import Expense
from app.modules.expenses.service import add_category, record_expense
from app.modules.ledger.models import FinancialTransaction as Tx
from app.modules.ledger.service import LedgerService
from app.modules.ledger.settlement import finalize, pay
from app.modules.payroll.advance_service import SalaryAdvanceService
from app.modules.payroll.models import PayrollRecord, SalaryAdvance
from app.modules.payroll.service import PayrollService
from app.modules.projects import collections, corrections, service
from app.modules.projects.models import Audit, Correction, Project
from app.modules.treasury.models import TreasuryAccount
from app.modules.treasury.service import TreasuryService
from app.modules.users.models import User
from test_batch1 import seed


def login(client, user):
    with client.session_transaction() as session:
        session["_user_id"] = f"{user}:1"


def proposal(**kwargs):
    return dict(dict(client_id="1", name="Portal", price="100.01", subscription="8.50",
                     endpoint="https://example.org/status"), **kwargs)


def receipt(row=1, amount="12", **kwargs):
    return dict(dict(installment_id=str(row), account_id="2", channel="instapay",
                     reference=uuid4().hex, amount=amount, token=uuid4().hex), **kwargs)


@pytest.fixture
def ready(app, client):
    app.config["WTF_CSRF_ENABLED"] = False
    with app.app_context():
        upgrade()
        seed()
        employee = db.session.get(Employee, 1)
        employee.user_id = 3
        employee.commission_rate_bps = 725
        db.session.add(User(id=4, full_name="Other", email="other@test.local",
                            password_hash="unused", role="sales"))
        db.session.commit()
        TreasuryService.create_account("Bank", "bank", "0", 2)
    login(client, 3)
    client.post("/projects/clients", data={"name": "Acme"})
    client.post("/projects/", data=proposal(attachments=[
        (BytesIO(b"one"), "one.txt"), (BytesIO(b"two"), "two.txt")]))
    return client


@pytest.mark.parametrize("plan,amounts", [("50", [5000, 5001]), ("70", [7000, 3001]),
                                          ("100", [10001])])
def test_plans(plan, amounts):
    assert [i["amount_minor"] for i in service.schedule({"plan": plan}, 10001)] == amounts


def test_custom():
    form = MultiDict(dict(plan="custom", row_name=["Start", "Demo", "Balance"],
                          row_amount=["20", "25", "55.01"],
                          condition=["upfront", "milestone", "date"],
                          due_date=["", "", "2027-01-05"]))
    rows = service.schedule(form, 10001)
    assert rows[-1]["due_date"] == "2027-01-05"
    with pytest.raises(ValueError):
        service.schedule(form, 10000)


def test_access_and_changes(app, ready):
    c = ready
    assert b"Portal" in c.get("/projects/").data
    assert b"50.01" in c.get("/projects/1").data
    assert c.get("/projects/1/files/2").data == b"two"
    assert c.post("/projects/1/status", data={"status": "delivered"}).status_code == 403
    assert c.post("/projects/1/collections", data=receipt()).status_code == 403
    assert c.get("/projects/audit").status_code == 403
    assert c.get("/projects/corrections").status_code == 403
    login(c, 4)
    assert c.get("/projects/1/files/1").status_code == 404
    assert c.get("/projects/1").status_code == 404
    assert b"Acme" in c.get("/projects/").data
    assert b"active employee" in c.post("/projects/", data=proposal(), follow_redirects=True).data
    login(c, 3)
    c.post("/projects/1/changes", data=proposal(name="Revised", base_id=1,
                                               reason="Agreed terms", plan="70"))
    url = "/projects/1/changes/1"
    login(c, 2)
    assert b"not awaiting" in c.post(url, data={"decision": "approve"}, follow_redirects=True).data
    login(c, 1)
    c.post(url, data={"decision": "approve"})
    with app.app_context():
        assert db.session.get(Project, 1).current.name == "Portal"
        db.session.get(Employee, 1).commission_rate_bps = 1000
        db.session.commit()
    login(c, 2)
    c.post(url, data={"decision": "approve"})
    c.post("/projects/1/status", data={"status": "delivered"})
    with app.app_context():
        project = db.session.get(Project, 1)
        assert project.delivered_on == date.today()
        assert len(project.agreements) == 2
        assert project.current.commission_bps == 725
        assert project.current.installments[0].amount_minor == 7000
    assert b"Change reviewed" in c.get("/projects/audit").data


def test_collections_and_corrections(app, ready):
    c = ready
    login(c, 1)
    url = "/projects/1/collections"
    form = receipt(2)
    c.post(url, data=form)
    c.post(url, data=form)
    c.post(url, data=receipt(2, reference=form["reference"]))
    c.post(url, data=receipt(2, "38.02"))
    c.post(url, data=receipt(1, account_id="1"))
    assert b"Partial" in c.get("/projects/1").data
    assert b"Request correction" in c.get("/projects/corrections").data
    with app.app_context():
        assert LedgerService.get_balance(2) == 1200
    c.post("/projects/corrections/request/2", data=receipt(2, "14", reason="Wrong amount"))
    review = "/projects/corrections/review/1"
    assert c.post(review).status_code == 403
    login(c, 2)
    assert b"Wrong amount" in c.get("/projects/corrections").data
    for _ in range(2):
        c.post(review, data={"decision": "approve"})
    with app.app_context():
        assert LedgerService.get_balance(2) == 1400
        assert db.session.get(Project, 1).collected(2) == 1400
        assert db.session.get(Tx, 2).reversal.id == 3
        assert db.session.get(Correction, 1).replacement_id == 4
        assert db.session.get(Tx, 2).entries[0].amount_minor == 1200


def test_expenses_and_accounts(app, ready):
    with app.app_context():
        add_category("Cloud", 1)
        record_expense(1, "legacy", "Old", "Portal", "2024-02-01", "20", 1)
        with pytest.raises(ValueError):
            TreasuryService.create_account("Duplicate", "instapay", "1", 2)
        assert TreasuryService.create_account("Wallet", "collection", "5", 2).kind == "collection"
        db.session.add(TreasuryAccount(name="Legacy", account_type="instapay", created_by_user_id=2))
        db.session.commit()
        with pytest.raises(ValueError, match="Legacy"):
            LedgerService.transfer(1, 4, 1, "legacy", "Test", 1)
        db.session.rollback()
    login(ready, 1)
    assert b"manual reconciliation" in ready.get("/treasury/").data
    ready.post("/expenses/1/link", data={"project_id": 1})
    ready.post("/expenses/", data=dict(project_id=1, reference="bill", description="New",
                                      category_id=1, incurred_on="2024-02-02", amount="5"))
    with app.app_context():
        assert db.session.get(Expense, 1).project_reference == "Portal"
        assert db.session.get(Expense, 1).project_id == db.session.get(Expense, 2).project_id == 1


@pytest.mark.parametrize("kind", ["expense", "salary", "advance", "transfer"])
def test_other_corrections(app, ready, kind):
    with app.app_context():
        accountant, admin = db.session.get(User, 1), db.session.get(User, 2)
        if kind == "expense":
            add_category("API", 1)
            record_expense(1, "bill", "Usage", "", "2024-02-01", "30", 1)
            pay(Expense, 1, 1, "20", uuid4().hex, 1)
        elif kind == "salary":
            PayrollService.generate_month("2024-02", 1)
            finalize(1, 1)
            pay(PayrollRecord, 1, 1, "20", uuid4().hex, 1)
        elif kind == "advance":
            PayrollService.generate_month(date.today().strftime("%Y-%m"), 1)
            SalaryAdvanceService.issue_advance(1, 1, "20", "Travel", uuid4().hex, 1)
            SalaryAdvanceService.allocate_advance(1, 1, "10", uuid4().hex, 1)
        else:
            TreasuryService.transfer_funds("1", "2", "20", uuid4().hex, "Move", 1)
        form = dict(amount="15", account_id=1, destination_id=2, reason="Bank statement")
        if kind == "advance":
            corrections.propose(accountant, 2, dict(form, amount="9"))
            with pytest.raises(ValueError, match="allocated"):
                corrections.decide(admin, 1, {"decision": "approve"})
            assert not db.session.get(Tx, 2).reversal
            corrections.decide(admin, 1, {"decision": "reject"})
        corrections.propose(accountant, 2, form)
        corrections.decide(admin, 2 if kind == "advance" else 1, {"decision": "approve"})
        assert LedgerService.get_balance(1) == 48500
        assert db.session.get(Tx, 2).entries[0].amount_minor == -2000
        assert db.session.get(Tx, 2).reversal
        if kind == "advance":
            assert db.session.get(SalaryAdvance, 1).available_minor == 500
        elif kind == "transfer":
            assert LedgerService.get_balance(2) == 1500
        else:
            item = db.session.get(Expense if kind == "expense" else PayrollRecord, 1)
            assert item.paid_minor == 1500


def test_invalid_replacement_rolls_back(app, ready):
    with app.app_context():
        actor = db.session.get(User, 1)
        collections.collect(actor, 1, receipt())
        corrections.propose(actor, 2, receipt(amount="60", reason="Too large"))
        with pytest.raises(ValueError, match="remaining"):
            corrections.decide(db.session.get(User, 2), 1, {"decision": "approve"})
        assert db.session.get(Correction, 1).state == "pending"
        assert not db.session.get(Tx, 2).reversal
        assert LedgerService.get_balance(2) == 1200
        assert db.session.get(Project, 1).collected(1) == 1200


def test_parallel_collections(app, ready):
    from concurrent.futures import ThreadPoolExecutor

    def collect(_):
        with app.app_context():
            try:
                collections.collect(db.session.get(User, 1), 1, receipt(amount="40"))
                return True
            except ValueError as exc:
                assert "remaining" in str(exc)
                return False

    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(collect, range(2))) == 1
    with app.app_context():
        assert LedgerService.get_balance(2) == 4000


def test_custom_submission(app, ready):
    form = proposal(plan="custom", row_name=["Kickoff", "Pilot", "Go live"],
                    row_amount=["20", "30", "50.01"], condition=["upfront", "milestone", "date"],
                    due_date=["", "", "2027-03-15"])
    ready.post("/projects/", data=form)
    assert b"Pilot" in ready.get("/projects/2").data
    with app.app_context():
        project = db.session.get(Project, 2)
        assert project.current.subscription_minor == 850
        assert len(project.current.installments) == 3
        assert sum(i.amount_minor for i in project.current.installments) == 10001
        row = project.current.installments[-1]
        collections.collect(db.session.get(User, 1), 2, receipt(row.id, "50.01"))
        assert project.collected(3) == 5001


def test_admin_audit(app, ready):
    from app.modules.users.service import UserService
    from app.modules.employees.service import EmployeeService

    with app.app_context():
        user = UserService.create_user(full_name="Test", email="test@example.org",
                                       password="temporary", role="sales", actor_id=2)
        UserService.update_user(user.id, 2, "Test", user.email, "accountant", True)
        UserService.reset_password(user.id, 2, "different-password")
        EmployeeService.save_employee(dict(employee_code="E1", full_name="Tester", position="Dev",
                                           hire_date="2024-02-10", commission_rate="8", user_id="3"),
                                      actor_id=2, employee_id=1)
        audit = db.session.scalar(db.select(Audit).filter_by(event="Employee saved"))
        assert audit.before["commission_rate_bps"] == 725
        assert audit.after["commission_rate_bps"] == 800
    login(ready, 2)
    page = ready.get("/projects/audit").data
    assert b"Password reset" in page and b"password_hash" not in page
    login(ready, 1)
    assert b"Password reset" not in ready.get("/projects/audit").data


def test_upgrade_with_paid_expense_and_legacy_balance(app, client):
    from sqlalchemy import text
    with app.app_context():
        upgrade(revision="33c965f5be57")
        seed(legacy=True)
        db.session.execute(text("""INSERT INTO treasury_accounts
            (name, account_type, created_by_user_id, created_at, is_active)
            VALUES ('Old', 'instapay', 1, CURRENT_TIMESTAMP, 1)"""))
        db.session.execute(text("""INSERT INTO expense_categories
            (name,created_by_user_id,created_at) VALUES ('API',1,CURRENT_TIMESTAMP)"""))
        db.session.execute(text("""INSERT INTO expenses
            (reference,category_id,project_reference,description,incurred_on,amount_minor,
             created_by_user_id,created_at)
            VALUES ('legacy',1,'Project A','API','2024-02-01',2000,1,CURRENT_TIMESTAMP)"""))
        db.session.execute(text("""INSERT INTO financial_transactions
            (transaction_type,reference,description,occurred_on,created_by_user_id,created_at)
            VALUES ('opening_balance','opening:2','Old','2024-02-01',1,CURRENT_TIMESTAMP),
                   ('expense_payment','expense:test','API','2024-02-01',1,CURRENT_TIMESTAMP)"""))
        db.session.execute(text("""INSERT INTO ledger_entries
            (transaction_id,account_id,amount_minor,created_at)
            VALUES (2,2,50000,CURRENT_TIMESTAMP),(3,1,-2000,CURRENT_TIMESTAMP)"""))
        db.session.execute(text("INSERT INTO payments (entry_id,expense_id) VALUES (3,1)"))
        db.session.commit()
        upgrade()
        assert not db.session.execute(text("PRAGMA foreign_key_check")).all()
        assert db.session.get(Expense, 1).outstanding_minor == 0
        assert db.session.get(Expense, 1).project_reference == "Project A"
        assert LedgerService.get_balance(2) == 50000
    login(client, 2)
    page = client.get("/treasury/").data
    assert b"480.00 EGP" in page and b"980.00 EGP" not in page
    assert b"manual reconciliation" in page


def test_superseded_change_and_rejection(app, ready):
    for name in ("Version B", "Version C"):
        ready.post("/projects/1/changes", data=proposal(name=name, base_id=1, reason="Terms"))
    login(ready, 1)
    for key in (1, 2):
        ready.post(f"/projects/1/changes/{key}", data={"decision": "approve"})
    login(ready, 2)
    for key in (1, 2):
        ready.post(f"/projects/1/changes/{key}", data={"decision": "approve"})
    ready.post("/projects/1/changes/2", data={"decision": "reject"})
    with app.app_context():
        project = db.session.get(Project, 1)
        assert project.current.name == "Version B"
        assert project.changes[0].state == "rejected"
        assert len(project.agreements) == 2


def test_collection_during_agreement_review(app, ready):
    ready.post("/projects/1/changes", data=proposal(plan="70", base_id=1, reason="Change split"))
    login(ready, 1)
    ready.post("/projects/1/changes/1", data={"decision": "approve"})
    ready.post("/projects/1/collections", data=receipt(2, "45"))
    login(ready, 2)
    ready.post("/projects/1/changes/1", data={"decision": "approve"})
    with app.app_context():
        project = db.session.get(Project, 1)
        assert project.current.id == 1
        assert project.collected(2) == 4500
        assert project.changes[0].state == "admin"


def revised_plan(base, names, amounts, conditions, dates=None):
    return MultiDict(proposal(base_id=base, reason="Signed amendment", plan="custom",
                              row_name=names, row_amount=amounts, condition=conditions,
                              due_date=dates or [""] * len(names)))


def approve_plan(project, form):
    service.request_change(db.session.get(User, 3), project.id, form, [])
    key = project.changes[0].id
    for reviewer in (1, 2):
        service.review(db.session.get(User, reviewer), project.id, key, {"decision": "approve"})


def test_paid_identity_and_unpaid_restructuring(app, ready):
    with app.app_context():
        project = db.session.get(Project, 1)
        actor = db.session.get(User, 1)
        collections.collect(actor, 1, receipt(1, "12", reference="original"))
        original = project.current.snapshot()
        approve_plan(project, revised_plan(1, ["Deposit", "Pilot", "Launch"],
                     ["12", "50", "38.01"], ["upfront", "milestone", "delivery"]))
        paid, pilot, launch = project.current.installments
        assert paid.identity == 1 and paid.id != 1
        assert project.collected(1) == paid.amount_minor == 1200
        assert pilot.identity != 2 and project.collected(2) == 0
        with pytest.raises(ValueError, match="remaining"):
            collections.collect(actor, 1, receipt(paid.id, "0.01"))
        approve_plan(project, revised_plan(project.current.id, ["Deposit", "Final"],
                     ["20", "80.01"], ["upfront", "delivery"]))
        current = project.current.installments[0]
        assert current.identity == 1
        collections.collect(actor, 1, receipt(current.id, "8"))
        assert project.collected(1) == 2000
        assert len(project.agreements) == 3 and project.agreements[-1].snapshot() == original
        first, second = project.collections
        assert (first.receipt, first.agreement_id, first.installment_id) == ("original", 1, 1)
        assert first.entry.amount_minor == 1200 and second.installment_id == current.id
        assert LedgerService.get_balance(2) == 2000


@pytest.mark.parametrize("names,amounts,conditions", [
    (["Deposit"], ["100.01"], ["upfront"]),
    (["Deposit", "Launch"], ["50", "50.01"], ["upfront", "delivery"]),
    (["Delivery", "Deposit"], ["50.01", "50"], ["delivery", "upfront"]),
    (["Deposit", "Delivery"], ["50", "50.01"], ["upfront", "milestone"]),
    (["Deposit", "Delivery"], ["88.02", "11.99"], ["upfront", "delivery"]),
])
def test_protect_collected_installment(app, ready, names, amounts, conditions):
    with app.app_context():
        collections.collect(db.session.get(User, 1), 1, receipt(2, "12"))
        with pytest.raises(ValueError, match="collected"):
            service.request_change(db.session.get(User, 3), 1,
                                   revised_plan(1, names, amounts, conditions), [])
        project = db.session.get(Project, 1)
        assert not project.changes and project.collected(2) == 1200


def test_due_date_and_intervening_collection(app, ready):
    with app.app_context():
        project = db.session.get(Project, 1)
        def dated(base, due):
            return revised_plan(base, ["Final"], ["100.01"], ["date"], [due])
        approve_plan(project, dated(1, "2027-03-10"))
        service.request_change(db.session.get(User, 3), 1, dated(2, "2027-03-11"), [])
        actor = db.session.get(User, 1)
        collections.collect(actor, 1, receipt(project.current.installments[0].id))
        with pytest.raises(ValueError, match="due terms"):
            service.review(actor, 1, project.changes[0].id, {"decision": "approve"})
        assert project.current.installments[0].due_date == "2027-03-10"
        assert project.changes[0].state == "accountant"


def test_backfill_existing_receipts(app, ready):
    from flask_migrate import downgrade
    from sqlalchemy import text

    with app.app_context():
        project = db.session.get(Project, 1)
        collections.collect(db.session.get(User, 1), 1, receipt(2, "15"))
        approve_plan(project, proposal(base_id=1, reason="New price", price="150"))
        collections.collect(db.session.get(User, 1), 1, receipt(project.current.installments[1].id, "10"))
        db.session.remove()
        downgrade(revision="a239901fa863")
        upgrade()
        project = db.session.get(Project, 1)
        assert project.current.installments[1].identity == 2
        assert project.current.installments[0].origin_id is None
        assert project.collected(2) == 2500
        assert [c.installment_id for c in project.collections] == [2, 4]
        assert not db.session.execute(text("PRAGMA foreign_key_check")).all()
