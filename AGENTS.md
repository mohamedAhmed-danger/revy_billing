# RevyAI Finance
Read docs/BUSINESS_RULES.md and docs/IMPLEMENTATION_PLAN.md before changing behavior.
Keep Python 3.13, the Flask factory, modular blueprints, Jinja and vanilla JS. Register models for Alembic and protect writes with CSRF and roles_required. Keep business rules in services. Acquire SQLite write locks before balance or allocation checks. LedgerService flushes, the calling service commits or rolls back the whole operation.
Run myenv/Scripts/python -m pytest using temporary SQLite fixtures. Verify migration upgrades on disposable databases only. Preserve instance data, migration history and local work. Never commit secrets or deploy or push without authorization. Ask before deciding unresolved financial policy.
