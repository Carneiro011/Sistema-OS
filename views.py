from datetime import datetime, timedelta
from functools import wraps
from collections import defaultdict

from flask import render_template, request, redirect, url_for, flash, abort
from flask_login import (
    LoginManager, login_user, login_required, logout_user,
    current_user
)
from werkzeug.security import generate_password_hash, check_password_hash

from app import app                   # instancia do Flask criada no app.py
from models import db, Usuario, OrdemServico  # seus modelos

# ---------------------------
# Configs para "vencimento"
# ---------------------------
SLA_DIAS = 7               # prazo padrão p/ vencer (abertura + SLA_DIAS)
NEAR_DUE_DIAS = 2          # janela "perto de vencer" (em dias)

# ---------------------------
# Inicializações
# ---------------------------
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"


@login_manager.user_loader
def load_user(user_id):
    return Usuario.query.get(int(user_id))


# Cria tabelas (apenas se não existirem)
with app.app_context():
    db.create_all()


# ---------------------------
# Utilitários / Autorização
# ---------------------------
def _parse_date(value, default=None):
    """
    Aceita 'YYYY-MM-DD' (input type=date) ou 'DD/MM/YYYY'.
    Retorna datetime ou default.
    """
    if not value:
        return default
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            pass
    return default


def admin_required(f):
    """Restrito ao perfil admin."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or current_user.perfil != "admin":
            abort(403)
        return f(*args, **kwargs)
    return decorated_function


def tecnico_required(f):
    """Acesso permitido para técnico e admin."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or current_user.perfil not in ("tecnico", "admin"):
            abort(403)
        return f(*args, **kwargs)
    return decorated


def _due_date(os):
    """Calcula a data de vencimento baseada na abertura + SLA."""
    if not os.data_abertura:
        return None
    return os.data_abertura + timedelta(days=SLA_DIAS)


# ---------------------------
# Rotas gerais / auth
# ---------------------------
@app.route("/", methods=["GET"])
def redirecionarlogin():
    return redirect(url_for("login"))

# HOME dinâmica:
# - admin -> home_admin.html (vencendo, atrasadas, resumo por técnico)
# - técnico -> home.html (com contadores do técnico)
# - usuário -> home.html (atalhos básicos)
@app.route("/home")
@login_required
def home():
    if current_user.perfil == "admin":
        hoje = datetime.utcnow().date()
        pendentes = OrdemServico.query.filter_by(solucionado=False).all()

        vencendo, atrasadas = [], []
        for os in pendentes:
            due = _due_date(os)
            if not due:
                continue
            dias = (due.date() - hoje).days
            if dias < 0:
                atrasadas.append((os, due))
            elif dias <= NEAR_DUE_DIAS:
                vencendo.append((os, due))

        resumo_tecnico = defaultdict(lambda: {"pendentes": 0, "solucionadas": 0})
        for os in OrdemServico.query.all():
            tech = os.tecnico_responsavel or "—"
            if os.solucionado:
                resumo_tecnico[tech]["solucionadas"] += 1
            else:
                resumo_tecnico[tech]["pendentes"] += 1

        return render_template(
            "home_admin.html",
            sla_dias=SLA_DIAS,
            near_due_dias=NEAR_DUE_DIAS,
            vencendo=vencendo,
            atrasadas=atrasadas,
            resumo_tecnico=resumo_tecnico
        )

    # usuários comuns / técnicos
    pend_count = sol_count = 0
    if current_user.perfil == "tecnico":
        tech = (current_user.username or "").strip()
        pend_count = db.session.query(OrdemServico).filter(
            OrdemServico.tecnico_responsavel == tech,
            OrdemServico.solucionado == False
        ).count()
        sol_count = db.session.query(OrdemServico).filter(
            OrdemServico.tecnico_responsavel == tech,
            OrdemServico.solucionado == True
        ).count()

    return render_template(
        "home.html",
        is_tecnico=(current_user.perfil == "tecnico"),
        pend_count=pend_count,
        sol_count=sol_count
    )


@app.route("/cadastro", methods=["GET", "POST"])
def cadastro():
    """
    Cadastro público:
    - Usuários comuns só podem criar perfil 'usuario'.
    - Admin logado pode criar 'tecnico' e 'admin'.
    """
    if request.method == "POST":
        username = request.form["username"].strip()
        senha = request.form["senha"]
        perfil_solicitado = (request.form.get("perfil", "usuario") or "usuario").strip().lower()

        if not username or not senha:
            flash("Informe usuário e senha.")
            return redirect(url_for("cadastro"))

        if Usuario.query.filter_by(username=username).first():
            flash("Usuário já existe!")
            return redirect(url_for("cadastro"))

        if perfil_solicitado in {"tecnico", "admin"}:
            if not current_user.is_authenticated or current_user.perfil != "admin":
                flash("Apenas administradores podem criar usuários 'técnico' ou 'admin'. Criado como 'usuario'.")
                perfil_solicitado = "usuario"

        senha_hash = generate_password_hash(senha)
        novo_usuario = Usuario(username=username, senha=senha_hash, perfil=perfil_solicitado)
        db.session.add(novo_usuario)
        db.session.commit()

        flash(f"Usuário cadastrado com sucesso como '{perfil_solicitado}'. Faça login.")
        return redirect(url_for("login"))

    return render_template("cadastro.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        senha = request.form["senha"]

        usuario = Usuario.query.filter_by(username=username).first()

        if usuario and check_password_hash(usuario.senha, senha):
            login_user(usuario)
            flash("Login realizado com sucesso!")
            return redirect(url_for("home"))
        else:
            flash("Usuário ou senha inválidos!")

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Você saiu do sistema.")
    return redirect(url_for("home"))


@app.route("/recuperar_senha", methods=["GET", "POST"])
def recuperar_senha():
    if request.method == "POST":
        username = request.form["username"].strip()
        nova_senha = request.form["nova_senha"]

        usuario = Usuario.query.filter_by(username=username).first()

        if usuario:
            usuario.senha = generate_password_hash(nova_senha)
            db.session.commit()
            flash("Senha atualizada com sucesso! Faça login.")
            return redirect(url_for("login"))
        else:
            flash("Usuário não encontrado!")

    return render_template("recuperar_senha.html")


# ---------------------------
# Administração de usuários
# ---------------------------
@app.route("/admin/usuarios")
@admin_required
def listar_usuarios():
    usuarios = Usuario.query.all()
    return render_template("usuarios.html", usuarios=usuarios)


@app.route("/admin/usuarios/novo", methods=["GET", "POST"])
@admin_required
def admin_criar_usuario():
    if request.method == "POST":
        username = request.form["username"].strip()
        senha = request.form["senha"]
        perfil = (request.form.get("perfil", "usuario") or "usuario").strip().lower()

        if not username or not senha:
            flash("Informe usuário e senha.")
            return redirect(url_for("admin_criar_usuario"))

        if Usuario.query.filter_by(username=username).first():
            flash("Usuário já existe!")
            return redirect(url_for("admin_criar_usuario"))

        if perfil not in {"usuario", "tecnico", "admin"}:
            perfil = "usuario"

        senha_hash = generate_password_hash(senha)
        novo_usuario = Usuario(username=username, senha=senha_hash, perfil=perfil)
        db.session.add(novo_usuario)
        db.session.commit()

        flash(f"Usuário '{username}' criado como '{perfil}'.")
        return redirect(url_for("listar_usuarios"))

    return render_template("cadastro.html")


# >>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>
# NOVO: Excluir usuário (apenas admin)
# >>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>
@app.route("/admin/usuarios/<int:user_id>/delete", methods=["POST"])
@admin_required
def admin_deletar_usuario(user_id):
    u = Usuario.query.get_or_404(user_id)

    # Não excluir a si mesmo
    if u.id == current_user.id:
        flash("Você não pode excluir seu próprio usuário.")
        return redirect(url_for("listar_usuarios"))

    # Não excluir o último administrador
    if u.perfil == "admin":
        total_admins = Usuario.query.filter_by(perfil="admin").count()
        if total_admins <= 1:
            flash("Não é possível excluir o último administrador.")
            return redirect(url_for("listar_usuarios"))

    # Se for técnico, desatribui suas OS (tecnico_responsavel é texto com username)
    if u.perfil == "tecnico":
        (db.session.query(OrdemServico)
         .filter(OrdemServico.tecnico_responsavel == u.username)
         .update({OrdemServico.tecnico_responsavel: None}, synchronize_session=False))

    db.session.delete(u)
    db.session.commit()
    flash("Usuário excluído com sucesso.")
    return redirect(url_for("listar_usuarios"))
# <<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<


# ---------------------------
# Ordens de Serviço (OS)
# ---------------------------
@app.route("/dashboard")
@login_required
def dashboard():
    pendentes = (OrdemServico.query
                 .filter_by(solucionado=False)
                 .order_by(OrdemServico.id.desc())
                 .all())
    solucionadas = (OrdemServico.query
                    .filter_by(solucionado=True)
                    .order_by(OrdemServico.id.desc())
                    .all())
    return render_template("dashboard_kanban.html",
                           pendentes=pendentes, solucionadas=solucionadas)


@app.route("/os/cadastrar", methods=["GET", "POST"])
@login_required
def criar_os_form():
    if request.method == "POST":
        data_abertura = _parse_date(request.form.get("data_abertura"), default=datetime.utcnow())
        unidade_origem = request.form.get("unidade_origem", "").strip()
        local_prestacao = request.form.get("local_prestacao", "").strip()
        descricao_servicos = request.form.get("descricao_servicos", "").strip()
        entregue_por = request.form.get("entregue_por", "").strip()
        recebido_por = request.form.get("recebido_por", "").strip()
        tecnico_responsavel = request.form.get("tecnico_responsavel", "").strip()
        retirado_por = request.form.get("retirado_por", "").strip()
        solucionado = request.form.get("solucionado") == "on"
        data_solucao = _parse_date(request.form.get("data_solucao"))
        observacoes = request.form.get("observacoes", "").strip()

        if not unidade_origem or not local_prestacao or not descricao_servicos:
            flash("Preencha ao menos: Unidade de origem, Local de prestação e Descrição dos serviços.")
            return redirect(url_for("criar_os_form"))

        if solucionado and not data_solucao:
            data_solucao = datetime.utcnow()

        nova_os = OrdemServico(
            data_abertura=data_abertura,
            unidade_origem=unidade_origem,
            local_prestacao=local_prestacao,
            descricao_servicos=descricao_servicos,
            entregue_por=entregue_por,
            recebido_por=recebido_por,
            tecnico_responsavel=tecnico_responsavel,
            retirado_por=retirado_por,
            solucionado=solucionado,
            data_solucao=data_solucao,
            observacoes=observacoes
        )

        db.session.add(nova_os)
        db.session.commit()
        flash("Ordem de Serviço criada com sucesso!")
        return redirect(url_for("dashboard"))

    tecnicos = (Usuario.query
                .filter_by(perfil="tecnico")
                .order_by(Usuario.username.asc())
                .all())
    return render_template("cadastro_os.html", tecnicos=tecnicos)


@app.route("/os/<int:id>")
@login_required
def visualizar_os(id):
    os_obj = OrdemServico.query.get_or_404(id)
    return render_template("os_detalhe.html", os=os_obj)


@app.route("/os/<int:id>/editar", methods=["GET", "POST"])
@login_required
def editar_os(id):
    os_obj = OrdemServico.query.get_or_404(id)

    if request.method == "POST":
        os_obj.data_abertura = _parse_date(request.form.get("data_abertura"), default=os_obj.data_abertura)
        os_obj.unidade_origem = request.form.get("unidade_origem", os_obj.unidade_origem).strip()
        os_obj.local_prestacao = request.form.get("local_prestacao", os_obj.local_prestacao).strip()
        os_obj.descricao_servicos = request.form.get("descricao_servicos", os_obj.descricao_servicos).strip()
        os_obj.entregue_por = request.form.get("entregue_por", os_obj.entregue_por).strip()
        os_obj.recebido_por = request.form.get("recebido_por", os_obj.recebido_por).strip()
        os_obj.tecnico_responsavel = request.form.get("tecnico_responsavel", os_obj.tecnico_responsavel).strip()
        os_obj.retirado_por = request.form.get("retirado_por", os_obj.retirado_por).strip()
        os_obj.solucionado = request.form.get("solucionado") == "on"
        os_obj.data_solucao = _parse_date(request.form.get("data_solucao"), default=os_obj.data_solucao)
        os_obj.observacoes = request.form.get("observacoes", os_obj.observacoes).strip()

        if os_obj.solucionado and not os_obj.data_solucao:
            os_obj.data_solucao = datetime.utcnow()

        db.session.commit()
        flash("Ordem de Serviço atualizada!")
        return redirect(url_for("visualizar_os", id=os_obj.id))

    tecnicos = (Usuario.query
                .filter_by(perfil="tecnico")
                .order_by(Usuario.username.asc())
                .all())
    return render_template("cadastro_os.html", os=os_obj, modo="editar", tecnicos=tecnicos)


@app.route("/os/<int:id>/solucionar", methods=["POST"])
@login_required
def solucionar_os(id):
    os_obj = OrdemServico.query.get_or_404(id)
    os_obj.solucionado = True
    if not os_obj.data_solucao:
        os_obj.data_solucao = datetime.utcnow()
    db.session.commit()
    flash("OS marcada como solucionada.")
    return redirect(url_for("dashboard"))


@app.route("/os/<int:id>/mover", methods=["POST"])
@login_required
def mover_os(id):
    os_obj = OrdemServico.query.get_or_404(id)
    novo_status = request.form.get("status")

    if novo_status == "solucionada":
        os_obj.solucionado = True
        if not os_obj.data_solucao:
            os_obj.data_solucao = datetime.utcnow()
    elif novo_status == "pendente":
        os_obj.solucionado = False
        os_obj.data_solucao = None

    db.session.commit()
    return {"success": True}


@app.route("/os/delete/<int:id>")
@login_required
def deletar_os(id):
    os_obj = OrdemServico.query.get_or_404(id)
    db.session.delete(os_obj)
    db.session.commit()
    flash("Ordem de Serviço removida com sucesso!")
    return redirect(url_for("dashboard"))


# ---------------------------
# Área do Técnico
# ---------------------------
@app.route("/tecnico")
@tecnico_required
def home_tecnico():
    tech = (current_user.username or "").strip()

    pendentes_qtd = db.session.query(OrdemServico).filter(
        OrdemServico.tecnico_responsavel == tech,
        OrdemServico.solucionado == False
    ).count()

    solucionadas_qtd = db.session.query(OrdemServico).filter(
        OrdemServico.tecnico_responsavel == tech,
        OrdemServico.solucionado == True
    ).count()

    ultimas_pendentes = (OrdemServico.query
                         .filter_by(tecnico_responsavel=tech, solucionado=False)
                         .order_by(OrdemServico.id.desc())
                         .limit(5)
                         .all())

    return render_template(
        "home_tecnico.html",
        tech=tech,
        pendentes_qtd=pendentes_qtd,
        solucionadas_qtd=solucionadas_qtd,
        ultimas_pendentes=ultimas_pendentes
    )


@app.route("/tecnico/minhas-os")
@tecnico_required
def tecnico_minhas_os():
    tech = (current_user.username or "").strip()

    minhas_os = (OrdemServico.query
                 .filter_by(tecnico_responsavel=tech)
                 .order_by(OrdemServico.solucionado.asc(), OrdemServico.id.desc())
                 .all())

    return render_template("tecnico_minhas_os.html", tech=tech, ordens=minhas_os)
