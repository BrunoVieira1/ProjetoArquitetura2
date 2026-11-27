import logging
import uuid

from eventos_helper import ErroIntegracaoEvento, atualizar_vagas, buscar_evento
from flask import g, has_request_context
from models import EventoOutbox, Ingresso, db
from participantes_helper import ErroIntegracaoParticipante, atualizar_pontos, buscar_participante

logger = logging.getLogger("servico_ingressos")

PONTOS_POR_INGRESSO = 10


class ErroRegraIngresso(Exception):
    """Exceção de regra de negócio ou falha distribuída do serviço de ingressos."""

    def __init__(self, mensagem, status_http=400, compensacao_executada=False):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_http = status_http
        self.compensacao_executada = compensacao_executada


def _validar_inteiro_positivo(valor, campo):
    if isinstance(valor, bool):
        raise ErroRegraIngresso(f"O campo '{campo}' deve ser um número inteiro positivo.", 400)
    try:
        numero = int(valor)
    except (TypeError, ValueError) as exc:
        raise ErroRegraIngresso(f"O campo '{campo}' deve ser um número inteiro positivo.", 400) from exc
    if numero <= 0:
        raise ErroRegraIngresso(f"O campo '{campo}' deve ser maior que zero.", 422)
    return numero


def _obter_correlation_id():
    if has_request_context():
        return getattr(g, "correlation_id", "sistema")
    return "sistema"


def listar_ingressos(evento_id=None, participante_id=None, status=None):
    """Lista ingressos cadastrados com filtros opcionais."""
    consulta = Ingresso.query
    if evento_id is not None:
        consulta = consulta.filter(Ingresso.evento_id == _validar_inteiro_positivo(evento_id, "evento_id"))
    if participante_id is not None:
        consulta = consulta.filter(Ingresso.participante_id == _validar_inteiro_positivo(participante_id, "participante_id"))
    if status:
        status_norm = status.strip().upper()
        if status_norm not in ("CONFIRMADO", "CANCELADO"):
            raise ErroRegraIngresso("Status inválido. Valores aceitos: CONFIRMADO, CANCELADO.", 400)
        consulta = consulta.filter(Ingresso.status == status_norm)

    ingressos = consulta.order_by(Ingresso.id.asc()).all()
    return [ingresso.to_dict() for ingresso in ingressos]


def obter_ingresso(ingresso_id, incluir_detalhes=True):
    """Busca um ingresso e opcionalmente enriquece com dados do evento e do participante."""
    ingresso = db.session.get(Ingresso, ingresso_id)
    if not ingresso:
        raise ErroRegraIngresso(f"Ingresso com id {ingresso_id} não encontrado.", 404)

    if not incluir_detalhes:
        return ingresso.to_dict()

    avisos = []
    evento = None
    participante = None

    try:
        evento = buscar_evento(ingresso.evento_id)
    except ErroIntegracaoEvento as err:
        avisos.append(f"Evento: {err.mensagem}")

    try:
        participante = buscar_participante(ingresso.participante_id)
    except ErroIntegracaoParticipante as err:
        avisos.append(f"Participante: {err.mensagem}")

    return ingresso.to_dict(
        evento=evento,
        participante=participante,
        avisos_integracao=avisos or None,
    )


def emitir_ingresso(dados, fila_eventos=None):
    """Executa Saga distribuída para emissão de ingresso com compensação automática em falhas."""
    if not isinstance(dados, dict):
        raise ErroRegraIngresso("Corpo JSON inválido.", 400)

    evento_id = _validar_inteiro_positivo(dados.get("evento_id"), "evento_id")
    participante_id = _validar_inteiro_positivo(dados.get("participante_id"), "participante_id")
    quantidade = _validar_inteiro_positivo(dados.get("quantidade", 1), "quantidade")

    # 1. Busca de dados em participante e evento
    try:
        participante = buscar_participante(participante_id)
    except ErroIntegracaoParticipante as err:
        raise ErroRegraIngresso(err.mensagem, status_http=err.status_http) from err

    if not participante.get("ativo", False):
        raise ErroRegraIngresso(
            f"Participante '{participante.get('nome')}' (id={participante_id}) está inativo e não pode comprar ingressos.",
            status_http=422,
        )

    try:
        evento = buscar_evento(evento_id)
    except ErroIntegracaoEvento as err:
        raise ErroRegraIngresso(err.mensagem, status_http=err.status_http) from err

    if evento.get("status") != "ATIVO":
        raise ErroRegraIngresso(
            f"Evento '{evento.get('titulo')}' (id={evento_id}) não está ativo (status={evento.get('status')}).",
            status_http=422,
        )

    vagas_disponiveis = int(evento.get("vagas_disponiveis", 0))
    if vagas_disponiveis < quantidade:
        raise ErroRegraIngresso(
            f"Vagas insuficientes para o evento '{evento.get('titulo')}'. Disponíveis: {vagas_disponiveis}, solicitadas: {quantidade}.",
            status_http=422,
        )

    preco_unitario = float(evento.get("preco_ingresso", 0.0))
    valor_total = round(preco_unitario * quantidade, 2)
    pontos_gerados = PONTOS_POR_INGRESSO * quantidade

    # 2. Persistência local inicial do ingresso
    ingresso = Ingresso(
        codigo_ingresso=f"EF-{uuid.uuid4().hex[:8].upper()}",
        evento_id=evento_id,
        participante_id=participante_id,
        quantidade=quantidade,
        valor_unitario=preco_unitario,
        valor_total=valor_total,
        pontos_gerados=pontos_gerados,
        status="CONFIRMADO",
    )
    db.session.add(ingresso)
    db.session.commit()
    logger.info("Ingresso local criado id=%s codigo=%s", ingresso.id, ingresso.codigo_ingresso)

    # 3. Alteração distribuída 1: reservar vagas no serviço de eventos
    try:
        evento_atualizado = atualizar_vagas(evento_id, -quantidade)
    except ErroIntegracaoEvento as err:
        logger.error("Falha ao reservar vagas no serviço de eventos; executando compensação local: %s", err.mensagem)
        db.session.delete(ingresso)
        db.session.commit()
        raise ErroRegraIngresso(
            f"Não foi possível emitir o ingresso porque a reserva de vagas falhou ({err.mensagem}). Registro local desfeito.",
            status_http=err.status_http,
            compensacao_executada=True,
        ) from err

    # 4. Alteração distribuída 2: creditar pontos no serviço de participantes
    try:
        participante_atualizado = atualizar_pontos(participante_id, pontos_gerados)
    except ErroIntegracaoParticipante as err:
        logger.error(
            "Falha ao creditar pontos no serviço de participantes; iniciando rollback distribuído (estorno de vagas + remoção local): %s",
            err.mensagem,
        )
        # Compensação Saga: estornar vagas no serviço de eventos
        detalhe_compensacao = "vagas estornadas e ingresso local removido"
        try:
            atualizar_vagas(evento_id, quantidade)
        except ErroIntegracaoEvento as err_comp:
            detalhe_compensacao = f"ingresso local removido, porém falhou estorno de vagas: {err_comp.mensagem}"
            logger.critical("Falha na compensação de vagas para evento_id=%s: %s", evento_id, err_comp.mensagem)

        db.session.delete(ingresso)
        db.session.commit()
        raise ErroRegraIngresso(
            f"Emissão cancelada por falha ao creditar pontos ({err.mensagem}). Compensação executada: {detalhe_compensacao}.",
            status_http=err.status_http,
            compensacao_executada=True,
        ) from err

    # 5. Enfileirar notificação assíncrona via Outbox + Worker
    outbox_info = None
    if fila_eventos is not None:
        mensagem = (
            f"Ingresso {ingresso.codigo_ingresso} confirmado para '{evento.get('titulo')}' "
            f"({quantidade}x) — +{pontos_gerados} pontos de fidelidade."
        )
        outbox_info = fila_eventos.enfileirar_evento(
            tipo_evento="INGRESSO_EMITIDO",
            participante_id=participante_id,
            mensagem=mensagem,
            dados_extras={
                "ingresso_id": ingresso.id,
                "codigo_ingresso": ingresso.codigo_ingresso,
                "evento_id": evento_id,
                "quantidade": quantidade,
                "valor_total": valor_total,
                "pontos_gerados": pontos_gerados,
            },
            correlation_id=_obter_correlation_id(),
        )

    resposta = ingresso.to_dict(evento=evento_atualizado, participante=participante_atualizado)
    if outbox_info is not None:
        resposta["evento_assincrono"] = outbox_info
    return resposta


def cancelar_ingresso(ingresso_id, fila_eventos=None):
    """Cancela um ingresso confirmado, estornando vagas e pontos com compensação."""
    ingresso = db.session.get(Ingresso, ingresso_id)
    if not ingresso:
        raise ErroRegraIngresso(f"Ingresso com id {ingresso_id} não encontrado.", 404)

    if ingresso.status == "CANCELADO":
        raise ErroRegraIngresso(f"Ingresso {ingresso.codigo_ingresso} já está cancelado.", 422)

    ingresso.status = "CANCELADO"
    db.session.commit()

    # 1. Estornar vagas no serviço de eventos
    try:
        evento_atualizado = atualizar_vagas(ingresso.evento_id, ingresso.quantidade)
    except ErroIntegracaoEvento as err:
        ingresso.status = "CONFIRMADO"
        db.session.commit()
        raise ErroRegraIngresso(
            f"Não foi possível cancelar o ingresso ao estornar vagas ({err.mensagem}). Status mantido como CONFIRMADO.",
            status_http=err.status_http,
            compensacao_executada=True,
        ) from err

    # 2. Estornar pontos no serviço de participantes
    try:
        participante_atualizado = atualizar_pontos(ingresso.participante_id, -ingresso.pontos_gerados)
    except ErroIntegracaoParticipante as err:
        logger.error("Falha ao estornar pontos no cancelamento; re-reservando vagas e revertendo status: %s", err.mensagem)
        try:
            atualizar_vagas(ingresso.evento_id, -ingresso.quantidade)
        except ErroIntegracaoEvento as err_comp:
            logger.critical("Falha ao compensar vagas no cancelamento do ingresso id=%s: %s", ingresso_id, err_comp.mensagem)

        ingresso.status = "CONFIRMADO"
        db.session.commit()
        raise ErroRegraIngresso(
            f"Cancelamento desfeito porque o estorno de pontos falhou ({err.mensagem}).",
            status_http=err.status_http,
            compensacao_executada=True,
        ) from err

    outbox_info = None
    if fila_eventos is not None:
        mensagem = (
            f"Ingresso {ingresso.codigo_ingresso} cancelado. "
            f"{ingresso.quantidade} vaga(s) devolvida(s) e {ingresso.pontos_gerados} pontos estornados."
        )
        outbox_info = fila_eventos.enfileirar_evento(
            tipo_evento="INGRESSO_CANCELADO",
            participante_id=ingresso.participante_id,
            mensagem=mensagem,
            dados_extras={
                "ingresso_id": ingresso.id,
                "codigo_ingresso": ingresso.codigo_ingresso,
                "evento_id": ingresso.evento_id,
                "quantidade": ingresso.quantidade,
                "pontos_estornados": ingresso.pontos_gerados,
            },
            correlation_id=_obter_correlation_id(),
        )

    resposta = ingresso.to_dict(evento=evento_atualizado, participante=participante_atualizado)
    if outbox_info is not None:
        resposta["evento_assincrono"] = outbox_info
    return resposta


def listar_eventos_fila(status=None):
    """Lista registros da tabela outbox de comunicação assíncrona."""
    consulta = EventoOutbox.query
    if status:
        status_norm = status.strip().upper()
        if status_norm not in ("PENDENTE", "ENVIADO", "FALHA"):
            raise ErroRegraIngresso("Status inválido para fila. Valores aceitos: PENDENTE, ENVIADO, FALHA.", 400)
        consulta = consulta.filter(EventoOutbox.status == status_norm)

    eventos = consulta.order_by(EventoOutbox.id.desc()).all()
    return [item.to_dict() for item in eventos]
