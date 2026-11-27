from flask import Blueprint, current_app, jsonify, request
from regras import (
    ErroRegraIngresso,
    cancelar_ingresso,
    emitir_ingresso,
    listar_eventos_fila,
    listar_ingressos,
    obter_ingresso,
)

ingressos_bp = Blueprint("ingressos", __name__)


@ingressos_bp.get("/health")
def health():
    """Endpoint de verificação de saúde do microsserviço."""
    return jsonify(
        {
            "servico": "servico_ingressos",
            "status": "ok",
            "porta": current_app.config["SERVICE_PORT"],
        }
    ), 200


@ingressos_bp.get("/ingressos")
def rota_listar_ingressos():
    """Lista ingressos emitidos com filtros opcionais."""
    try:
        evento_id = request.args.get("evento_id")
        participante_id = request.args.get("participante_id")
        status = request.args.get("status")
        ingressos = listar_ingressos(evento_id=evento_id, participante_id=participante_id, status=status)
        return jsonify({"ingressos": ingressos, "total": len(ingressos)}), 200
    except ErroRegraIngresso as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@ingressos_bp.get("/ingressos/<int:ingresso_id>")
def rota_obter_ingresso(ingresso_id):
    """Consulta um ingresso por ID com detalhes enriquecidos de evento e participante."""
    try:
        incluir_detalhes = request.args.get("incluir_detalhes", "true").strip().lower() not in ("false", "0", "nao")
        ingresso = obter_ingresso(ingresso_id, incluir_detalhes=incluir_detalhes)
        return jsonify(ingresso), 200
    except ErroRegraIngresso as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@ingressos_bp.post("/ingressos")
def rota_emitir_ingresso():
    """Emite um novo ingresso orquestrando reservas de vagas, pontos e evento assíncrono."""
    try:
        dados = request.get_json(silent=True)
        fila_eventos = current_app.extensions.get("fila_eventos")
        ingresso = emitir_ingresso(dados, fila_eventos=fila_eventos)
        return jsonify(ingresso), 201
    except ErroRegraIngresso as err:
        corpo = {"erro": err.mensagem}
        if err.compensacao_executada:
            corpo["compensacao_executada"] = True
        return jsonify(corpo), err.status_http


@ingressos_bp.patch("/ingressos/<int:ingresso_id>/cancelar")
def rota_cancelar_ingresso(ingresso_id):
    """Cancela um ingresso existente e estorna vagas e pontos nos demais serviços."""
    try:
        fila_eventos = current_app.extensions.get("fila_eventos")
        ingresso = cancelar_ingresso(ingresso_id, fila_eventos=fila_eventos)
        return jsonify(ingresso), 200
    except ErroRegraIngresso as err:
        corpo = {"erro": err.mensagem}
        if err.compensacao_executada:
            corpo["compensacao_executada"] = True
        return jsonify(corpo), err.status_http


@ingressos_bp.get("/eventos-fila")
def rota_listar_eventos_fila():
    """Lista os eventos assíncronos registrados no Outbox."""
    try:
        status = request.args.get("status")
        eventos = listar_eventos_fila(status=status)
        return jsonify({"eventos_fila": eventos, "total": len(eventos)}), 200
    except ErroRegraIngresso as err:
        return jsonify({"erro": err.mensagem}), err.status_http
