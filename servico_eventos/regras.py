import logging
from locais_helper import ErroIntegracaoLocal, buscar_local
from models import Evento, db

logger = logging.getLogger("servico_eventos")

STATUS_VALIDOS = {"ATIVO", "CANCELADO", "ESGOTADO"}


class ErroRegraEvento(Exception):
    """Exceção de regra de negócio ou validação do serviço de eventos."""

    def __init__(self, mensagem, status_http=400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_http = status_http


def _exigir_texto(dados, campo):
    valor = dados.get(campo)
    if not isinstance(valor, str) or not valor.strip():
        raise ErroRegraEvento(f"O campo '{campo}' é obrigatório e deve ser um texto não vazio.", 400)
    return valor.strip()


def _validar_inteiro_positivo(valor, campo):
    if isinstance(valor, bool):
        raise ErroRegraEvento(f"O campo '{campo}' deve ser um número inteiro positivo.", 400)
    try:
        numero = int(valor)
    except (TypeError, ValueError) as exc:
        raise ErroRegraEvento(f"O campo '{campo}' deve ser um número inteiro positivo.", 400) from exc
    if numero <= 0:
        raise ErroRegraEvento(f"O campo '{campo}' deve ser maior que zero.", 422)
    return numero


def _validar_inteiro(valor, campo):
    if isinstance(valor, bool):
        raise ErroRegraEvento(f"O campo '{campo}' deve ser um número inteiro.", 400)
    try:
        return int(valor)
    except (TypeError, ValueError) as exc:
        raise ErroRegraEvento(f"O campo '{campo}' deve ser um número inteiro.", 400) from exc


def _validar_preco(valor):
    if isinstance(valor, bool):
        raise ErroRegraEvento("O campo 'preco_ingresso' deve ser numérico.", 400)
    try:
        preco = float(valor)
    except (TypeError, ValueError) as exc:
        raise ErroRegraEvento("O campo 'preco_ingresso' deve ser numérico.", 400) from exc
    if preco < 0:
        raise ErroRegraEvento("O campo 'preco_ingresso' não pode ser negativo.", 422)
    return round(preco, 2)


def _validar_local_remoto(local_id, vagas_totais):
    """Busca o local no serviço de locais e valida se está ativo e comporta o evento."""
    try:
        local = buscar_local(local_id)
    except ErroIntegracaoLocal as err:
        raise ErroRegraEvento(err.mensagem, status_http=err.status_http) from err

    if not local.get("ativo", False):
        raise ErroRegraEvento(
            f"O local '{local.get('nome', local_id)}' (id={local_id}) está inativo e não aceita novos eventos.",
            status_http=422,
        )

    capacidade = int(local.get("capacidade_maxima", 0))
    if vagas_totais > capacidade:
        raise ErroRegraEvento(
            f"Vagas totais ({vagas_totais}) excedem a capacidade máxima do local '{local.get('nome')}' ({capacidade}).",
            status_http=422,
        )

    return local


def listar_eventos(status=None, categoria=None):
    """Lista eventos com filtros opcionais por status e categoria."""
    consulta = Evento.query

    if status:
        status_norm = status.strip().upper()
        if status_norm not in STATUS_VALIDOS:
            raise ErroRegraEvento(f"Status inválido '{status}'. Valores aceitos: {', '.join(sorted(STATUS_VALIDOS))}.", 400)
        consulta = consulta.filter(Evento.status == status_norm)

    if categoria:
        consulta = consulta.filter(Evento.categoria.ilike(f"%{categoria.strip()}%"))

    eventos = consulta.order_by(Evento.id.asc()).all()
    return [evento.to_dict() for evento in eventos]


def obter_evento(evento_id, incluir_local=True):
    """Busca um evento por ID e opcionalmente enriquece com dados do local via HTTP GET."""
    evento = db.session.get(Evento, evento_id)
    if not evento:
        raise ErroRegraEvento(f"Evento com id {evento_id} não encontrado.", 404)

    if not incluir_local:
        return evento.to_dict()

    try:
        local = buscar_local(evento.local_id)
        return evento.to_dict(local=local)
    except ErroIntegracaoLocal as err:
        logger.warning("Degradação graciosa ao obter local_id=%s do evento_id=%s: %s", evento.local_id, evento.id, err.mensagem)
        return evento.to_dict(local=None, aviso_integracao=err.mensagem)


def criar_evento(dados):
    """Valida o local remotamente (Busca 1) e cria um novo evento."""
    if not isinstance(dados, dict):
        raise ErroRegraEvento("Corpo JSON inválido.", 400)

    titulo = _exigir_texto(dados, "titulo")
    categoria = _exigir_texto(dados, "categoria")
    data_evento = _exigir_texto(dados, "data_evento")
    descricao = str(dados.get("descricao", "")).strip()
    preco_ingresso = _validar_preco(dados.get("preco_ingresso", 0.0))
    vagas_totais = _validar_inteiro_positivo(dados.get("vagas_totais"), "vagas_totais")
    local_id = _validar_inteiro_positivo(dados.get("local_id"), "local_id")

    local = _validar_local_remoto(local_id, vagas_totais)

    evento = Evento(
        titulo=titulo,
        categoria=categoria,
        descricao=descricao,
        data_evento=data_evento,
        preco_ingresso=preco_ingresso,
        vagas_totais=vagas_totais,
        vagas_disponiveis=vagas_totais,
        status="ATIVO",
        local_id=local_id,
    )
    db.session.add(evento)
    db.session.commit()
    logger.info("Evento criado id=%s titulo='%s' local_id=%s vagas=%s", evento.id, evento.titulo, local_id, vagas_totais)
    return evento.to_dict(local=local)


def atualizar_evento(evento_id, dados):
    """Atualiza os dados de um evento existente, revalidando o local se necessário."""
    if not isinstance(dados, dict):
        raise ErroRegraEvento("Corpo JSON inválido.", 400)

    evento = db.session.get(Evento, evento_id)
    if not evento:
        raise ErroRegraEvento(f"Evento com id {evento_id} não encontrado.", 404)

    novo_local_id = evento.local_id
    novas_vagas_totais = evento.vagas_totais

    if "local_id" in dados:
        novo_local_id = _validar_inteiro_positivo(dados["local_id"], "local_id")
    if "vagas_totais" in dados:
        novas_vagas_totais = _validar_inteiro_positivo(dados["vagas_totais"], "vagas_totais")
        vagas_ocupadas = evento.vagas_totais - evento.vagas_disponiveis
        if novas_vagas_totais < vagas_ocupadas:
            raise ErroRegraEvento(
                f"Não é possível reduzir vagas totais para {novas_vagas_totais}: já existem {vagas_ocupadas} vagas ocupadas.",
                status_http=422,
            )

    local = None
    if "local_id" in dados or "vagas_totais" in dados:
        local = _validar_local_remoto(novo_local_id, novas_vagas_totais)

    if "titulo" in dados:
        evento.titulo = _exigir_texto(dados, "titulo")
    if "categoria" in dados:
        evento.categoria = _exigir_texto(dados, "categoria")
    if "descricao" in dados:
        evento.descricao = str(dados["descricao"]).strip()
    if "data_evento" in dados:
        evento.data_evento = _exigir_texto(dados, "data_evento")
    if "preco_ingresso" in dados:
        evento.preco_ingresso = _validar_preco(dados["preco_ingresso"])

    if "vagas_totais" in dados:
        vagas_ocupadas = evento.vagas_totais - evento.vagas_disponiveis
        evento.vagas_totais = novas_vagas_totais
        evento.vagas_disponiveis = novas_vagas_totais - vagas_ocupadas
        if evento.status != "CANCELADO":
            evento.status = "ESGOTADO" if evento.vagas_disponiveis == 0 else "ATIVO"

    evento.local_id = novo_local_id
    db.session.commit()
    logger.info("Evento atualizado id=%s", evento.id)
    return evento.to_dict(local=local)


def alterar_vagas(evento_id, dados):
    """Reserva (delta negativo) ou estorna (delta positivo) vagas de um evento."""
    if not isinstance(dados, dict) or "delta" not in dados:
        raise ErroRegraEvento("Informe o campo inteiro 'delta' no corpo da requisição.", 400)

    delta = _validar_inteiro(dados["delta"], "delta")
    if delta == 0:
        raise ErroRegraEvento("O campo 'delta' deve ser diferente de zero.", 400)

    evento = db.session.get(Evento, evento_id)
    if not evento:
        raise ErroRegraEvento(f"Evento com id {evento_id} não encontrado.", 404)

    if evento.status == "CANCELADO":
        raise ErroRegraEvento(f"Evento {evento_id} está CANCELADO e não permite alteração de vagas.", 422)

    novas_vagas = evento.vagas_disponiveis + delta
    if novas_vagas < 0:
        raise ErroRegraEvento(
            f"Vagas insuficientes para o evento '{evento.titulo}'. Disponíveis: {evento.vagas_disponiveis}, solicitado: {abs(delta)}.",
            status_http=422,
        )
    if novas_vagas > evento.vagas_totais:
        raise ErroRegraEvento(
            f"Operação excede o limite de vagas totais do evento ({evento.vagas_totais}).",
            status_http=422,
        )

    evento.vagas_disponiveis = novas_vagas
    evento.status = "ESGOTADO" if novas_vagas == 0 else "ATIVO"
    db.session.commit()
    logger.info(
        "Vagas do evento id=%s alteradas delta=%s disponiveis=%s status=%s",
        evento.id,
        delta,
        evento.vagas_disponiveis,
        evento.status,
    )
    return evento.to_dict()


def alterar_status_evento(evento_id, dados):
    """Altera manualmente o status do evento (ATIVO, CANCELADO ou ESGOTADO)."""
    if not isinstance(dados, dict) or "status" not in dados:
        raise ErroRegraEvento("Informe o campo 'status' no corpo da requisição.", 400)

    status_novo = str(dados["status"]).strip().upper()
    if status_novo not in STATUS_VALIDOS:
        raise ErroRegraEvento(f"Status inválido '{status_novo}'. Valores aceitos: {', '.join(sorted(STATUS_VALIDOS))}.", 400)

    evento = db.session.get(Evento, evento_id)
    if not evento:
        raise ErroRegraEvento(f"Evento com id {evento_id} não encontrado.", 404)

    evento.status = status_novo
    db.session.commit()
    logger.info("Status do evento id=%s alterado para %s", evento.id, evento.status)
    return evento.to_dict()


def remover_evento(evento_id):
    """Remove um evento pelo identificador."""
    evento = db.session.get(Evento, evento_id)
    if not evento:
        raise ErroRegraEvento(f"Evento com id {evento_id} não encontrado.", 404)

    db.session.delete(evento)
    db.session.commit()
    logger.info("Evento removido id=%s", evento_id)
    return {"mensagem": f"Evento {evento_id} removido com sucesso."}
