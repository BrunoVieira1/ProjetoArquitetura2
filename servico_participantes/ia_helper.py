import json
import logging
import os

import requests

logger = logging.getLogger("servico_participantes")


def _extrair_json_gemini(texto):
    """Limpa possíveis blocos markdown da resposta do modelo e faz parse do JSON."""
    limpo = texto.strip()
    if limpo.startswith("```"):
        linhas = limpo.splitlines()
        if linhas and linhas[0].startswith("```"):
            linhas = linhas[1:]
        if linhas and linhas[-1].strip() == "```":
            linhas = linhas[:-1]
        limpo = "\n".join(linhas).strip()
    return json.loads(limpo)


def _recomendar_via_gemini(participante_dict, eventos_lista, api_key):
    """Consulta a API REST do Gemini para ranquear eventos conforme perfil do participante."""
    modelo = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
    timeout = float(os.environ.get("REQUEST_TIMEOUT", "8.0"))
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent?key={api_key}"

    prompt = (
        "Você é um assistente de recomendação de eventos. "
        "Dado o perfil do participante e a lista de eventos ativos em JSON, "
        "retorne APENAS um JSON válido com a chave 'recomendacoes', sendo uma lista ordenada do maior para o menor score (0 a 100). "
        "Cada item deve conter exatamente: evento_id (int), titulo (str), categoria (str), score (int), justificativa (str curta em português).\n\n"
        f"Participante: {json.dumps(participante_dict, ensure_ascii=False)}\n"
        f"Eventos ativos: {json.dumps(eventos_lista, ensure_ascii=False)}"
    )

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2},
    }

    resposta = requests.post(url, json=payload, timeout=timeout)
    resposta.raise_for_status()
    corpo = resposta.json()
    candidatos = corpo.get("candidates", [])
    if not candidatos:
        raise ValueError("Resposta vazia da API Gemini.")
    texto = candidatos[0]["content"]["parts"][0]["text"]
    dados = _extrair_json_gemini(texto)
    recomendacoes = dados.get("recomendacoes", [])
    if not isinstance(recomendacoes, list) or not recomendacoes:
        raise ValueError("Formato inesperado de recomendações retornado pela API Gemini.")
    return sorted(recomendacoes, key=lambda item: item.get("score", 0), reverse=True)


def _recomendar_heuristica(participante_dict, eventos_lista):
    """Fallback local determinístico baseado em afinidade de categoria, pontos e vagas."""
    preferencias = [
        p.strip().lower()
        for p in str(participante_dict.get("preferencias_categoria", "")).split(",")
        if p.strip()
    ]
    pontos = int(participante_dict.get("pontos_fidelidade", 0))
    recomendacoes = []

    for evento in eventos_lista:
        score = 35
        motivos = []
        categoria = str(evento.get("categoria", "")).strip()
        categoria_lower = categoria.lower()
        vagas = int(evento.get("vagas_disponiveis", 0))
        preco = float(evento.get("preco_ingresso", 0.0))

        if any(pref in categoria_lower or categoria_lower in pref for pref in preferencias):
            score += 40
            motivos.append(f"Combina com sua preferência em {categoria}")
        else:
            motivos.append(f"Categoria {categoria} para ampliar seus interesses")

        if pontos >= 20 and preco <= 100:
            score += 15
            motivos.append(f"Seus {pontos} pontos de fidelidade favorecem eventos nessa faixa de preço (R$ {preco:.2f})")
        elif preco == 0:
            score += 15
            motivos.append("Entrada gratuita")

        if vagas >= 10:
            score += 10
            motivos.append(f"Boa disponibilidade ({vagas} vagas)")
        elif vagas > 0:
            score += 5
            motivos.append(f"Últimas vagas ({vagas} restantes)")

        recomendacoes.append(
            {
                "evento_id": evento["id"],
                "titulo": evento["titulo"],
                "categoria": categoria,
                "preco_ingresso": preco,
                "vagas_disponiveis": vagas,
                "score": min(score, 100),
                "justificativa": "; ".join(motivos) + ".",
            }
        )

    return sorted(recomendacoes, key=lambda item: item["score"], reverse=True)


def gerar_recomendacoes(participante_dict, eventos_lista):
    """Gera recomendações personalizadas usando Gemini AI quando configurado ou heurística local."""
    if not eventos_lista:
        return {
            "participante_id": participante_dict["id"],
            "origem": "sem_eventos_ativos",
            "recomendacoes": [],
        }

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key:
        try:
            recomendacoes = _recomendar_via_gemini(participante_dict, eventos_lista, api_key)
            return {
                "participante_id": participante_dict["id"],
                "origem": "gemini_ai",
                "recomendacoes": recomendacoes,
            }
        except Exception as exc:
            logger.warning("Falha ao consultar Gemini AI, aplicando fallback heurístico local: %s", exc)

    recomendacoes = _recomendar_heuristica(participante_dict, eventos_lista)
    return {
        "participante_id": participante_dict["id"],
        "origem": "heuristica_local",
        "recomendacoes": recomendacoes,
    }
