"""Interface pública do Financeiro (FinanceiroPort), lida pelo Gerencial (REQ 15 e 17)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .dominio.portas import RepositorioDePagamentos


@dataclass(frozen=True)
class PagamentoResumo:
    id: int
    atendimento_id: int
    tutor_id: int
    total_centavos: int
    forma: str
    parcelas: int
    registrado_em: datetime
    estornado: bool
    estornado_em: datetime | None
    itens: tuple[tuple[str, int], ...]


class FinanceiroPort:
    def __init__(self, pagamentos: RepositorioDePagamentos) -> None:
        self._repo = pagamentos

    def pagamentos_no_periodo(self, inicio: date, fim: date) -> list[PagamentoResumo]:
        ini = datetime.combine(inicio, time(0))
        return [
            PagamentoResumo(
                p.id, p.atendimento_id, p.tutor_id, p.total_centavos, p.forma.value, p.parcelas, p.registrado_em,
                p.estorno is not None, p.estorno.estornado_em if p.estorno else None,
                tuple((i.descricao, i.valor_centavos) for i in p.itens),
            )
            for p in self._repo.no_periodo(ini, datetime.combine(fim, time(0)) + timedelta(days=1))
        ]

    def atendimentos_pagos(self, ids: list[int]) -> set[int]:
        return self._repo.atendimentos_pagos(ids)
