from flask import Blueprint, current_app, jsonify, request
from regras import (
    ErroValidacao,
    alterar_status_local,
    atualizar_local,
    criar_local,
    listar_locais,
    obter_local,
    remover_local,
)

locais_bp = Blueprint("locais", __name__)


@locais_bp.get("/health")
def health():
    """Endpoint de verificação de saúde do microsserviço."""
    return jsonify(
        {
            "servico": "servico_locais",
            "status": "ok",
            "porta": current_app.config["SERVICE_PORT"],
        }
    ), 200


@locais_bp.get("/locais")
def rota_listar_locais():
    """Lista locais cadastrados com filtros opcionais."""
    try:
        ativo = request.args.get("ativo")
        cidade = request.args.get("cidade")
        locais = listar_locais(ativo=ativo, cidade=cidade)
        return jsonify({"locais": locais, "total": len(locais)}), 200
    except ErroValidacao as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@locais_bp.get("/locais/<int:local_id>")
def rota_obter_local(local_id):
    """Busca um local específico por ID."""
    try:
        local = obter_local(local_id)
        return jsonify(local), 200
    except ErroValidacao as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@locais_bp.post("/locais")
def rota_criar_local():
    """Cadastra um novo local."""
    try:
        dados = request.get_json(silent=True)
        local = criar_local(dados)
        return jsonify(local), 201
    except ErroValidacao as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@locais_bp.put("/locais/<int:local_id>")
def rota_atualizar_local(local_id):
    """Atualiza os dados de um local existente."""
    try:
        dados = request.get_json(silent=True)
        local = atualizar_local(local_id, dados)
        return jsonify(local), 200
    except ErroValidacao as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@locais_bp.patch("/locais/<int:local_id>/status")
def rota_alterar_status_local(local_id):
    """Ativa ou desativa um local."""
    try:
        dados = request.get_json(silent=True)
        local = alterar_status_local(local_id, dados)
        return jsonify(local), 200
    except ErroValidacao as err:
        return jsonify({"erro": err.mensagem}), err.status_http


@locais_bp.delete("/locais/<int:local_id>")
def rota_remover_local(local_id):
    """Remove um local cadastrado."""
    try:
        resultado = remover_local(local_id)
        return jsonify(resultado), 200
    except ErroValidacao as err:
        return jsonify({"erro": err.mensagem}), err.status_http
