from datetime import date

from app.core.money import to_minor_units
from app.extensions import db
from app.modules.ledger.service import LedgerService
from app.modules.ledger.settlement import atomic
from .models import Expense, ExpenseCategory


def add_category(name, actor):
    name = name.strip()
    if not 1 <= len(name) <= 80:
        raise ValueError("Enter a category of up to 80 characters.")
    with atomic():
        db.session.add(ExpenseCategory(name=name, created_by_user_id=actor))


def record_expense(category_id, reference, description, project, incurred_on, amount, actor, project_id=None):
    reference, description, project = reference.strip(), description.strip(), project.strip()
    if not 1 <= len(reference) <= 100 or not 1 <= len(description) <= 255 or len(project) > 100:
        raise ValueError("Check the expense reference, description and project.")
    try:
        incurred = date.fromisoformat(incurred_on)
    except ValueError:
        raise ValueError("Enter a valid expense date.")
    minor = to_minor_units(amount)
    LedgerService.validate_amount(minor)
    with atomic():
        if not category_id or not db.session.get(ExpenseCategory, category_id):
            raise ValueError("Select an expense category.")
        if project_id:
            from app.modules.projects.models import Project
            from app.modules.projects.service import identifier
            project_id = identifier(project_id)
            if not db.session.get(Project, project_id):
                raise ValueError("Unknown project.")
        db.session.add(Expense(
            project_id=project_id or None,
            category_id=category_id, reference=reference, description=description,
            project_reference=project or None, incurred_on=incurred,
            amount_minor=minor, created_by_user_id=actor
        ))
