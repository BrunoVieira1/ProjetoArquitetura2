import json
import logging

from eventos_helper import ErroIntegracaoEventos, listar_eventos_ativos
from ia_helper import gerar_recomendacoes
from models import Notificacao, Participante, db

logger = logging.getLogger("servico_participantes")


class ErroRegraParticipante(Exception):
    """Exceção de regra de negócio ou validação do serviço de participantes."""

    def __init__(self, mensagem, status_http=400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_http = status_http


def _exigir_texto(dados, campo):
    valor = dados.get(campo)
    if not isinstance(valor, str) or not valor.strip():
        raise ErroRegraParticipante(f"O campo '{campo}' é obrigatório e deve ser um texto não vazio.", 400)
    return valor.strip()


def _validar_inteiro(valor, campo):
    if isinstance(valor, bool):
        raise ErroRegraParticipante(f"O campo '{campo}' deve ser um número inteiro.", 400)
    try:
        return int(valor)
    except (TypeError, ValueError) as exc:
        raise ErroRegraParticipante(f"O campo '{campo}' deve ser um número inteiro.", 400) from exc


def _validar_booleano(valor, campo):
    if not isinstance(valor, bool):
        raise ErroRegraParticipante(f"O campo '{campo}' deve ser booleano (true ou false).", 400)
    return valor


def listar_participantes(ativo=None):
    """Lista participantes com filtro opcional por status ativo."""
    consulta = Participante.query
    if ativo is not None:
        valor_norm = str(ativo).strip().lower()
        if valor_norm in ("true", "1", "sim"):
            consulta = consulta.filter(Participante.ativo.is_(True))
        elif valor_norm in ("false", "0", "nao", "não"):
            consulta = consulta.filter(Participante.ativo.is_(False))
        else:
            raise ErroRegraParticipante("Parâmetro 'ativo' inválido. Use 'true' ou 'false'.", 400)

    participantes = consulta.order_by(Participante.id.asc()).all()
    return [p.to_dict() for p in participantes]


def obter_participante(participante_id):
    """Busca participante por ID ou lança erro 404."""
    participante = db.session.get(Participante, participante_id)
    if not participante:
        raise ErroRegraParticipante(f"Participante com id {participante_id} não encontrado.", 404)
    return participante.to_dict()


def criar_participante(dados):
    """Valida unicidade de e-mail e CPF e cria um novo participante."""
    if not isinstance(dados, dict):
        raise ErroRegraParticipante("Corpo JSON inválido.", 400)

    nome = _exigir_texto(dados, "nome")
    email = _exigir_texto(dados, "email").lower()
    cpf = _exigir_texto(dados, "cpf")
    preferencias = str(dados.get("preferencias_categoria", "Tecnologia")).strip() or "Tecnologia"
    pontos = _validar_inteiro(dados.get("pontos_fidelidade", 0), "pontos_fidelidade")
    if pontos < 0:
        raise ErroRegraParticipante("O campo 'pontos_fidelidade' não pode ser negativo.", 422)
    ativo = _validar_booleano(dados.get("ativo", True), "ativo")

    if Participante.query.filter_by(email=email).first():
        raise ErroRegraParticipante(f"Já existe participante cadastrado com o e-mail '{email}'.", 409)
    if Participante.query.filter_by(cpf=cpf).first():
        raise ErroRegraParticipante(f"Já existe participante cadastrado com o CPF '{cpf}'.", 409)

    participante = Participante(
        nome=nome,
        email=email,
        cpf=cpf,
        preferencias_categoria=preferencias,
        pontos_fidelidade=pontos,
        ativo=ativo,
    )
    db.session.add(participante)
    db.session.commit()
    logger.info("Participante criado id=%s nome='%s' ativo=%s", participante.id, participante.nome, participante.ativo)
    return participante.to_dict()


def atualizar_participante(participante_id, dados):
    """Atualiza dados cadastrais de um participante existente."""
    if not isinstance(dados, dict):
        raise ErroRegraParticipante("Corpo JSON inválido.", 400)

    participante = db.session.get(Participante, participante_id)
    if not participante:
        raise ErroRegraParticipante(f"Participante com id {participante_id} não encontrado.", 404)

    if "nome" in dados:
        participante.nome = _exigir_texto(dados, "nome")
    if "email" in dados:
        novo_email = _exigir_texto(dados, "email").lower()
        existente = Participante.query.filter(
            Participante.email == novo_email, Participante.id != participante_id
        ).first()
        if existente:
            raise ErroRegraParticipante(f"Já existe participante cadastrado com o e-mail '{novo_email}'.", 409)
        participante.email = novo_email
    if "cpf" in dados:
        novo_cpf = _exigir_texto(dados, "cpf")
        existente = Participante.query.filter(
            Participante.cpf == novo_cpf, Participante.id != participante_id
        ).first()
        if existente:
            raise ErroRegraParticipante(f"Já existe participante cadastrado com o CPF '{novo_cpf}'.", 409)
        participante.cpf = novo_cpf
    if "preferencias_categoria" in dados:
        participante.preferencias_categoria = _exigir_texto(dados, "preferencias_categoria")
    if "ativo" in dados:
        participante.ativo = _validar_booleano(dados["ativo"], "ativo")

    db.session.commit()
    logger.info("Participante atualizado id=%s", participante.id)
    return participante.to_dict()


def alterar_status_participante(participante_id, dados):
    """Ativa ou desativa um participante."""
    if not isinstance(dados, dict) or "ativo" not in dados:
        raise ErroRegraParticipante("Informe o campo booleano 'ativo' no corpo da requisição.", 400)

    participante = db.session.get(Participante, participante_id)
    if not participante:
        raise ErroRegraParticipante(f"Participante com id {participante_id} não encontrado.", 404)

    participante.ativo = _validar_booleano(dados["ativo"], "ativo")
    db.session.commit()
    logger.info("Status do participante id=%s alterado para ativo=%s", participante.id, participante.ativo)
    return participante.to_dict()


def alterar_pontos(participante_id, dados):
    """Soma ou estorna pontos de fidelidade de um participante."""
    if not isinstance(dados, dict) or "delta" not in dados:
        raise ErroRegraParticipante("Informe o campo inteiro 'delta' no corpo da requisição.", 400)

    delta = _validar_inteiro(dados["delta"], "delta")
    if delta == 0:
        raise ErroRegraParticipante("O campo 'delta' deve ser diferente de zero.", 400)

    participante = db.session.get(Participante, participante_id)
    if not participante:
        raise ErroRegraParticipante(f"Participante com id {participante_id} não encontrado.", 404)

    if delta > 0 and not participante.ativo:
        raise ErroRegraParticipante(
            f"Participante '{participante.nome}' (id={participante_id}) está inativo e não pode acumular pontos.",
            status_http=422,
        )

    novos_pontos = participante.pontos_fidelidade + delta
    if novos_pontos < 0:
        raise ErroRegraParticipante(
            f"Saldo de pontos insuficiente para estorno. Atual: {participante.pontos_fidelidade}, delta: {delta}.",
            status_http=422,
        )

    participante.pontos_fidelidade = novos_pontos
    db.session.commit()
    logger.info(
        "Pontos do participante id=%s alterados delta=%s saldo_atual=%s",
        participante.id,
        delta,
        participante.pontos_fidelidade,
    )
    return participante.to_dict()


def remover_participante(participante_id):
    """Remove um participante e suas notificações associadas."""
    participante = db.session.get(Participante, participante_id)
    if not participante:
        raise ErroRegraParticipante(f"Participante com id {participante_id} não encontrado.", 404)

    Notificacao.query.filter_by(participante_id=participante_id).delete()
    db.session.delete(participante)
    db.session.commit()
    logger.info("Participante removido id=%s", participante_id)
    return {"mensagem": f"Participante {participante_id} removido com sucesso."}


def registrar_notificacao(dados):
    """Registra uma notificação assíncrona garantindo idempotência por evento_externo_id."""
    if not isinstance(dados, dict):
        raise ErroRegraParticipante("Corpo JSON inválido.", 400)

    participante_id = _validar_inteiro(dados.get("participante_id"), "participante_id")
    tipo_evento = _exigir_texto(dados, "tipo_evento")
    mensagem = _exigir_texto(dados, "mensagem")
    evento_externo_id = dados.get("evento_externo_id")
    if evento_externo_id is not None:
        evento_externo_id = str(evento_externo_id).strip() or None

    if evento_externo_id:
        existente = Notificacao.query.filter_by(evento_externo_id=evento_externo_id).first()
        if existente:
            resposta = existente.to_dict()
            resposta["duplicado"] = True
            return resposta, True

    participante = db.session.get(Participante, participante_id)
    if not participante:
        raise ErroRegraParticipante(f"Participante com id {participante_id} não encontrado.", 404)

    payload_bruto = dados.get("payload", {})
    payload_json = payload_bruto if isinstance(payload_bruto, str) else json.dumps(payload_bruto, ensure_ascii=False)

    notificacao = Notificacao(
        evento_externo_id=evento_externo_id,
        participante_id=participante_id,
        tipo_evento=tipo_evento,
        mensagem=mensagem,
        payload_json=payload_json,
    )
    db.session.add(notificacao)
    db.session.commit()
    logger.info(
        "Notificação recebida id=%s participante_id=%s tipo=%s evento_externo_id=%s",
        notificacao.id,
        participante_id,
        tipo_evento,
        evento_externo_id,
    )
    resposta = notificacao.to_dict()
    resposta["duplicado"] = False
    return resposta, False


def listar_notificacoes(participante_id):
    """Lista todas as notificações de um participante em ordem mais recente primeiro."""
    participante = db.session.get(Participante, participante_id)
    if not participante:
        raise ErroRegraParticipante(f"Participante com id {participante_id} não encontrado.", 404)

    notificacoes = (
        Notificacao.query.filter_by(participante_id=participante_id)
        .order_by(Notificacao.id.desc())
        .all()
    )
    return [n.to_dict() for n in notificacoes]


def recomendar_eventos_para_participante(participante_id):
    """Busca eventos ativos no serviço de eventos e gera recomendações personalizadas por IA."""
    participante = db.session.get(Participante, participante_id)
    if not participante:
        raise ErroRegraParticipante(f"Participante com id {participante_id} não encontrado.", 404)

    try:
        eventos_ativos = listar_eventos_ativos()
    except ErroIntegracaoEventos as err:
        raise ErroRegraParticipante(err.mensagem, status_http=err.status_http) from err

    return gerar_recomendacoes(participante.to_dict(), eventos_ativos)
