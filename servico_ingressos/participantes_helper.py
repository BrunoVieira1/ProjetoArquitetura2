import logging
import os
import time

import requests
from flask import g, has_request_context

logger = logging.getLogger("servico_ingressos")

MAX_TENTATIVAS = 3


class ErroIntegracaoParticipante(Exception):
    """Erro na comunicação HTTP com o microsserviço de participantes."""

    def __init__(self, mensagem, status_http=503):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_http = status_http


def _obter_url_base():
    return os.environ.get("PARTICIPANTES_SERVICE_URL", "http://127.0.0.1:5003").rstrip("/")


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


def _executar_requisicao(metodo, url, json_body=None):
    """Executa chamada HTTP com timeout, propagação de correlation_id e retry para falhas transitórias."""
    timeout = _obter_timeout()
    headers = _headers_integracao()
    ultimo_erro = None

    for tentativa in range(MAX_TENTATIVAS):
        try:
            resposta = requests.request(
                method=metodo,
                url=url,
                json=json_body,
                headers=headers,
                timeout=timeout,
            )
            if 200 <= resposta.status_code < 300:
                return resposta.json()

            try:
                detalhe = resposta.json().get("erro")
            except ValueError:
                detalhe = resposta.text

            if 400 <= resposta.status_code < 500:
                raise ErroIntegracaoParticipante(
                    detalhe or f"Erro de validação no serviço de participantes (HTTP {resposta.status_code}).",
                    status_http=resposta.status_code,
                )

            ultimo_erro = f"Serviço de participantes retornou HTTP {resposta.status_code}: {detalhe}"
        except requests.Timeout:
            ultimo_erro = f"Tempo limite excedido ao comunicar com o serviço de participantes ({timeout}s)."
        except requests.RequestException as exc:
            ultimo_erro = f"Serviço de participantes indisponível ({exc})."

        if tentativa < MAX_TENTATIVAS - 1:
            atraso = 0.2 * (2 ** tentativa)
            logger.warning(
                "Tentativa %s/%s falhou (%s %s): %s. Retentando em %.1fs.",
                tentativa + 1,
                MAX_TENTATIVAS,
                metodo,
                url,
                ultimo_erro,
                atraso,
            )
            time.sleep(atraso)

    raise ErroIntegracaoParticipante(
        f"Falha na comunicação com o serviço de participantes: {ultimo_erro}",
        status_http=503,
    )


def buscar_participante(participante_id):
    """Consulta um participante pelo ID no serviço de participantes (GET)."""
    url = f"{_obter_url_base()}/participantes/{participante_id}"
    return _executar_requisicao("GET", url)


def atualizar_pontos(participante_id, delta):
    """Credita (delta > 0) ou estorna (delta < 0) pontos de fidelidade no serviço de participantes (PATCH)."""
    url = f"{_obter_url_base()}/participantes/{participante_id}/pontos"
    return _executar_requisicao("PATCH", url, json_body={"delta": delta})
