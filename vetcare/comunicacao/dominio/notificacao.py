"""Notificação ao tutor (REQ 16) e a fila Outbox (ADR-007).

- A notificação é gravada na mesma transação do fato de origem (consulta agendada,
  vacina registrada...). Se a transação falha, nenhuma notificação "fantasma" sai.
- O envio é feito depois, por um despachante, com retentativa e espera crescente
  (1, 2, 4, 8 minutos). Após 5 falhas a notificação fica como FALHOU e pode ser
  reenviada manualmente.
- Lembretes podem ser agendados para o futuro (`agendada_para`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

MAX_TENTATIVAS = 5


class Canal(str, Enum):
    EMAIL = "EMAIL"
    SMS = "SMS"


class StatusNotificacao(str, Enum):
    PENDENTE = "PENDENTE"
    ENVIADA = "ENVIADA"
    FALHOU = "FALHOU"
    CANCELADA = "CANCELADA"


@dataclass
class Notificacao:
    tipo: str
    canal: Canal
    destinatario: str
    assunto: str
    corpo: str
    referencia: str  # ex.: "consulta:12", usada para cancelar lembretes
    agendada_para: datetime
    sensivel: bool = False  # corpo com link de senha: não é exibido na tela
    status: StatusNotificacao = StatusNotificacao.PENDENTE
    tentativas: int = 0
    proxima_tentativa: datetime | None = None
    ultimo_erro: str | None = None
    enviada_em: datetime | None = None
    id: int | None = None
    criado_em: datetime = field(default_factory=lambda: datetime.now().replace(microsecond=0))

    def pronta(self, agora: datetime) -> bool:
        return (self.status == StatusNotificacao.PENDENTE and self.agendada_para <= agora
                and (self.proxima_tentativa is None or self.proxima_tentativa <= agora))

    def registrar_envio(self, agora: datetime) -> None:
        self.status = StatusNotificacao.ENVIADA
        self.enviada_em = agora.replace(microsecond=0)
        self.tentativas += 1
        self.ultimo_erro = None

    def registrar_falha(self, erro: str, agora: datetime) -> None:
        """Espera crescente: 1, 2, 4, 8 minutos; na 5ª falha desiste."""
        self.tentativas += 1
        self.ultimo_erro = erro[:300]
        if self.tentativas >= MAX_TENTATIVAS:
            self.status = StatusNotificacao.FALHOU
            self.proxima_tentativa = None
        else:
            self.proxima_tentativa = (agora + timedelta(minutes=2 ** (self.tentativas - 1))).replace(microsecond=0)

    def reenviar(self) -> None:
        self.status = StatusNotificacao.PENDENTE
        self.tentativas = 0
        self.proxima_tentativa = None


def escolher_canal(email: str | None, telefone: str | None) -> tuple[Canal, str] | None:
    """E-mail quando o tutor tem; senão SMS no celular; sem contato, não notifica."""
    if email:
        return Canal.EMAIL, email
    if telefone:
        return Canal.SMS, telefone
    return None
