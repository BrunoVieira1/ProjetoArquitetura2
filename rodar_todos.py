"""Inicia os 4 microsserviços EventFlow localmente em processos paralelos."""

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent

SERVICOS = [
    ("servico_locais", "5001", RAIZ / "servico_locais" / "app.py"),
    ("servico_eventos", "5002", RAIZ / "servico_eventos" / "app.py"),
    ("servico_participantes", "5003", RAIZ / "servico_participantes" / "app.py"),
    ("servico_ingressos", "5004", RAIZ / "servico_ingressos" / "app.py"),
]


def _encaminhar_saida(nome, stream):
    for linha in iter(stream.readline, ""):
        if linha:
            print(f"[{nome}] {linha}", end="", flush=True)
    stream.close()


def main():
    processos = []
    threads = []

    env_base = os.environ.copy()
    env_base.setdefault("LOCAIS_SERVICE_URL", "http://127.0.0.1:5001")
    env_base.setdefault("EVENTOS_SERVICE_URL", "http://127.0.0.1:5002")
    env_base.setdefault("PARTICIPANTES_SERVICE_URL", "http://127.0.0.1:5003")
    env_base.setdefault("SEED_DB", "true")

    print("Iniciando os 4 microsserviços EventFlow (pressione Ctrl+C para encerrar)...")

    try:
        for nome, porta, script in SERVICOS:
            env = env_base.copy()
            env["PORT"] = porta
            env["PYTHONUNBUFFERED"] = "1"
            proc = subprocess.Popen(
                [sys.executable, str(script)],
                cwd=str(script.parent),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            processos.append((nome, proc))
            t = threading.Thread(target=_encaminhar_saida, args=(nome, proc.stdout), daemon=True)
            t.start()
            threads.append(t)
            print(f" -> {nome} iniciado na porta {porta} (PID {proc.pid})")

        while True:
            for nome, proc in processos:
                codigo = proc.poll()
                if codigo is not None:
                    print(f"[AVISO] {nome} encerrou inesperadamente com código {codigo}.")
                    return codigo
            time.sleep(1.0)
    except KeyboardInterrupt:
        print("\nEncerrando microsserviços...")
    finally:
        for _nome, proc in processos:
            if proc.poll() is None:
                proc.terminate()
        for _nome, proc in processos:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        print("Todos os microsserviços foram encerrados.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
