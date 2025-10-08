# views.py
from datetime import datetime, timedelta
from functools import wraps
from collections import defaultdict

from flask import (
    render_template, request, redirect, url_for, flash, abort, jsonify
)
from flask_login import (
    LoginManager, login_user, login_required, logout_user, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash

from app import app
from models import db, Usuario, OrdemServico, PERFIS_VALIDOS

# =========================
# Configs gerais
# =========================
SLA_DIAS = 7          # abertura + SLA define "vencimento"
NEAR_DUE_DIAS = 2     # janela "perto de vencer" (em dias)


# =========================
# Login Manager
# =========================
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(Usuario, int(user_id))


# =========================
# Helpers
# =========================
def _parse_date(value, default=None):
    """Aceita 'YYYY-MM-DD' (input type=date) ou 'DD/MM/YYYY'."""
    if not value:
        return default
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            pass
    return default


def _due_date(os_obj):
    """Data de vencimento baseada na abertura + SLA."""
    if not os_obj.data_abertura:
        return None
    return os_obj.data_abertura + timedelta(days=SLA_DIAS)


def roles_required(*roles):
    """Permite acesso se o usuário estiver logado e tiver um dos papéis informados."""
    def deco(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated or current_user.perfil not in roles:
                abort(403)
            return f(*args, **kwargs)
        return wrapped
    return deco


# atalhos específicos
admin_required = roles_required("admin")
tecnico_or_admin_required = roles_required("admin", "tecnico")
staff_required = roles_required("admin", "tecnico", "comunicacao")  # ex.: dashboard
comunicacao_or_admin_required = roles_required("admin", "comunicacao")


# =========================
# Rotas de autenticação
# =========================
@app.route("/", methods=["GET"])
def root_redirect():
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        senha = request.form.get("senha") or ""
        user = Usuario.query.filter_by(username=username).first()

        if user and check_password_hash(user.senha, senha):
            login_user(user)
            flash("Login realizado com sucesso!", "success")
            return redirect(url_for("home"))

        # <<< AQUI: erro de senha/usuário
        flash("Usuário ou senha inválidos!", "error")
        # opcional: voltar com 401
        # return render_template("login.html"), 401

    return render_template("login.html")



@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Você saiu do sistema.", "success")
    return redirect(url_for("login"))


# =========================
# Home dinâmica
# =========================
@app.route("/home")
@login_required
def home():
    # Admin: visão com prazos + resumo por técnico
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

    # Técnico: visão com seus contadores
    if current_user.perfil == "tecnico":
        tech = current_user.username.strip()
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
            is_tecnico=True,
            pend_count=pend_count,
            sol_count=sol_count
        )

    # Comunicação: atalho para o dashboard (ou um home próprio)
    if current_user.perfil == "comunicacao":
        return redirect(url_for("home_comunicacao"))

    # fallback
    return redirect(url_for("dashboard"))


# =========================
# Área da Comunicação
# =========================
@app.route("/comunicacao")
@comunicacao_or_admin_required
def home_comunicacao():
    """
    Home da Comunicação:
      - Acesso rápido ao Kanban com filtro por técnico
      - Contadores gerais
    """
    filtro_tec = (request.args.get("tecnico") or "").strip()
    base_q = OrdemServico.query
    if filtro_tec:
        base_q = base_q.filter(OrdemServico.tecnico_responsavel == filtro_tec)

    total_pend = base_q.filter_by(solucionado=False).count()
    total_sol = base_q.filter_by(solucionado=True).count()
    tecnicos = Usuario.query.filter_by(perfil="tecnico").order_by(Usuario.username.asc()).all()

    return render_template(
        "home_comunicacao.html",
        tecnicos=tecnicos,
        filtro_tec=filtro_tec,
        total_pend=total_pend,
        total_sol=total_sol
    )


# =========================
# Administração de usuários (apenas admin)
# =========================
@app.route("/admin/usuarios")
@admin_required
def listar_usuarios():
    usuarios = Usuario.query.order_by(Usuario.perfil.desc(), Usuario.username.asc()).all()
    return render_template("usuarios.html", usuarios=usuarios)

@app.route("/admin/usuarios/novo", methods=["GET", "POST"])
@admin_required
def admin_criar_usuario():
    """
    Admin cria usuários com perfil: admin, tecnico ou comunicacao.
    """
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        senha = request.form.get("senha") or ""
        perfil = (request.form.get("perfil") or "tecnico").strip().lower()

        if not username or not senha:
            flash("Informe usuário e senha.", "error")
            return redirect(url_for("admin_criar_usuario"))

        if perfil not in PERFIS_VALIDOS:
            flash("Perfil inválido.", "error")
            return redirect(url_for("admin_criar_usuario"))

        if Usuario.query.filter_by(username=username).first():
            flash("Já existe um usuário com esse username.", "error")
            return redirect(url_for("admin_criar_usuario"))

        novo = Usuario(username=username, senha=generate_password_hash(senha), perfil=perfil)
        db.session.add(novo)
        db.session.commit()
        flash(f"Usuário '{username}' criado como '{perfil}'.", "success")
        return redirect(url_for("listar_usuarios"))

    return render_template("admin_usuario_form.html")  # username/senha/perfil

@app.route("/admin/usuarios/<int:uid>/alterar-perfil", methods=["POST"])
@admin_required
def admin_usuarios_alterar_perfil(uid):
    user = db.session.get(Usuario, uid) or abort(404)
    novo_perfil = (request.form.get("perfil") or "").strip().lower()

    if novo_perfil not in PERFIS_VALIDOS:
        flash("Perfil inválido.", "error")
        return redirect(url_for("listar_usuarios"))

    # Proteção: não deixar o sistema sem admin
    if user.perfil == "admin" and novo_perfil != "admin":
        total_admins = Usuario.query.filter_by(perfil="admin").count()
        if total_admins <= 1:
            flash("Não é possível remover o único admin do sistema.", "error")
            return redirect(url_for("listar_usuarios"))

    user.perfil = novo_perfil
    db.session.commit()
    flash(f"Perfil de '{user.username}' alterado para '{novo_perfil}'.", "success")
    return redirect(url_for("listar_usuarios"))

@app.route("/admin/usuarios/<int:uid>/reset-senha", methods=["POST"])
@admin_required
def admin_usuarios_reset_senha(uid):
    user = db.session.get(Usuario, uid) or abort(404)
    nova = request.form.get("nova_senha") or ""
    if not nova:
        flash("Informe a nova senha.", "error")
        return redirect(url_for("listar_usuarios"))

    user.senha = generate_password_hash(nova)
    db.session.commit()
    flash(f"Senha de '{user.username}' atualizada.", "success")
    return redirect(url_for("listar_usuarios"))

@app.route("/admin/usuarios/<int:uid>/excluir", methods=["POST"])
@admin_required
def admin_usuarios_excluir(uid):
    
    user = db.session.get(Usuario, uid) or abort(404)

    if user.id == current_user.id:
        flash("Você não pode excluir a si mesmo.", "error")
        return redirect(url_for("listar_usuarios"))

    if user.perfil == "admin":
        total_admins = Usuario.query.filter_by(perfil="admin").count()
        if total_admins <= 1:
            flash("Não é possível excluir o último admin.", "error")
            return redirect(url_for("listar_usuarios"))

    db.session.delete(user)
    db.session.commit()
    flash(f"Usuário '{user.username}' excluído.", "success")
    return redirect(url_for("listar_usuarios"))


# =========================
# Ordens de Serviço (kanban + CRUD)
# =========================
@app.route("/dashboard")
@staff_required
def dashboard():
    """
    Kanban (todos os perfis de staff):
      - Filtro opcional: /dashboard?tecnico=nome
    """
    filtro_tec = (request.args.get("tecnico") or "").strip()
    base_q = OrdemServico.query
    if filtro_tec:
        base_q = base_q.filter(OrdemServico.tecnico_responsavel == filtro_tec)

    pendentes = base_q.filter_by(solucionado=False).order_by(OrdemServico.id.desc()).all()
    solucionadas = base_q.filter_by(solucionado=True).order_by(OrdemServico.id.desc()).all()

    tecnicos = Usuario.query.filter_by(perfil="tecnico").order_by(Usuario.username.asc()).all()
    return render_template("dashboard_kanban.html",
                           pendentes=pendentes,
                           solucionadas=solucionadas,
                           tecnicos=tecnicos,
                           filtro_tec=filtro_tec)


@app.route("/os/cadastrar", methods=["GET", "POST"])
@login_required
def criar_os_form():
    if request.method == "POST":
        data_abertura = _parse_date(request.form.get("data_abertura"), default=datetime.utcnow())
        unidade_origem = (request.form.get("unidade_origem") or "").strip()
        local_prestacao = (request.form.get("local_prestacao") or "").strip()
        descricao_servicos = (request.form.get("descricao_servicos") or "").strip()
        entregue_por = (request.form.get("entregue_por") or "").strip()
        recebido_por = (request.form.get("recebido_por") or "").strip()
        tecnico_responsavel = (request.form.get("tecnico_responsavel") or "").strip()
        retirado_por = (request.form.get("retirado_por") or "").strip()
        tipo_equipamento = (request.form.get("tipo_equipamento") or "Outro").strip()
        solucionado = request.form.get("solucionado") == "on"
        data_solucao = _parse_date(request.form.get("data_solucao"))
        observacoes = (request.form.get("observacoes") or "").strip()

        if not unidade_origem or not local_prestacao or not descricao_servicos:
            flash("Preencha ao menos: Unidade de origem, Local de prestação e Descrição dos serviços.", "error")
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
            tipo_equipamento=tipo_equipamento,
            solucionado=solucionado,
            data_solucao=data_solucao,
            observacoes=observacoes
        )
        db.session.add(nova_os)
        db.session.commit()
        flash("Ordem de Serviço criada com sucesso!", "success")
        return redirect(url_for("dashboard"))

    tecnicos = Usuario.query.filter_by(perfil="tecnico").order_by(Usuario.username.asc()).all()
    return render_template("cadastro_os.html", tecnicos=tecnicos)


@app.route("/os/<int:id>")
@login_required
def visualizar_os(id):
    os_obj = db.session.get(OrdemServico, id) or abort(404)
    return render_template("os_detalhe.html", os=os_obj)


@app.route("/os/<int:id>/editar", methods=["GET", "POST"])
@login_required
def editar_os(id):
    os_obj = db.session.get(OrdemServico, id) or abort(404)

    if request.method == "POST":
        os_obj.data_abertura = _parse_date(request.form.get("data_abertura"), default=os_obj.data_abertura)
        os_obj.unidade_origem = (request.form.get("unidade_origem") or os_obj.unidade_origem).strip()
        os_obj.local_prestacao = (request.form.get("local_prestacao") or os_obj.local_prestacao).strip()
        os_obj.descricao_servicos = (request.form.get("descricao_servicos") or os_obj.descricao_servicos).strip()
        os_obj.entregue_por = (request.form.get("entregue_por") or os_obj.entregue_por).strip()
        os_obj.recebido_por = (request.form.get("recebido_por") or os_obj.recebido_por).strip()
        os_obj.tecnico_responsavel = (request.form.get("tecnico_responsavel") or os_obj.tecnico_responsavel).strip()
        os_obj.retirado_por = (request.form.get("retirado_por") or os_obj.retirado_por).strip()
        os_obj.tipo_equipamento = (request.form.get("tipo_equipamento") or os_obj.tipo_equipamento).strip()
        os_obj.solucionado = request.form.get("solucionado") == "on"
        os_obj.data_solucao = _parse_date(request.form.get("data_solucao"), default=os_obj.data_solucao)
        os_obj.observacoes = (request.form.get("observacoes") or os_obj.observacoes).strip()

        if os_obj.solucionado and not os_obj.data_solucao:
            os_obj.data_solucao = datetime.utcnow()

        db.session.commit()
        flash("Ordem de Serviço atualizada!", "success")
        return redirect(url_for("visualizar_os", id=os_obj.id))

    tecnicos = Usuario.query.filter_by(perfil="tecnico").order_by(Usuario.username.asc()).all()
    return render_template("cadastro_os.html", os=os_obj, modo="editar", tecnicos=tecnicos)


@app.route("/os/<int:id>/solucionar", methods=["POST"])
@login_required
def solucionar_os(id):
    os_obj = db.session.get(OrdemServico, id) or abort(404)
    os_obj.solucionado = True
    if not os_obj.data_solucao:
        os_obj.data_solucao = datetime.utcnow()
    db.session.commit()
    flash("OS marcada como solucionada.", "success")
    return redirect(url_for("dashboard"))


@app.route("/os/<int:id>/mover", methods=["POST"])
@staff_required
def mover_os(id):
    """Endpoint para mover no Kanban (AJAX). status=pendente|solucionada"""
    os_obj = db.session.get(OrdemServico, id) or abort(404)
    novo_status = request.form.get("status")
    if novo_status == "solucionada":
        os_obj.solucionado = True
        if not os_obj.data_solucao:
            os_obj.data_solucao = datetime.utcnow()
    elif novo_status == "pendente":
        os_obj.solucionado = False
        os_obj.data_solucao = None
    db.session.commit()
    return jsonify(success=True)


@app.route("/os/delete/<int:id>")
@login_required
def deletar_os(id):
    os_obj = db.session.get(OrdemServico, id) or abort(404)
    db.session.delete(os_obj)
    db.session.commit()
    flash("Ordem de Serviço removida com sucesso!", "success")
    return redirect(url_for("dashboard"))


# =========================
# Área do Técnico
# =========================
@app.route("/tecnico")
@tecnico_or_admin_required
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
                         .limit(5).all())
    return render_template(
        "home_tecnico.html",
        tech=tech,
        pendentes_qtd=pendentes_qtd,
        solucionadas_qtd=solucionadas_qtd,
        ultimas_pendentes=ultimas_pendentes
    )


@app.route("/tecnico/minhas-os")
@tecnico_or_admin_required
def tecnico_minhas_os():
    tech = (current_user.username or "").strip()
    minhas_os = (OrdemServico.query
                 .filter_by(tecnico_responsavel=tech)
                 .order_by(OrdemServico.solucionado.asc(), OrdemServico.id.desc())
                 .all())
    return render_template("tecnico_minhas_os.html", tech=tech, ordens=minhas_os)
  



  #are comunicacao
  
@app.route("/comunicacao")
@roles_required("admin","comunicacao")   # ou staff_required, se quiser incluir técnicos
def comunicacao_home():
    filtro_tec = (request.args.get("tecnico") or "").strip()

    base = OrdemServico.query
    if filtro_tec:
        base = base.filter(OrdemServico.tecnico_responsavel == filtro_tec)

    pend_qtd = base.filter_by(solucionado=False).count()
    sol_qtd  = base.filter_by(solucionado=True).count()

    ultimas = (base.filter_by(solucionado=False)
                    .order_by(OrdemServico.id.desc())
                    .limit(8).all())

    tecnicos = Usuario.query.filter_by(perfil="tecnico").order_by(Usuario.username.asc()).all()

    return render_template("home_comunicacao.html",
                           tecnicos=tecnicos,
                           filtro_tec=filtro_tec,
                           pend_qtd=pend_qtd,
                           sol_qtd=sol_qtd,
                           ultimas=ultimas)
