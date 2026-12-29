from flask import jsonify, render_template, request, current_app
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException
from app.extensions import db


def register_error_handlers(app):
    @app.errorhandler(CSRFError)
    def handle_csrf(_error):
        if request.path.startswith("/api/"):
            return jsonify(error="Invalid or expired CSRF token"), 400
        return render_template("errors/error.html", code=400, message="Invalid or expired form token. Reload and try again."), 400

    @app.errorhandler(HTTPException)
    def handle_http(error):
        if request.path.startswith("/api/"):
            response = error.get_response()
            response.set_data(current_app.json.dumps({"error": error.name, "status": error.code}))
            response.content_type = "application/json"
            return response
        response = error.get_response()
        response.set_data(render_template("errors/error.html", code=error.code, message=error.name))
        response.content_type = "text/html; charset=utf-8"
        return response

    @app.errorhandler(500)
    def handle_internal(_error):
        # Do not expose stack traces or database internals to the browser.
        db.session.rollback()
        if request.path.startswith("/api/"):
            return jsonify(error="Internal server error"), 500
        return render_template("errors/error.html", code=500, message="An unexpected error occurred."), 500
