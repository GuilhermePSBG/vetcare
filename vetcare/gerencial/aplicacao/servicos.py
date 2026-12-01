"""Dashboard financeiro (REQ 15).

Somente leitura: o Gerencial nunca grava nada e só lê pelas interfaces públicas
de Financeiro, Clínico e Agenda (ADR-017). As consultas são limitadas
a 1 ano e rodam fora do fluxo de atendimento (ADR-020).
"""
from __future__ import annotations

from datetime import date
from typing import Protocol

from ..dominio.indicadores import calcular_dashboard, validar_periodo

class FinanceiroLeitura(Protocol):
    def pagamentos_no_periodo(self, inicio: date, fim: date) -> list: ...


class ClinicoLeitura(Protocol):
    def atendimentos_no_periodo(self, inicio: date, fim: date) -> list: ...


class AgendaLeitura(Protocol):
    def contagem_por_status(self, inicio: date, fim: date) -> dict[str, int]: ...


class DashboardService:
    def __init__(self, financeiro: FinanceiroLeitura, clinico: ClinicoLeitura, agenda: AgendaLeitura) -> None:
        self._financeiro = financeiro
        self._clinico = clinico
        self._agenda = agenda

    def calcular(self, inicio: date, fim: date) -> dict:
        validar_periodo(inicio, fim)
        return calcular_dashboard(
            inicio, fim,
            self._financeiro.pagamentos_no_periodo(inicio, fim),
            self._clinico.atendimentos_no_periodo(inicio, fim),
            self._agenda.contagem_por_status(inicio, fim),
        )
