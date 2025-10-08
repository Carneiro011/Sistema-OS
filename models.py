# models.py
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from sqlalchemy.sql import func
from sqlalchemy import CheckConstraint
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

# ---- Catálogo (pode usar no <select> do formulário)
TIPOS_EQUIPAMENTO = [
    "Computador", "Notebook", "Impressora", "Scanner",
    "Roteador/Switch", "Servidor", "Nobreak",
    "Câmera", "Telefone IP", "Outro"
]

# Perfis válidos no sistema
PERFIS_VALIDOS = ("admin", "tecnico", "comunicacao")


class Usuario(UserMixin, db.Model):
    __tablename__ = "usuario"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    senha = db.Column(db.String(255), nullable=False)

    # Agora com 'comunicacao' (default técnico)
    perfil = db.Column(
        db.String(20),
        nullable=False,
        server_default="tecnico",
        default="tecnico",
        index=True,
    )

    criado_em = db.Column(db.DateTime(timezone=True), server_default=func.now())
    atualizado_em = db.Column(db.DateTime(timezone=True), onupdate=func.now())

    __table_args__ = (
        CheckConstraint(
            "perfil IN ('admin','tecnico','comunicacao')",
            name="ck_usuario_perfil_valido",
        ),
    )

    # helpers de senha
    def set_password(self, raw: str):
        self.senha = generate_password_hash(raw)

    def check_password(self, raw: str) -> bool:
        return check_password_hash(self.senha, raw)

    # flags de papel
    @property
    def is_admin(self): return self.perfil == "admin"

    @property
    def is_tecnico(self): return self.perfil == "tecnico"

    @property
    def is_comunicacao(self): return self.perfil == "comunicacao"

    def __repr__(self):
        return f"<Usuario id={self.id} {self.username} perfil={self.perfil}>"


class OrdemServico(db.Model):
    __tablename__ = "ordem_servico"

    id = db.Column(db.Integer, primary_key=True)

    data_abertura = db.Column(db.DateTime(timezone=True), nullable=True)
    unidade_origem = db.Column(db.String(120), nullable=False)
    local_prestacao = db.Column(db.String(120), nullable=False)
    descricao_servicos = db.Column(db.Text, nullable=False)

    entregue_por = db.Column(db.String(120))
    recebido_por = db.Column(db.String(120))

    # Mantemos por NOME do técnico por enquanto (mais simples para você agora)
    tecnico_responsavel = db.Column(db.String(80), index=True)

    retirado_por = db.Column(db.String(120))

    # novo campo já existente no seu arquivo
    tipo_equipamento = db.Column(
        db.String(50),
        nullable=False,
        default="Outro",
        server_default="Outro"
    )

    solucionado = db.Column(db.Boolean, nullable=False, default=False, server_default="0", index=True)
    data_solucao = db.Column(db.DateTime(timezone=True))
    observacoes = db.Column(db.Text)

    criado_em = db.Column(db.DateTime(timezone=True), server_default=func.now())
    atualizado_em = db.Column(db.DateTime(timezone=True), onupdate=func.now())

    def __repr__(self):
        return f"<OS id={self.id} tipo={self.tipo_equipamento} tecnico={self.tecnico_responsavel} sol={self.solucionado}>"
