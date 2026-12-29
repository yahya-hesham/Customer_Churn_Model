"""Starts the standalone service:  python run.py"""
import logging

from waitress import serve

from deciva_churn.app import create_app
from deciva_churn.config import Settings

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings.from_env()
    app = create_app(settings)
    logging.getLogger("deciva_churn").info("listening on http://%s:%s", settings.host, settings.port)
    # Twice the limit, so that a slightly too large upload gets the JSON 413 answer instead of a closed connection.
    serve(app, host=settings.host, port=settings.port, threads=8, max_request_body_size=settings.max_upload_mb * 2 * 1024 ** 2, ident=None)
