from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def _agora_iso():
    """Retorna o timestamp UTC atual formatado em ISO-8601."""
    return datetime.now(timezone.utc).isoformat()


class Local(db.Model):
    """Representa um espaço físico onde eventos podem ser realizados."""

    __tablename__ = "locais"

    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), nullable=False)
    cidade = db.Column(db.String(80), nullable=False)
    endereco = db.Column(db.String(200), nullable=False)
    capacidade_maxima = db.Column(db.Integer, nullable=False)
    ativo = db.Column(db.Boolean, nullable=False, default=True)
    criado_em = db.Column(db.String(40), nullable=False, default=_agora_iso)

    def to_dict(self):
        """Serializa o local para resposta JSON."""
        return {
            "id": self.id,
            "nome": self.nome,
            "cidade": self.cidade,
            "endereco": self.endereco,
            "capacidade_maxima": self.capacidade_maxima,
            "ativo": self.ativo,
            "criado_em": self.criado_em,
        }
