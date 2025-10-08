# app.py
import os
from flask import Flask
from flask_migrate import Migrate
from models import db

app = Flask(__name__, instance_relative_config=True)

# garante que a pasta instance exista
os.makedirs(app.instance_path, exist_ok=True)

app.config["SECRET_KEY"] = "chave-secreta"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(app.instance_path, "database.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)
migrate = Migrate(app, db)

from views import *  # importa rotas depois de init_app/migrate

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=6060, debug=True)
