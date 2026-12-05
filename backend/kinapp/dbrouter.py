class NikiRouter:
    """La BDD de niki n'est jamais migrée ni écrite par Kinapp."""

    def db_for_write(self, model, **hints):
        return "default"

    def allow_migrate(self, db, app_label, **hints):
        return db == "default"
