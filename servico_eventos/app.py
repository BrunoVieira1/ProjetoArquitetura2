import logging
import os
import sys
import time
import uuid
from pathlib import Path

from flask import Flask, g, has_request_context, jsonify, request

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from models import Evento, db  # noqa: E402
from rotas import eventos_bp  # noqa: E402


class FiltroContextoServico(logging.Filter):
    """Injeta nome do serviço e correlation_id em cada registro de log."""

    def __init__(self, nome_servico):
        super().__init__()
        self.nome_servico = nome_servico

    def filter(self, record):
        record.service = self.nome_servico
        if has_request_context():
            record.correlation_id = getattr(g, "correlation_id", "sem-cid")
        else:
            record.correlation_id = "sistema"
        return True


def configurar_logging(nome_servico):
    """Configura formato padronizado de logs para observabilidade distribuída."""
    logger = logging.getLogger(nome_servico)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        formatter = logging.Formatter(
            "[%(asctime)s] [%(levelname)s] [%(service)s] [cid=%(correlation_id)s] %(message)s"
        )
        handler.setFormatter(formatter)
        handler.addFilter(FiltroContextoServico(nome_servico))
        logger.addHandler(handler)
    return logger


def seed_inicial(logger):
    """Insere eventos de exemplo caso o banco esteja vazio."""
    if Evento.query.first() is not None:
        return

    eventos_iniciais = [
        Evento(
            titulo="Summit Sistemas Distribuídos 2026",
            categoria="Tecnologia",
            descricao="Conferência sobre microsserviços, arquiteturas resilientes e mensageria.",
            data_evento="2026-12-05T19:00:00",
            preco_ingresso=80.0,
            vagas_totais=120,
            vagas_disponiveis=118,
            status="ATIVO",
            local_id=1,
        ),
        Evento(
            titulo="Festival Indie Sul",
            categoria="Música",
            descricao="Noite com bandas independentes e praça gastronômica.",
            data_evento="2026-12-12T20:00:00",
            preco_ingresso=150.0,
            vagas_totais=400,
            vagas_disponiveis=400,
            status="ATIVO",
            local_id=2,
        ),
        Evento(
            titulo="Workshop Flask & Microsserviços",
            categoria="Tecnologia",
            descricao="Oficina prática de APIs REST com Python, Flask e SQLite.",
            data_evento="2026-12-18T14:00:00",
            preco_ingresso=45.0,
            vagas_totais=60,
            vagas_disponiveis=60,
            status="ATIVO",
            local_id=1,
        ),
    ]
    db.session.add_all(eventos_iniciais)
    db.session.commit()
    logger.info("Seed inicial concluído com %s eventos.", len(eventos_iniciais))


def criar_app():
    """Factory do microsserviço de eventos."""
    logger = configurar_logging("servico_eventos")
    app = Flask(__name__)

    porta = int(os.environ.get("PORT", "5002"))
    db_padrao = BASE_DIR.joinpath("eventos.db").as_posix()
    database_url = os.environ.get("DATABASE_URL", f"sqlite:///{db_padrao}")

    app.config["SERVICE_PORT"] = porta
    app.config["SQLALCHEMY_DATABASE_URI"] = database_url
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"connect_args": {"timeout": 15}}

    db.init_app(app)
    app.register_blueprint(eventos_bp)

    @app.before_request
    def registrar_inicio():
        g.correlation_id = request.headers.get("X-Correlation-ID") or uuid.uuid4().hex[:12]
        g.inicio_requisicao = time.perf_counter()

    @app.after_request
    def registrar_fim(response):
        cid = getattr(g, "correlation_id", uuid.uuid4().hex[:12])
        response.headers["X-Correlation-ID"] = cid
        inicio = getattr(g, "inicio_requisicao", None)
        duracao_ms = (time.perf_counter() - inicio) * 1000 if inicio else 0.0
        logger.info("%s %s -> %s (%.2fms)", request.method, request.path, response.status_code, duracao_ms)
        return response

    @app.errorhandler(404)
    def erro_404(_err):
        return jsonify({"erro": "Rota não encontrada no serviço de eventos."}), 404

    @app.errorhandler(405)
    def erro_405(_err):
        return jsonify({"erro": "Método HTTP não permitido para esta rota."}), 405

    @app.errorhandler(500)
    def erro_500(err):
        logger.exception("Erro interno inesperado: %s", err)
        return jsonify({"erro": "Erro interno no serviço de eventos."}), 500

    with app.app_context():
        db.create_all()
        if os.environ.get("SEED_DB", "true").strip().lower() in ("true", "1", "sim"):
            seed_inicial(logger)

    return app


app = criar_app()

if __name__ == "__main__":
    porta = app.config["SERVICE_PORT"]
    app.run(host="0.0.0.0", port=porta, debug=False, use_reloader=False)
