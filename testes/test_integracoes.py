import http.server
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent


def _esperar_health(url, timeout=15.0):
    limite = time.time() + timeout
    while time.time() < limite:
        try:
            resp = requests.get(f"{url}/health", timeout=1.0)
            if resp.status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"Serviço em {url} não respondeu /health dentro de {timeout}s.")


def _iniciar_servico(pasta, porta, db_path, log_path, env_extra=None):
    env = os.environ.copy()
    env["PORT"] = str(porta)
    env["DATABASE_URL"] = f"sqlite:///{Path(db_path).as_posix()}"
    env["SEED_DB"] = "true"
    env["REQUEST_TIMEOUT"] = "2.0"
    env["PYTHONUNBUFFERED"] = "1"
    if env_extra:
        env.update(env_extra)

    log_file = open(log_path, "w", encoding="utf-8")
    try:
        proc = subprocess.Popen(
            [sys.executable, str(RAIZ / pasta / "app.py")],
            cwd=str(RAIZ / pasta),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )
        _esperar_health(f"http://127.0.0.1:{porta}")
        return proc, log_file
    except Exception:
        log_file.close()
        raise


def _encerrar_processo(proc_e_log):
    if not proc_e_log:
        return
    proc, log_file = proc_e_log
    try:
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
    finally:
        if log_file and not log_file.closed:
            log_file.close()


class _ProxyFalhaPontos(http.server.BaseHTTPRequestHandler):
    """Proxy HTTP que repassa GETs ao serviço de participantes, mas falha com 503 em PATCH .../pontos."""

    destino_real = "http://127.0.0.1:5103"

    def log_message(self, format, *args):
        return

    def do_GET(self):
        url = f"{self.destino_real}{self.path}"
        resp = requests.get(url, headers={"X-Correlation-ID": self.headers.get("X-Correlation-ID", "")}, timeout=3.0)
        self.send_response(resp.status_code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(resp.content)

    def do_PATCH(self):
        if "/pontos" in self.path:
            corpo = b'{"erro": "Falha simulada no servico de participantes"}'
            self.send_response(503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
            return

        tamanho = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(tamanho) if tamanho else None
        resp = requests.patch(f"{self.destino_real}{self.path}", data=body, headers={"Content-Type": "application/json"}, timeout=3.0)
        self.send_response(resp.status_code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(resp.content)


class TestIntegracoesEventFlow(unittest.TestCase):
    """Testes ponta a ponta dos 4 microsserviços rodando em processos e portas reais."""

    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        base = Path(cls.temp_dir.name)

        cls.url_locais = "http://127.0.0.1:5101"
        cls.url_eventos = "http://127.0.0.1:5102"
        cls.url_participantes = "http://127.0.0.1:5103"
        cls.url_ingressos = "http://127.0.0.1:5104"

        cls.processos = []
        try:
            cls.processos.append(
                _iniciar_servico("servico_locais", 5101, base / "locais.db", base / "locais.log")
            )
            cls.processos.append(
                _iniciar_servico(
                    "servico_eventos",
                    5102,
                    base / "eventos.db",
                    base / "eventos.log",
                    {"LOCAIS_SERVICE_URL": cls.url_locais},
                )
            )
            cls.processos.append(
                _iniciar_servico(
                    "servico_participantes",
                    5103,
                    base / "participantes.db",
                    base / "participantes.log",
                    {"EVENTOS_SERVICE_URL": cls.url_eventos, "GEMINI_API_KEY": ""},
                )
            )
            cls.processos.append(
                _iniciar_servico(
                    "servico_ingressos",
                    5104,
                    base / "ingressos.db",
                    base / "ingressos.log",
                    {
                        "EVENTOS_SERVICE_URL": cls.url_eventos,
                        "PARTICIPANTES_SERVICE_URL": cls.url_participantes,
                    },
                )
            )
        except Exception:
            for proc in cls.processos:
                _encerrar_processo(proc)
            cls.temp_dir.cleanup()
            raise

    @classmethod
    def tearDownClass(cls):
        for proc in cls.processos:
            _encerrar_processo(proc)
        cls.temp_dir.cleanup()

    def test_01_health_e_correlation_id(self):
        cid = "teste-cid-001"
        for url, nome in (
            (self.url_locais, "servico_locais"),
            (self.url_eventos, "servico_eventos"),
            (self.url_participantes, "servico_participantes"),
            (self.url_ingressos, "servico_ingressos"),
        ):
            resp = requests.get(f"{url}/health", headers={"X-Correlation-ID": cid}, timeout=3.0)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["servico"], nome)
            self.assertEqual(resp.headers.get("X-Correlation-ID"), cid)

    def test_02_crud_locais_eventos_participantes(self):
        # Criar e atualizar local
        resp_local = requests.post(
            f"{self.url_locais}/locais",
            json={
                "nome": "Arena Teste",
                "cidade": "Tubarão",
                "endereco": "Rua Central, 100",
                "capacidade_maxima": 150,
                "ativo": True,
            },
            timeout=3.0,
        )
        self.assertEqual(resp_local.status_code, 201)
        local_id = resp_local.json()["id"]

        resp_put = requests.put(
            f"{self.url_locais}/locais/{local_id}",
            json={"capacidade_maxima": 200},
            timeout=3.0,
        )
        self.assertEqual(resp_put.status_code, 200)
        self.assertEqual(resp_put.json()["capacidade_maxima"], 200)

        # Criar participante e validar unicidade
        resp_part = requests.post(
            f"{self.url_participantes}/participantes",
            json={
                "nome": "Joao Teste",
                "email": "joao.teste@eventflow.local",
                "cpf": "999.999.999-99",
                "preferencias_categoria": "Tecnologia",
            },
            timeout=3.0,
        )
        self.assertEqual(resp_part.status_code, 201)
        part_id = resp_part.json()["id"]

        resp_dup = requests.post(
            f"{self.url_participantes}/participantes",
            json={
                "nome": "Outro",
                "email": "joao.teste@eventflow.local",
                "cpf": "888.888.888-88",
            },
            timeout=3.0,
        )
        self.assertEqual(resp_dup.status_code, 409)

        # Limpeza do participante e local criados
        self.assertEqual(requests.delete(f"{self.url_participantes}/participantes/{part_id}", timeout=3.0).status_code, 200)
        self.assertEqual(requests.delete(f"{self.url_locais}/locais/{local_id}", timeout=3.0).status_code, 200)

    def test_03_busca1_eventos_locais_regras_e_enriquecimento(self):
        # Enriquecimento GET /eventos/1 com local
        resp_get = requests.get(f"{self.url_eventos}/eventos/1", timeout=3.0)
        self.assertEqual(resp_get.status_code, 200)
        corpo = resp_get.json()
        self.assertIsNotNone(corpo.get("local"))
        self.assertEqual(corpo["local"]["id"], corpo["local_id"])

        # Erro 422 para local inativo (id=3 no seed)
        resp_inativo = requests.post(
            f"{self.url_eventos}/eventos",
            json={
                "titulo": "Evento Local Inativo",
                "categoria": "Tecnologia",
                "data_evento": "2026-12-28T19:00:00",
                "preco_ingresso": 50.0,
                "vagas_totais": 20,
                "local_id": 3,
            },
            timeout=3.0,
        )
        self.assertEqual(resp_inativo.status_code, 422)
        self.assertIn("inativo", resp_inativo.json()["erro"].lower())

        # Erro 422 para capacidade excedida (local 1 tem capacidade 300)
        resp_cap = requests.post(
            f"{self.url_eventos}/eventos",
            json={
                "titulo": "Evento Lotado",
                "categoria": "Tecnologia",
                "data_evento": "2026-12-28T19:00:00",
                "preco_ingresso": 50.0,
                "vagas_totais": 500,
                "local_id": 1,
            },
            timeout=3.0,
        )
        self.assertEqual(resp_cap.status_code, 422)
        self.assertIn("capacidade", resp_cap.json()["erro"].lower())

        # Sucesso ao criar evento válido
        resp_ok = requests.post(
            f"{self.url_eventos}/eventos",
            json={
                "titulo": "Evento Integrado Valido",
                "categoria": "Tecnologia",
                "data_evento": "2026-12-29T19:00:00",
                "preco_ingresso": 40.0,
                "vagas_totais": 25,
                "local_id": 1,
            },
            timeout=3.0,
        )
        self.assertEqual(resp_ok.status_code, 201)
        evento_id = resp_ok.json()["id"]
        self.assertEqual(resp_ok.json()["local"]["nome"], "Auditório SATC")
        self.assertEqual(requests.delete(f"{self.url_eventos}/eventos/{evento_id}", timeout=3.0).status_code, 200)

    def test_04_emissao_ingresso_alteracao_distribuida_fila_assincrona_e_cancelamento(self):
        # Erro 422 para participante inativo (id=3)
        resp_inativo = requests.post(
            f"{self.url_ingressos}/ingressos",
            json={"evento_id": 2, "participante_id": 3, "quantidade": 1},
            timeout=3.0,
        )
        self.assertEqual(resp_inativo.status_code, 422)

        # Erro 422 para vagas insuficientes (evento 3 tem 60 vagas)
        resp_sem_vaga = requests.post(
            f"{self.url_ingressos}/ingressos",
            json={"evento_id": 3, "participante_id": 1, "quantidade": 999},
            timeout=3.0,
        )
        self.assertEqual(resp_sem_vaga.status_code, 422)

        # Capturar saldo inicial de vagas e pontos
        evento_antes = requests.get(f"{self.url_eventos}/eventos/3", timeout=3.0).json()
        part_antes = requests.get(f"{self.url_participantes}/participantes/1", timeout=3.0).json()
        vagas_antes = evento_antes["vagas_disponiveis"]
        pontos_antes = part_antes["pontos_fidelidade"]

        # Emissão válida de 3 ingressos
        resp_emissao = requests.post(
            f"{self.url_ingressos}/ingressos",
            json={"evento_id": 3, "participante_id": 1, "quantidade": 3},
            headers={"X-Correlation-ID": "cid-compra-test"},
            timeout=5.0,
        )
        self.assertEqual(resp_emissao.status_code, 201)
        ingresso = resp_emissao.json()
        ingresso_id = ingresso["id"]
        self.assertEqual(ingresso["status"], "CONFIRMADO")
        self.assertEqual(ingresso["pontos_gerados"], 30)

        # Verificar alterações remotas aplicadas
        evento_depois = requests.get(f"{self.url_eventos}/eventos/3", timeout=3.0).json()
        part_depois = requests.get(f"{self.url_participantes}/participantes/1", timeout=3.0).json()
        self.assertEqual(evento_depois["vagas_disponiveis"], vagas_antes - 3)
        self.assertEqual(part_depois["pontos_fidelidade"], pontos_antes + 30)

        # Aguardar entrega assíncrona via Outbox + Worker
        notificacao_emitido = None
        for _ in range(25):
            notifs = requests.get(f"{self.url_participantes}/participantes/1/notificacoes", timeout=3.0).json()["notificacoes"]
            notificacao_emitido = next((n for n in notifs if n["tipo_evento"] == "INGRESSO_EMITIDO"), None)
            if notificacao_emitido:
                break
            time.sleep(0.2)
        self.assertIsNotNone(notificacao_emitido, "Notificação assíncrona INGRESSO_EMITIDO não foi entregue a tempo.")

        fila = requests.get(f"{self.url_ingressos}/eventos-fila", timeout=3.0).json()["eventos_fila"]
        self.assertTrue(any(item["status"] == "ENVIADO" and item["tipo_evento"] == "INGRESSO_EMITIDO" for item in fila))

        # Cancelar ingresso e validar estorno distribuído + notificação INGRESSO_CANCELADO
        resp_cancel = requests.patch(f"{self.url_ingressos}/ingressos/{ingresso_id}/cancelar", timeout=5.0)
        self.assertEqual(resp_cancel.status_code, 200)
        self.assertEqual(resp_cancel.json()["status"], "CANCELADO")

        evento_pos_cancel = requests.get(f"{self.url_eventos}/eventos/3", timeout=3.0).json()
        part_pos_cancel = requests.get(f"{self.url_participantes}/participantes/1", timeout=3.0).json()
        self.assertEqual(evento_pos_cancel["vagas_disponiveis"], vagas_antes)
        self.assertEqual(part_pos_cancel["pontos_fidelidade"], pontos_antes)

        notificacao_cancelado = None
        for _ in range(25):
            notifs = requests.get(f"{self.url_participantes}/participantes/1/notificacoes", timeout=3.0).json()["notificacoes"]
            notificacao_cancelado = next((n for n in notifs if n["tipo_evento"] == "INGRESSO_CANCELADO"), None)
            if notificacao_cancelado:
                break
            time.sleep(0.2)
        self.assertIsNotNone(notificacao_cancelado, "Notificação assíncrona INGRESSO_CANCELADO não foi entregue a tempo.")

    def test_05_recomendacoes_ia(self):
        resp = requests.get(f"{self.url_participantes}/participantes/1/recomendacoes", timeout=4.0)
        self.assertEqual(resp.status_code, 200)
        dados = resp.json()
        self.assertEqual(dados["participante_id"], 1)
        self.assertIn(dados["origem"], ("heuristica_local", "gemini_ai"))
        self.assertGreaterEqual(len(dados["recomendacoes"]), 1)
        primeiro = dados["recomendacoes"][0]
        self.assertIn("score", primeiro)
        self.assertIn("justificativa", primeiro)

    def test_06_servico_fora_do_ar_retorna_503_claro(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc_eventos_isolado = _iniciar_servico(
                "servico_eventos",
                5112,
                Path(tmp) / "eventos_isolado.db",
                Path(tmp) / "eventos_isolado.log",
                {"LOCAIS_SERVICE_URL": "http://127.0.0.1:5999"},
            )
            try:
                resp = requests.post(
                    "http://127.0.0.1:5112/eventos",
                    json={
                        "titulo": "Teste Sem Locais",
                        "categoria": "Tecnologia",
                        "data_evento": "2026-12-30T10:00:00",
                        "preco_ingresso": 10.0,
                        "vagas_totais": 10,
                        "local_id": 1,
                    },
                    timeout=8.0,
                )
                self.assertEqual(resp.status_code, 503)
                self.assertIn("erro", resp.json())
                self.assertIn("locais", resp.json()["erro"].lower())
            finally:
                _encerrar_processo(proc_eventos_isolado)

    def test_07_compensacao_saga_quando_servico_participantes_falha_nos_pontos(self):
        # Sobe proxy que deixa GET /participantes/1 passar, mas falha com 503 no PATCH .../pontos
        _ProxyFalhaPontos.destino_real = self.url_participantes
        servidor_proxy = http.server.ThreadingHTTPServer(("127.0.0.1", 5119), _ProxyFalhaPontos)
        thread_proxy = threading.Thread(target=servidor_proxy.serve_forever, daemon=True)
        thread_proxy.start()

        vagas_antes = requests.get(f"{self.url_eventos}/eventos/2", timeout=3.0).json()["vagas_disponiveis"]

        with tempfile.TemporaryDirectory() as tmp:
            proc_ingressos_saga = _iniciar_servico(
                "servico_ingressos",
                5114,
                Path(tmp) / "ingressos_saga.db",
                Path(tmp) / "ingressos_saga.log",
                {
                    "EVENTOS_SERVICE_URL": self.url_eventos,
                    "PARTICIPANTES_SERVICE_URL": "http://127.0.0.1:5119",
                },
            )
            try:
                ingressos_antes = requests.get("http://127.0.0.1:5114/ingressos", timeout=3.0).json()["total"]
                resp = requests.post(
                    "http://127.0.0.1:5114/ingressos",
                    json={"evento_id": 2, "participante_id": 1, "quantidade": 4},
                    timeout=10.0,
                )
                self.assertEqual(resp.status_code, 503)
                corpo = resp.json()
                self.assertTrue(corpo.get("compensacao_executada"))
                self.assertIn("Compensação executada", corpo.get("erro", ""))

                # O ingresso local deve ter sido removido pelo rollback
                ingressos_depois = requests.get("http://127.0.0.1:5114/ingressos", timeout=3.0).json()["total"]
                self.assertEqual(ingressos_depois, ingressos_antes)

                # As vagas do evento 2 devem estar integralmente estornadas
                vagas_depois = requests.get(f"{self.url_eventos}/eventos/2", timeout=3.0).json()["vagas_disponiveis"]
                self.assertEqual(vagas_depois, vagas_antes)
            finally:
                _encerrar_processo(proc_ingressos_saga)
                servidor_proxy.shutdown()
                servidor_proxy.server_close()


if __name__ == "__main__":
    unittest.main()
