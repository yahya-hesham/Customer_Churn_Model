"""Standalone host: root health endpoints plus the churn Blueprint."""
from __future__ import annotations

from flask import Flask, jsonify

from .api import create_blueprint
from .config import Settings
from .openapi import build_openapi
from .runs import RunService


def create_app(settings: Settings | None = None) -> Flask:
    app = Flask("deciva_churn_host", static_folder=None)
    app.json.sort_keys = False
    service = RunService(settings or Settings.from_env()).start()
    app.extensions["deciva_churn"] = service
    app.register_blueprint(create_blueprint(service))

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    @app.get("/ready")
    def ready():
        if service.ready:
            return jsonify(status="ready", model=service.model.info(), problem=None)
        problem = service.model_problem
        return jsonify(status="not_ready", model=None, problem={"code": problem.code, "message": problem.message} if problem else
                       {"code": "WORKER_STOPPED", "message": "The worker is not running."}), 503

    @app.get("/openapi.json")
    def openapi():
        return jsonify(build_openapi())

    @app.errorhandler(404)
    def not_found(_):
        return jsonify(error={"code": "NOT_FOUND", "message": "No such address.", "details": {}, "request_id": None}), 404

    return app
