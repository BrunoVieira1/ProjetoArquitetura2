import json
import logging
import os
import queue
import threading
import time
import uuid
from datetime import datetime, timezone

import requests
from models import EventoOutbox, db

logger = logging.getLogger("servico_ingressos")

MAX_TENTATIVAS_WORKER = 5


class FilaEventosAssincrona:
    """Fila em memória apoiada por Outbox em SQLite para despacho assíncrono de eventos."""

    def __init__(self, app):
        self.app = app
        self._fila = queue.Queue()
        self._parar_evento = threading.Event()
        self._thread = None

    def iniciar(self):
        """Inicia o worker em background e reprocessa eventos pendentes do outbox."""
        if self._thread and self._thread.is_alive():
            return
        self._parar_evento.clear()
        self._thread = threading.Thread(
            target=self._loop_worker,
            name="worker-outbox-ingressos",
            daemon=True,
        )
        self._thread.start()
        self._recarregar_pendentes()

    def parar(self):
        """Sinaliza encerramento limpo do worker em background."""
        self._parar_evento.set()
        self._fila.put(None)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _recarregar_pendentes(self):
        with self.app.app_context():
            pendentes = (
                EventoOutbox.query.filter_by(status="PENDENTE")
                .order_by(EventoOutbox.id.asc())
                .all()
            )
            for item in pendentes:
                self._fila.put(item.id)

    def enfileirar_evento(self, tipo_evento, participante_id, mensagem, dados_extras=None, correlation_id="sistema"):
        """Persiste o evento na tabela outbox e notifica o worker sem bloquear a API."""
        base_url = os.environ.get("PARTICIPANTES_SERVICE_URL", "http://127.0.0.1:5003").rstrip("/")
        destino_url = f"{base_url}/notificacoes"
        evento_externo_id = f"evt-{uuid.uuid4().hex[:16]}"

        payload = {
            "evento_externo_id": evento_externo_id,
            "participante_id": participante_id,
            "tipo_evento": tipo_evento,
            "mensagem": mensagem,
            "payload": dados_extras or {},
        }

        registro = EventoOutbox(
            evento_externo_id=evento_externo_id,
            tipo_evento=tipo_evento,
            destino_url=destino_url,
            payload_json=json.dumps(payload, ensure_ascii=False),
            correlation_id=correlation_id or "sistema",
            status="PENDENTE",
        )
        db.session.add(registro)
        db.session.commit()

        logger.info(
            "Evento assíncrono enfileirado outbox_id=%s tipo=%s participante_id=%s",
            registro.id,
            tipo_evento,
            participante_id,
        )
        self._fila.put(registro.id)
        return registro.to_dict()

    def _loop_worker(self):
        while not self._parar_evento.is_set():
            try:
                outbox_id = self._fila.get(timeout=0.5)
            except queue.Empty:
                continue

            if outbox_id is None:
                self._fila.task_done()
                break

            try:
                self._processar_item(outbox_id)
            except Exception as exc:
                logger.exception("Erro inesperado no worker da fila outbox_id=%s: %s", outbox_id, exc)
            finally:
                self._fila.task_done()

    def _processar_item(self, outbox_id):
        with self.app.app_context():
            registro = db.session.get(EventoOutbox, outbox_id)
            if not registro or registro.status == "ENVIADO":
                return

            payload = json.loads(registro.payload_json)
            headers = {
                "Content-Type": "application/json",
                "X-Correlation-ID": registro.correlation_id or "worker",
            }
            timeout = float(os.environ.get("REQUEST_TIMEOUT", "5.0"))

            for tentativa in range(1, MAX_TENTATIVAS_WORKER + 1):
                if self._parar_evento.is_set():
                    return
                registro.tentativas = tentativa
                try:
                    resposta = requests.post(
                        registro.destino_url,
                        json=payload,
                        headers=headers,
                        timeout=timeout,
                    )
                    if 200 <= resposta.status_code < 300:
                        registro.status = "ENVIADO"
                        registro.ultimo_erro = None
                        registro.enviado_em = datetime.now(timezone.utc).isoformat()
                        db.session.commit()
                        logger.info(
                            "Evento assíncrono entregue outbox_id=%s tipo=%s tentativas=%s",
                            registro.id,
                            registro.tipo_evento,
                            tentativa,
                        )
                        return

                    registro.ultimo_erro = f"HTTP {resposta.status_code}: {resposta.text[:200]}"
                    if 400 <= resposta.status_code < 500:
                        registro.status = "FALHA"
                        db.session.commit()
                        logger.error(
                            "Evento assíncrono falhou permanentemente outbox_id=%s: %s",
                            registro.id,
                            registro.ultimo_erro,
                        )
                        return
                except requests.RequestException as exc:
                    registro.ultimo_erro = str(exc)[:280]

                db.session.commit()
                if tentativa < MAX_TENTATIVAS_WORKER:
                    time.sleep(0.2 * tentativa)

            registro.status = "FALHA"
            db.session.commit()
            logger.error(
                "Evento assíncrono esgotou tentativas outbox_id=%s: %s",
                registro.id,
                registro.ultimo_erro,
            )
