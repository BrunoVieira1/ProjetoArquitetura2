from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def _agora_iso():
    """Retorna o timestamp UTC atual formatado em ISO-8601."""
    return datetime.now(timezone.utc).isoformat()


class Participante(db.Model):
    """Representa um usuário participante cadastrado na plataforma."""

    __tablename__ = "participantes"

    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(140), nullable=False, unique=True)
    cpf = db.Column(db.String(20), nullable=False, unique=True)
    preferencias_categoria = db.Column(db.String(120), nullable=False, default="Tecnologia")
    pontos_fidelidade = db.Column(db.Integer, nullable=False, default=0)
    ativo = db.Column(db.Boolean, nullable=False, default=True)
    criado_em = db.Column(db.String(40), nullable=False, default=_agora_iso)

    def to_dict(self):
        """Serializa o participante para resposta JSON."""
        return {
            "id": self.id,
            "nome": self.nome,
            "email": self.email,
            "cpf": self.cpf,
            "preferencias_categoria": self.preferencias_categoria,
            "pontos_fidelidade": self.pontos_fidelidade,
            "ativo": self.ativo,
            "criado_em": self.criado_em,
        }


class Notificacao(db.Model):
    """Registra notificações recebidas de eventos assíncronos de forma idempotente."""

    __tablename__ = "notificacoes"

    id = db.Column(db.Integer, primary_key=True)
    evento_externo_id = db.Column(db.String(80), unique=True, nullable=True)
    participante_id = db.Column(db.Integer, nullable=False)
    tipo_evento = db.Column(db.String(60), nullable=False)
    mensagem = db.Column(db.String(300), nullable=False)
    payload_json = db.Column(db.Text, nullable=False, default="{}")
    lida = db.Column(db.Boolean, nullable=False, default=False)
    recebida_em = db.Column(db.String(40), nullable=False, default=_agora_iso)

    def to_dict(self):
        """Serializa a notificação para resposta JSON."""
        return {
            "id": self.id,
            "evento_externo_id": self.evento_externo_id,
            "participante_id": self.participante_id,
            "tipo_evento": self.tipo_evento,
            "mensagem": self.mensagem,
            "payload_json": self.payload_json,
            "lida": self.lida,
            "recebida_em": self.recebida_em,
        }
