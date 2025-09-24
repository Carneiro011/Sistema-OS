from flask import Flask
from flask_migrate import Migrate
from models import db

app = Flask(__name__)
app.config['SECRET_KEY'] = 'chave-secreta'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)         # ✅ só aqui
migrate = Migrate(app, db)

from views import *      # importa rotas

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=6060, debug=True)
