"""Interface pública do módulo Agenda (AgendaPort).

Consumida pelo módulo Clínico (localizar a consulta e marcá-la como realizada
ao registrar o atendimento) e, somente para leitura, pelo Gerencial (ADR-017).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from vetcare.compartilhado.excecoes import NaoEncontrado

from .aplicacao.servicos import AgendamentoService
from .dominio.consulta import StatusConsulta
from .dominio.portas import RepositorioDeConsultas

__all__ = ["AgendaPort", "ConsultaResumo", "StatusConsulta"]


@dataclass(frozen=True)
class ConsultaResumo:
    id: int
    animal_id: int
    tutor_id: int
    veterinario_id: int
    inicio: datetime
    status: str
    motivo: str | None


def _resumo(c) -> ConsultaResumo:
    return ConsultaResumo(c.id, c.animal_id, c.tutor_id, c.veterinario_id, c.inicio, c.status.value, c.motivo)


class AgendaPort:
    def __init__(self, servico: AgendamentoService, repositorio: RepositorioDeConsultas) -> None:
        self._servico = servico
        self._repo = repositorio

    def consulta(self, id: int) -> ConsultaResumo | None:
        try:
            return _resumo(self._servico.obter(id))
        except NaoEncontrado:
            return None

    def marcar_realizada(self, id: int) -> ConsultaResumo:
        return _resumo(self._servico.marcar_realizada(id))

    # ------------------------------------------------ leitura para o Gerencial
    def consultas_no_periodo(self, inicio: date, fim: date) -> list[ConsultaResumo]:
        ini = datetime.combine(inicio, time(0))
        return [_resumo(c) for c in self._repo.no_periodo(ini, datetime.combine(fim, time(0)) + timedelta(days=1), None)]

    def contagem_por_status(self, inicio: date, fim: date) -> dict[str, int]:
        ini = datetime.combine(inicio, time(0))
        return self._repo.contagem_por_status(ini, datetime.combine(fim, time(0)) + timedelta(days=1))
