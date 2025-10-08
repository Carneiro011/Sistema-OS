from app import app
from models import db, Usuario
from werkzeug.security import generate_password_hash

USERNAME = "admin"
PASSWORD = "AdminGUI"

with app.app_context():
    if Usuario.query.filter_by(username=USERNAME).first():
        print(f"Usuário '{USERNAME}' já existe.")
    else:
        u = Usuario(username=USERNAME, senha=generate_password_hash(PASSWORD), perfil="admin")
        db.session.add(u)
        db.session.commit()
        print(f"Admin '{USERNAME}' criado.")
