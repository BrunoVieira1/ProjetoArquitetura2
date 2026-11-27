from flask import Blueprint, current_app, jsonify, request
from regras import (
    ErroRegraEvento,
    alterar_status_evento,
    alterar_vagas,
    atualizar_evento,
    criar_evento,
    listar_eventos,
    obter_evento,
    remover_evento,
)

eventos_bp = Blueprint("eventos", __name__)


@eventos_bp.get("/health")
def health():
    """Endpoint de verificação de saúde do microsserviço."""
    return jsonify(
        {
            "servico": "servico_eventos",
            "status": "ok",
            "porta": current_app.config["SERVICE_PORT"],
        }
    ), 200


@eventos_bp.get("/eventos")
def rota_listar_eventos():
    """Lista eventos cadastrados com filtros opcionais."""
    try:
        status = request.args.get("status")
        categoria = request.args.get("categoria")
        eventos = listar_eventos(status=status, categoria=categoria)
        return jsonify({"eventos": eventos, "total": len(eventos)}), 200
    except ErroRegraEvento as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@eventos_bp.get("/eventos/<int:evento_id>")
def rota_obter_evento(evento_id):
    """Busca um evento por ID enriquecido com informações do local."""
    try:
        incluir_local = request.args.get("incluir_local", "true").strip().lower() not in ("false", "0", "nao")
        evento = obter_evento(evento_id, incluir_local=incluir_local)
        return jsonify(evento), 200
    except ErroRegraEvento as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@eventos_bp.post("/eventos")
def rota_criar_evento():
    """Cadastra um evento após validar o local via requisição HTTP."""
    try:
        dados = request.get_json(silent=True)
        evento = criar_evento(dados)
        return jsonify(evento), 201
    except ErroRegraEvento as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@eventos_bp.put("/eventos/<int:evento_id>")
def rota_atualizar_evento(evento_id):
    """Atualiza os dados de um evento."""
    try:
        dados = request.get_json(silent=True)
        evento = atualizar_evento(evento_id, dados)
        return jsonify(evento), 200
    except ErroRegraEvento as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@eventos_bp.patch("/eventos/<int:evento_id>/vagas")
def rota_alterar_vagas(evento_id):
    """Reserva ou estorna vagas disponíveis de um evento."""
    try:
        dados = request.get_json(silent=True)
        evento = alterar_vagas(evento_id, dados)
        return jsonify(evento), 200
    except ErroRegraEvento as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@eventos_bp.patch("/eventos/<int:evento_id>/status")
def rota_alterar_status_evento(evento_id):
    """Altera o status operacional de um evento."""
    try:
        dados = request.get_json(silent=True)
        evento = alterar_status_evento(evento_id, dados)
        return jsonify(evento), 200
    except ErroRegraEvento as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@eventos_bp.delete("/eventos/<int:evento_id>")
def rota_remover_evento(evento_id):
    """Remove um evento cadastrado."""
    try:
        resultado = remover_evento(evento_id)
        return jsonify(resultado), 200
    except ErroRegraEvento as err:
        return jsonify({"erro": err.mensagem}), err.status_http
