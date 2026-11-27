import logging
import os
import time

import requests
from flask import g, has_request_context

logger = logging.getLogger("servico_eventos")

MAX_TENTATIVAS = 3


class ErroIntegracaoLocal(Exception):
    """Erro na comunicação HTTP com o microsserviço de locais."""

    def __init__(self, mensagem, status_http=503):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_http = status_http


def _obter_url_base():
    return os.environ.get("LOCAIS_SERVICE_URL", "http://127.0.0.1:5001").rstrip("/")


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


def buscar_local(local_id):
    """Consulta o microsserviço de locais via HTTP GET com timeout e retry."""
    url = f"{_obter_url_base()}/locais/{local_id}"
    timeout = _obter_timeout()
    headers = _headers_integracao()

    ultimo_erro = None
    for tentativa in range(MAX_TENTATIVAS):
        try:
            resposta = requests.get(url, headers=headers, timeout=timeout)
            if resposta.status_code == 200:
                return resposta.json()

            try:
                detalhe = resposta.json().get("erro")
            except ValueError:
                detalhe = resposta.text

            if 400 <= resposta.status_code < 500:
                mensagem = detalhe or f"Local {local_id} inválido ou não encontrado no serviço de locais."
                raise ErroIntegracaoLocal(mensagem, status_http=resposta.status_code)

            ultimo_erro = f"Serviço de locais retornou HTTP {resposta.status_code}: {detalhe}"
        except requests.Timeout:
            ultimo_erro = f"Tempo limite excedido ao consultar o serviço de locais ({timeout}s)."
        except requests.RequestException as exc:
            ultimo_erro = f"Serviço de locais indisponível ({exc})."

        if tentativa < MAX_TENTATIVAS - 1:
            atraso = 0.2 * (2 ** tentativa)
            logger.warning(
                "Tentativa %s/%s falhou ao consultar local_id=%s: %s. Tentando novamente em %.1fs.",
                tentativa + 1,
                MAX_TENTATIVAS,
                local_id,
                ultimo_erro,
                atraso,
            )
            time.sleep(atraso)

    raise ErroIntegracaoLocal(
        f"Não foi possível consultar o serviço de locais: {ultimo_erro}",
        status_http=503,
    )
