from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.extensions import db
from app.modules.ledger.service import LedgerService
from app.modules.projects.models import Project
from app.modules.subscriptions import monitor, transport
from app.modules.subscriptions.models import Subscription, Sync
from app.modules.subscriptions.calendar import renewal
from app.modules.users.models import User
from test_batch2 import login, ready, proposal


def test_month_end_anchor():
    feb = renewal(date(2024, 1, 31), 31)
    assert feb == date(2024, 2, 29)
    assert renewal(feb, 31) == date(2024, 3, 31)
    assert renewal(date(2025, 1, 31), 31) == date(2025, 2, 28)
    assert renewal(date(2024, 12, 31), 31) == date(2025, 1, 31)


def test_monitor_access_and_history(app, ready, monkeypatch):
    url = "/subscriptions/monitor/1"
    assert ready.get(url).status_code == 403
    login(ready, 1)
    assert ready.get(url).status_code == 200
    assert ready.post(url + "/refresh").status_code == 403
    login(ready, 2)
    app.config.update(REVY_MONITOR_1_URL="https://example.org/status",
                      REVY_MONITOR_1_TOKEN="test-secret")
    monkeypatch.setattr(transport, "exchange", lambda *a:
                        b'{"project_id":1,"status":"active","usage_units":50,"cost_minor":103,"currency":"EGP"}')
    page = ready.post(url + "/refresh", follow_redirects=True)
    assert b"1.03" in page.data
    monkeypatch.setattr(transport, "exchange", lambda *a: b"test-secret")
    page = ready.post(url + "/refresh", follow_redirects=True)
    assert b"Invalid JSON" in page.data and b"test-secret" not in page.data
    with app.app_context():
        assert monitor.latest(db.session.get(Project, 1)).remote_status == "active"
        rows = db.session.scalars(monitor.history(1)).all()
        assert len(rows) == 2 and rows[0].remote_status is None
        assert LedgerService.get_balance(1) == 50000


def test_first_period_is_due_on_delivery(app, ready):
    login(ready, 2)
    assert ready.get("/subscriptions/").status_code == 200
    with app.app_context():
        assert db.session.scalar(select(Subscription)) is None
    ready.post("/projects/1/status", data={"status": "delivered"})
    ready.post("/projects/1/status", data={"status": "on_hold"})
    ready.post("/projects/1/status", data={"status": "delivered"})
    with app.app_context():
        sub = db.session.scalars(select(Subscription)).one()
        assert sub.current.due_on == sub.started_on == date.today()
        assert sub.current.fee_minor == 850
        assert sub.current.collected_minor == 0
        assert LedgerService.get_balance(2) == 0
        assert db.session.get(Project, 1).collected(1) == 0
    login(ready, 3)
    assert ready.get("/subscriptions/").status_code == 403
    assert ready.get("/subscriptions/1").status_code == 403
    assert ready.post("/subscriptions/1/payments").status_code == 403
    login(ready, 2)
    assert ready.post("/subscriptions/1/payments").status_code == 403


def payment(amount="8.50", period_id=1, **options):
    return dict(dict(period_id=period_id, amount=amount, account_id=2, channel="instapay",
                     token=uuid4().hex, reference=uuid4().hex), **options)


def test_subscription_payment_and_correction(app, ready):
    login(ready, 2)
    ready.post("/projects/1/status", data={"status": "delivered"})
    login(ready, 1)
    url = "/subscriptions/1/payments"
    form = payment()
    ready.post(url, data=payment("8.51"))
    ready.post(url, data=payment(account_id=1))
    response = ready.post(url, data=form, follow_redirects=True)
    assert form["reference"].encode() in response.data
    ready.post(url, data=form)
    ready.post(url, data=payment())
    with app.app_context():
        assert LedgerService.get_balance(2) == 850
        assert db.session.get(Subscription, 1).current.collected_minor == 850
        assert not db.session.get(Project, 1).collections
    ready.post("/projects/corrections/request/2",
               data=dict(amount="8.50", account_id=1, channel="direct", reason="Paid in cash"))
    login(ready, 2)
    ready.post("/projects/corrections/review/1", data={"decision": "approve"})
    with app.app_context():
        assert LedgerService.get_balance(2) == 0
        assert LedgerService.get_balance(1) == 50850
        current = db.session.get(Subscription, 1).current
        assert len(current.payments) == 2 and current.collected_minor == 850


def test_duplicate_across_payment_types(app, ready):
    from test_batch2 import receipt
    login(ready, 2)
    ready.post("/projects/1/status", data={"status": "delivered"})
    login(ready, 1)
    ready.post("/projects/1/collections", data=receipt(reference="Bank-123"))
    ready.post("/subscriptions/1/payments", data=payment(reference="BANK-123"))
    with app.app_context():
        assert db.session.get(Subscription, 1).current.collected_minor == 0
        assert LedgerService.get_balance(2) == 1200
    ready.post("/subscriptions/1/payments", data=payment(reference="BANK-456"))
    ready.post("/projects/1/collections", data=receipt(reference="bank-456"))
    with app.app_context():
        assert db.session.get(Project, 1).collected(1) == 1200
        assert LedgerService.get_balance(2) == 2050


def test_subscription_cycle_cli(app, ready, monkeypatch):
    app.config.update(REVY_MONITOR_1_URL="https://example.org/status",
                      REVY_MONITOR_1_TOKEN="test-secret")
    monkeypatch.setattr(transport, "exchange", lambda *a:
                        b'{"project_id":1,"status":"offline","usage_units":0,"cost_minor":0,"currency":"EGP"}')
    result = app.test_cli_runner().invoke(args=["subscription-cycle"])
    assert result.exit_code == 0, result.output
    with app.app_context():
        assert monitor.latest(db.session.get(Project, 1)).remote_status == "offline"
        assert db.session.get(Project, 1).status == "submitted"


def test_grace_credit_restart_and_renewal(app, ready):
    from app.modules.subscriptions import billing
    from app.modules.ledger.settlement import atomic

    with app.app_context():
        with atomic():
            project = db.session.get(Project, 1)
            project.delivered_on = date(2024, 1, 31)
            sub = billing.start(project, 2)
        actor = db.session.get(User, 1)
        billing.pay(actor, 1, payment("2"), date(2024, 2, 6))
        assert sub.status == "grace" and sub.current.next_due == date(2024, 2, 29)
        billing.process_due(date(2024, 2, 7))
        assert sub.suspended_on == date(2024, 2, 7) == sub.current.waived_on
        billing.process_due(date(2024, 6, 3))
        assert len(sub.periods) == 1 and billing.collectible(sub) == 650
        billing.pay(actor, 1, payment("4"), date(2024, 6, 4))
        assert sub.status == "suspended"
        with pytest.raises(ValueError, match="exceeds"):
            billing.pay(actor, 1, payment("2.51"), date(2024, 6, 5))
        billing.pay(actor, 1, payment("2.50"), date(2024, 6, 6))
        assert sub.status == "active" and sub.anchor_day == 6
        assert sub.current.due_on == date(2024, 6, 6)
        assert sub.current.credit_in_minor == 850
        assert billing.collectible(sub) == 0
        assert LedgerService.get_balance(2) == 850
        billing.process_due(date(2024, 7, 6))
        billing.process_due(date(2024, 7, 6))
        assert len(sub.periods) == 3 and sub.status == "grace"
        assert billing.collectible(sub) == 850
        assert project.status == "submitted"
        assert db.session.scalar(select(Sync)) is None


def test_same_client_independent_projects_and_fee_revision(app, ready):
    from app.modules.subscriptions import billing
    from test_batch2 import approve_plan

    ready.post("/projects/", data=proposal(name="Second", subscription="100"))
    login(ready, 2)
    for key in (1, 2):
        ready.post(f"/projects/{key}/status", data={"status": "delivered"})
    with app.app_context():
        first, second = db.session.scalars(select(Subscription).order_by(Subscription.id)).all()
        assert first.client_id == second.client_id
        billing.pay(db.session.get(User, 1), 1, payment())
        approve_plan(first.project, proposal(subscription="12", base_id=1, reason="Reprice"))
        assert first.current.fee_minor == 850
        billing.process_due(first.current.next_due)
        assert first.current.fee_minor == 1200
        assert second.status == "suspended" and len(second.periods) == 1
        assert second.current.fee_minor == 10000


def test_concurrent_partial_payments(app, ready):
    from concurrent.futures import ThreadPoolExecutor
    from app.modules.subscriptions import billing

    login(ready, 2)
    ready.post("/projects/1/status", data={"status": "delivered"})

    def attempt(_):
        with app.app_context():
            try:
                billing.pay(db.session.get(User, 1), 1, payment("6"))
                return True
            except ValueError as error:
                assert "exceeds" in str(error)
                return False

    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(attempt, range(2))) == 1
    with app.app_context():
        assert LedgerService.get_balance(2) == 600


def test_delivery_backfill(app, ready):
    from flask_migrate import downgrade, upgrade
    from sqlalchemy import text

    with app.app_context():
        downgrade(revision="b031ee45c812")
        db.session.execute(text("UPDATE projects SET delivered_on = date('now'), status='delivered'"))
        db.session.commit()
        upgrade()
        sub = db.session.scalars(select(Subscription)).one()
        assert sub.current.fee_minor == 850
        assert sub.current.due_on == sub.project.delivered_on
        assert not db.session.execute(text("PRAGMA foreign_key_check")).all()


def test_fee_change_for_restart_and_next_renewal(app, ready):
    from datetime import timedelta
    from app.modules.subscriptions import billing
    from app.modules.ledger.settlement import atomic
    from test_batch2 import approve_plan

    with app.app_context():
        with atomic():
            project = db.session.get(Project, 1)
            project.delivered_on = date.today() - timedelta(days=10)
            sub = billing.start(project, 2)
        actor = db.session.get(User, 1)
        billing.pay(actor, 1, payment("3"), project.delivered_on)
        billing.process_due()
        assert sub.status == "suspended"
        approve_plan(project, proposal(subscription="10", base_id=1, reason="New fee"))
        assert sub.current.fee_minor == 850 and billing.collectible(sub) == 700
        billing.pay(actor, 1, payment("7"))
        assert sub.status == "active" and sub.current.fee_minor == 1000
        assert sub.current.credit_in_minor == 1000
        assert sub.periods[1].fee_minor == 850
        assert LedgerService.get_balance(2) == 1000
