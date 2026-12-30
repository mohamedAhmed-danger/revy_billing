from sqlalchemy import select

from app.extensions import db
from app.modules.ledger.settlement import atomic
from app.modules.projects.models import Project
from .models import Sync
from . import transport


def history(project_id):
    return select(Sync).where(Sync.project_id == project_id).order_by(Sync.id.desc())


def latest(project):
    return db.session.scalar(history(project.id).where(
        Sync.agreement_id == project.current.id, Sync.remote_status.is_not(None)
    ).limit(1))


def record(project_id, agreement_id, actor_id, operation, result=None, error=None):
    with atomic():
        row = Sync(project_id=project_id, agreement_id=agreement_id,
                   actor_id=actor_id, operation=operation, error=error)
        if result is not None:
            row.remote_status = result["status"]
            row.usage_units = result["usage_units"]
            row.cost_minor = result["cost_minor"]
        db.session.add(row)


def sync(project_id, actor_id=None):
    project = db.session.get(Project, project_id, populate_existing=True)
    if not project or not project.current.endpoint:
        raise ValueError("Project has no monitoring endpoint.")
    agreement_id, endpoint = project.current.id, project.current.endpoint
    # Never hold the SQLite writer lock during remote I/O.
    db.session.rollback()
    try:
        result = transport.fetch(project_id, endpoint)
    except transport.RemoteError as error:
        record(project_id, agreement_id, actor_id, "read", error=str(error))
        return False
    record(project_id, agreement_id, actor_id, "read", result)
    return True
