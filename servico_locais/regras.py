import logging
from models import Local, db

logger = logging.getLogger("servico_locais")


class ErroValidacao(Exception):
    """Exceção de regra de negócio ou validação do serviço de locais."""

    def __init__(self, mensagem, status_http=400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_http = status_http


def _validar_inteiro_positivo(valor, nome_campo):
    """Valida e converte um valor para inteiro estritamente positivo."""
    if isinstance(valor, bool):
        raise ErroValidacao(f"O campo '{nome_campo}' deve ser um número inteiro positivo.", 400)
    try:
        numero = int(valor)
    except (TypeError, ValueError) as exc:
        raise ErroValidacao(f"O campo '{nome_campo}' deve ser um número inteiro positivo.", 400) from exc
    if numero <= 0:
        raise ErroValidacao(f"O campo '{nome_campo}' deve ser maior que zero.", 422)
    return numero


def _validar_booleano(valor, nome_campo):
    """Valida que o valor informado é booleano."""
    if not isinstance(valor, bool):
        raise ErroValidacao(f"O campo '{nome_campo}' deve ser booleano (true ou false).", 400)
    return valor


def _exigir_texto(dados, campo):
    """Extrai e valida um campo de texto obrigatório não vazio."""
    valor = dados.get(campo)
    if not isinstance(valor, str) or not valor.strip():
        raise ErroValidacao(f"O campo '{campo}' é obrigatório e deve ser um texto não vazio.", 400)
    return valor.strip()


def listar_locais(ativo=None, cidade=None):
    """Lista locais aplicando filtros opcionais por status ativo e cidade."""
    consulta = Local.query

    if ativo is not None:
        valor_norm = str(ativo).strip().lower()
        if valor_norm in ("true", "1", "sim"):
            consulta = consulta.filter(Local.ativo.is_(True))
        elif valor_norm in ("false", "0", "nao", "não"):
            consulta = consulta.filter(Local.ativo.is_(False))
        else:
            raise ErroValidacao("Parâmetro 'ativo' inválido. Use 'true' ou 'false'.", 400)

    if cidade:
        consulta = consulta.filter(Local.cidade.ilike(f"%{cidade.strip()}%"))

    locais = consulta.order_by(Local.id.asc()).all()
    return [local.to_dict() for local in locais]


def obter_local(local_id):
    """Retorna um local pelo identificador ou lança erro 404."""
    local = db.session.get(Local, local_id)
    if not local:
        raise ErroValidacao(f"Local com id {local_id} não encontrado.", 404)
    return local.to_dict()


def criar_local(dados):
    """Valida os dados e cadastra um novo local no banco próprio."""
    if not isinstance(dados, dict):
        raise ErroValidacao("Corpo JSON inválido.", 400)

    nome = _exigir_texto(dados, "nome")
    cidade = _exigir_texto(dados, "cidade")
    endereco = _exigir_texto(dados, "endereco")
    capacidade_maxima = _validar_inteiro_positivo(dados.get("capacidade_maxima"), "capacidade_maxima")
    ativo = _validar_booleano(dados.get("ativo", True), "ativo")

    local = Local(
        nome=nome,
        cidade=cidade,
        endereco=endereco,
        capacidade_maxima=capacidade_maxima,
        ativo=ativo,
    )
    db.session.add(local)
    db.session.commit()
    logger.info("Local criado id=%s nome='%s' capacidade=%s ativo=%s", local.id, local.nome, local.capacidade_maxima, local.ativo)
    return local.to_dict()


def atualizar_local(local_id, dados):
    """Atualiza os dados cadastrais de um local existente."""
    if not isinstance(dados, dict):
        raise ErroValidacao("Corpo JSON inválido.", 400)

    local = db.session.get(Local, local_id)
    if not local:
        raise ErroValidacao(f"Local com id {local_id} não encontrado.", 404)

    if "nome" in dados:
        local.nome = _exigir_texto(dados, "nome")
    if "cidade" in dados:
        local.cidade = _exigir_texto(dados, "cidade")
    if "endereco" in dados:
        local.endereco = _exigir_texto(dados, "endereco")
    if "capacidade_maxima" in dados:
        local.capacidade_maxima = _validar_inteiro_positivo(dados["capacidade_maxima"], "capacidade_maxima")
    if "ativo" in dados:
        local.ativo = _validar_booleano(dados["ativo"], "ativo")

    db.session.commit()
    logger.info("Local atualizado id=%s", local.id)
    return local.to_dict()


def alterar_status_local(local_id, dados):
    """Ativa ou desativa um local para novos eventos."""
    if not isinstance(dados, dict) or "ativo" not in dados:
        raise ErroValidacao("Informe o campo booleano 'ativo' no corpo da requisição.", 400)

    local = db.session.get(Local, local_id)
    if not local:
        raise ErroValidacao(f"Local com id {local_id} não encontrado.", 404)

    local.ativo = _validar_booleano(dados["ativo"], "ativo")
    db.session.commit()
    logger.info("Status do local id=%s alterado para ativo=%s", local.id, local.ativo)
    return local.to_dict()


def remover_local(local_id):
    """Remove um local pelo identificador."""
    local = db.session.get(Local, local_id)
    if not local:
        raise ErroValidacao(f"Local com id {local_id} não encontrado.", 404)

    db.session.delete(local)
    db.session.commit()
    logger.info("Local removido id=%s", local_id)
    return {"mensagem": f"Local {local_id} removido com sucesso."}
