from gevent import monkey

monkey.patch_all()

from app import create_app  # noqa: E402

app = create_app()

from app.modules.alerts import monitor

monitor.start(app)

# Deployment jobs live in this process, so any still marked as running were cut off by a restart.
with app.app_context():
    from app.modules.apps.service import close_interrupted

    try:
        close_interrupted()
    except Exception:  # the database may still be starting; requests will report it
        app.logger.exception("Could not close interrupted deployments")
