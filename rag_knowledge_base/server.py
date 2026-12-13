"""Flask 服务器入口：python server.py

启动后可访问：
    http://localhost:5000/          前端页面
    http://localhost:5000/api/vector/...   REST API
"""

import os

from dotenv import load_dotenv
from flask import Flask, send_from_directory
from flask_cors import CORS

from api_integration import vector_bp

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def create_app() -> Flask:
    app = Flask(
        __name__,
        static_folder=os.path.join(BASE_DIR, "static"),
        static_url_path="/static",
    )
    CORS(app)
    app.register_blueprint(vector_bp)

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    return app


app = create_app()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "0") == "1"
    app.run(host="0.0.0.0", port=port, debug=debug)
