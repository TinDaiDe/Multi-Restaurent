from app.model.operations import AuditLog


def record(db, actor_id, action, entity_type, entity_id, *, before=None, after=None, reason=None):
    db.add(AuditLog(actor_id=actor_id, action=action, entity_type=entity_type,
                    entity_id=str(entity_id), before=before, after=after, reason=reason))
