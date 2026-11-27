from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def _agora_iso():
    """Retorna o timestamp UTC atual formatado em ISO-8601."""
    return datetime.now(timezone.utc).isoformat()


class Evento(db.Model):
    """Representa um evento cadastrado e suas vagas disponíveis."""

    __tablename__ = "eventos"

    id = db.Column(db.Integer, primary_key=True)
    titulo = db.Column(db.String(140), nullable=False)
    categoria = db.Column(db.String(60), nullable=False)
    descricao = db.Column(db.String(500), nullable=False, default="")
    data_evento = db.Column(db.String(40), nullable=False)
    preco_ingresso = db.Column(db.Float, nullable=False, default=0.0)
    vagas_totais = db.Column(db.Integer, nullable=False)
    vagas_disponiveis = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="ATIVO")
    local_id = db.Column(db.Integer, nullable=False)
    criado_em = db.Column(db.String(40), nullable=False, default=_agora_iso)

    def to_dict(self, local=None, aviso_integracao=None):
        """Serializa o evento para JSON, incluindo dados opcionais do local."""
        dados = {
            "id": self.id,
            "titulo": self.titulo,
            "categoria": self.categoria,
            "descricao": self.descricao,
            "data_evento": self.data_evento,
            "preco_ingresso": round(float(self.preco_ingresso), 2),
            "vagas_totais": self.vagas_totais,
            "vagas_disponiveis": self.vagas_disponiveis,
            "status": self.status,
            "local_id": self.local_id,
            "criado_em": self.criado_em,
        }
        if local is not None or aviso_integracao is not None:
            dados["local"] = local
        if aviso_integracao:
            dados["aviso_integracao"] = aviso_integracao
        return dados
