from flask import Blueprint, current_app, jsonify, request
from regras import (
    ErroRegraParticipante,
    alterar_pontos,
    alterar_status_participante,
    atualizar_participante,
    criar_participante,
    listar_notificacoes,
    listar_participantes,
    obter_participante,
    recomendar_eventos_para_participante,
    registrar_notificacao,
    remover_participante,
)

participantes_bp = Blueprint("participantes", __name__)


@participantes_bp.get("/health")
def health():
    """Endpoint de verificação de saúde do microsserviço."""
    return jsonify(
        {
            "servico": "servico_participantes",
            "status": "ok",
            "porta": current_app.config["SERVICE_PORT"],
        }
    ), 200


@participantes_bp.get("/participantes")
def rota_listar_participantes():
    """Lista participantes cadastrados com filtro opcional por ativo."""
    try:
        ativo = request.args.get("ativo")
        participantes = listar_participantes(ativo=ativo)
        return jsonify({"participantes": participantes, "total": len(participantes)}), 200
    except ErroRegraParticipante as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@participantes_bp.get("/participantes/<int:participante_id>")
def rota_obter_participante(participante_id):
    """Busca um participante por ID."""
    try:
        participante = obter_participante(participante_id)
        return jsonify(participante), 200
    except ErroRegraParticipante as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@participantes_bp.post("/participantes")
def rota_criar_participante():
    """Cadastra um novo participante."""
    try:
        dados = request.get_json(silent=True)
        participante = criar_participante(dados)
        return jsonify(participante), 201
    except ErroRegraParticipante as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@participantes_bp.put("/participantes/<int:participante_id>")
def rota_atualizar_participante(participante_id):
    """Atualiza dados de um participante existente."""
    try:
        dados = request.get_json(silent=True)
        participante = atualizar_participante(participante_id, dados)
        return jsonify(participante), 200
    except ErroRegraParticipante as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@participantes_bp.patch("/participantes/<int:participante_id>/status")
def rota_alterar_status_participante(participante_id):
    """Ativa ou desativa um participante."""
    try:
        dados = request.get_json(silent=True)
        participante = alterar_status_participante(participante_id, dados)
        return jsonify(participante), 200
    except ErroRegraParticipante as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@participantes_bp.patch("/participantes/<int:participante_id>/pontos")
def rota_alterar_pontos(participante_id):
    """Credita ou estorna pontos de fidelidade de um participante."""
    try:
        dados = request.get_json(silent=True)
        participante = alterar_pontos(participante_id, dados)
        return jsonify(participante), 200
    except ErroRegraParticipante as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@participantes_bp.delete("/participantes/<int:participante_id>")
def rota_remover_participante(participante_id):
    """Remove um participante cadastrado."""
    try:
        resultado = remover_participante(participante_id)
        return jsonify(resultado), 200
    except ErroRegraParticipante as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@participantes_bp.post("/notificacoes")
def rota_registrar_notificacao():
    """Recebe eventos assíncronos da fila e grava a notificação de forma idempotente."""
    try:
        dados = request.get_json(silent=True)
        notificacao, duplicado = registrar_notificacao(dados)
        return jsonify(notificacao), (200 if duplicado else 201)
    except ErroRegraParticipante as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@participantes_bp.get("/participantes/<int:participante_id>/notificacoes")
def rota_listar_notificacoes(participante_id):
    """Lista as notificações recebidas por um participante."""
    try:
        notificacoes = listar_notificacoes(participante_id)
        return jsonify({"notificacoes": notificacoes, "total": len(notificacoes)}), 200
    except ErroRegraParticipante as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@participantes_bp.get("/participantes/<int:participante_id>/recomendacoes")
def rota_recomendar_eventos(participante_id):
    """Gera recomendações personalizadas de eventos ativos via IA."""
    try:
        resultado = recomendar_eventos_para_participante(participante_id)
        return jsonify(resultado), 200
    except ErroRegraParticipante as err:
        return jsonify({"erro": err.mensagem}), err.status_http
