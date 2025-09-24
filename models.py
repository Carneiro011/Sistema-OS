# models.py
from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin

db = SQLAlchemy()

class Usuario(db.Model, UserMixin):
    __tablename__ = "usuario"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    # hashes de senha podem passar de 120 chars; use 255
    senha = db.Column(db.String(255), nullable=False)
    # "usuario" | "tecnico" | "admin"
    perfil = db.Column(db.String(20), nullable=False, default="usuario")

class OrdemServico(db.Model):
    __tablename__ = "ordem_servico"
    id = db.Column(db.Integer, primary_key=True)

    # Estrutura nova
    data_abertura      = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    unidade_origem     = db.Column(db.String(120), nullable=False)
    local_prestacao    = db.Column(db.String(120), nullable=False)
    descricao_servicos = db.Column(db.Text,       nullable=False)

    entregue_por        = db.Column(db.String(120))
    recebido_por        = db.Column(db.String(120))
    tecnico_responsavel = db.Column(db.String(120))
    retirado_por        = db.Column(db.String(120))

    solucionado  = db.Column(db.Boolean, nullable=False, default=False)
    data_solucao = db.Column(db.DateTime)

    observacoes = db.Column(db.Text)
