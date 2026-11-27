from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def _agora_iso():
    """Retorna o timestamp UTC atual formatado em ISO-8601."""
    return datetime.now(timezone.utc).isoformat()


class Ingresso(db.Model):
    """Representa um ingresso emitido para um participante em um evento."""

    __tablename__ = "ingressos"

    id = db.Column(db.Integer, primary_key=True)
    codigo_ingresso = db.Column(db.String(40), nullable=False, unique=True)
    evento_id = db.Column(db.Integer, nullable=False)
    participante_id = db.Column(db.Integer, nullable=False)
    quantidade = db.Column(db.Integer, nullable=False, default=1)
    valor_unitario = db.Column(db.Float, nullable=False, default=0.0)
    valor_total = db.Column(db.Float, nullable=False, default=0.0)
    pontos_gerados = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(20), nullable=False, default="CONFIRMADO")
    criado_em = db.Column(db.String(40), nullable=False, default=_agora_iso)

    def to_dict(self, evento=None, participante=None, avisos_integracao=None):
        """Serializa o ingresso para JSON com enriquecimento opcional."""
        dados = {
            "id": self.id,
            "codigo_ingresso": self.codigo_ingresso,
            "evento_id": self.evento_id,
            "participante_id": self.participante_id,
            "quantidade": self.quantidade,
            "valor_unitario": round(float(self.valor_unitario), 2),
            "valor_total": round(float(self.valor_total), 2),
            "pontos_gerados": self.pontos_gerados,
            "status": self.status,
            "criado_em": self.criado_em,
        }
        if evento is not None:
            dados["evento"] = evento
        if participante is not None:
            dados["participante"] = participante
        if avisos_integracao:
            dados["avisos_integracao"] = avisos_integracao
        return dados


class EventoOutbox(db.Model):
    """Tabela outbox para despacho assíncrono confiável de eventos de domínio."""

    __tablename__ = "eventos_outbox"

    id = db.Column(db.Integer, primary_key=True)
    evento_externo_id = db.Column(db.String(80), nullable=False, unique=True)
    tipo_evento = db.Column(db.String(60), nullable=False)
    destino_url = db.Column(db.String(255), nullable=False)
    payload_json = db.Column(db.Text, nullable=False)
    correlation_id = db.Column(db.String(40), nullable=False, default="sistema")
    status = db.Column(db.String(20), nullable=False, default="PENDENTE")
    tentativas = db.Column(db.Integer, nullable=False, default=0)
    ultimo_erro = db.Column(db.String(300), nullable=True)
    criado_em = db.Column(db.String(40), nullable=False, default=_agora_iso)
    enviado_em = db.Column(db.String(40), nullable=True)

    def to_dict(self):
        """Serializa o registro da fila outbox para inspeção via API."""
        return {
            "id": self.id,
            "evento_externo_id": self.evento_externo_id,
            "tipo_evento": self.tipo_evento,
            "destino_url": self.destino_url,
            "payload_json": self.payload_json,
            "correlation_id": self.correlation_id,
            "status": self.status,
            "tentativas": self.tentativas,
            "ultimo_erro": self.ultimo_erro,
            "criado_em": self.criado_em,
            "enviado_em": self.enviado_em,
        }
