import logging
import os
import time

import requests
from flask import g, has_request_context

logger = logging.getLogger("servico_participantes")

MAX_TENTATIVAS = 3


class ErroIntegracaoEventos(Exception):
    """Erro na comunicação HTTP com o microsserviço de eventos."""

    def __init__(self, mensagem, status_http=503):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_http = status_http


def _obter_url_base():
    return os.environ.get("EVENTOS_SERVICE_URL", "http://127.0.0.1:5002").rstrip("/")


def _obter_timeout():
    try:
        return float(os.environ.get("REQUEST_TIMEOUT", "5.0"))
    except ValueError:
        return 5.0


def _headers_integracao():
    headers = {"Accept": "application/json"}
    if has_request_context():
        cid = getattr(g, "correlation_id", None)
        if cid:
            headers["X-Correlation-ID"] = cid
    return headers


def listar_eventos_ativos():
    """Consulta eventos ativos no serviço de eventos via HTTP GET com retry e timeout."""
    url = f"{_obter_url_base()}/eventos"
    timeout = _obter_timeout()
    headers = _headers_integracao()

    ultimo_erro = None
    for tentativa in range(MAX_TENTATIVAS):
        try:
            resposta = requests.get(url, params={"status": "ATIVO"}, headers=headers, timeout=timeout)
            if resposta.status_code == 200:
                dados = resposta.json()
                return dados.get("eventos", [])

            try:
                detalhe = resposta.json().get("erro")
            except ValueError:
                detalhe = resposta.text

            if 400 <= resposta.status_code < 500:
                raise ErroIntegracaoEventos(
                    detalhe or "Erro ao consultar eventos ativos.",
                    status_http=resposta.status_code,
                )

            ultimo_erro = f"Serviço de eventos retornou HTTP {resposta.status_code}: {detalhe}"
        except requests.Timeout:
            ultimo_erro = f"Tempo limite excedido ao consultar o serviço de eventos ({timeout}s)."
        except requests.RequestException as exc:
            ultimo_erro = f"Serviço de eventos indisponível ({exc})."

        if tentativa < MAX_TENTATIVAS - 1:
            atraso = 0.2 * (2 ** tentativa)
            logger.warning(
                "Tentativa %s/%s falhou ao listar eventos ativos: %s. Retentando em %.1fs.",
                tentativa + 1,
                MAX_TENTATIVAS,
                ultimo_erro,
                atraso,
            )
            time.sleep(atraso)

    raise ErroIntegracaoEventos(
        f"Não foi possível consultar o serviço de eventos: {ultimo_erro}",
        status_http=503,
    )
