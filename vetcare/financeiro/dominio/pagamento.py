"""Cobrança (REQ 14): pagamento de consultas e procedimentos.

Regras (ADR-004 da Etapa 1):
- Valores em centavos inteiros (sem erro de arredondamento de ponto flutuante).
- Cada pagamento tem uma chave de idempotência: um clique duplo ou uma retentativa
  devolve o mesmo pagamento, em vez de cobrar duas vezes.
- Pagamento não é editado nem apagado. Um erro é corrigido por estorno, que fica
  registrado à parte, preservando o histórico.
- Um atendimento tem no máximo um pagamento válido (não estornado).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from enum import Enum

from vetcare.compartilhado.excecoes import Conflito, DadosInvalidos
from vetcare.compartilhado.tipos import texto_obrigatorio

VALOR_MAXIMO_CENTAVOS = 10_000_000  # R$ 100.000,00 por item


class FormaPagamento(str, Enum):
    DINHEIRO = "DINHEIRO"
    PIX = "PIX"
    CARTAO_DEBITO = "CARTAO_DEBITO"
    CARTAO_CREDITO = "CARTAO_CREDITO"


def para_centavos(valor: object, campo: str) -> int:
    """Aceita 150, "150", "150.5", "150,50" e devolve centavos inteiros."""
    if isinstance(valor, bool) or valor in (None, ""):
        raise DadosInvalidos(f"Informe o valor de '{campo}'.", {"campo": campo})
    texto = str(valor).strip().replace("R$", "").replace(" ", "")
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        numero = Decimal(texto)
    except InvalidOperation:
        raise DadosInvalidos(f"Valor inválido em '{campo}'.", {"campo": campo})
    if numero < 0 or numero != numero.quantize(Decimal("0.01")):
        raise DadosInvalidos(f"Valor inválido em '{campo}' (use até 2 casas decimais).", {"campo": campo})
    centavos = int(numero * 100)
    if centavos > VALOR_MAXIMO_CENTAVOS:
        raise DadosInvalidos(f"Valor acima do limite em '{campo}'.", {"campo": campo})
    return centavos


@dataclass(frozen=True)
class ItemCobranca:
    descricao: str
    valor_centavos: int


@dataclass(frozen=True)
class Estorno:
    motivo: str
    estornado_por: int | None
    estornado_em: datetime


@dataclass
class Pagamento:
    atendimento_id: int
    tutor_id: int
    itens: tuple[ItemCobranca, ...]
    forma: FormaPagamento
    parcelas: int
    chave_idempotencia: str
    registrado_por: int | None
    registrado_em: datetime = field(default_factory=lambda: datetime.now().replace(microsecond=0))
    estorno: Estorno | None = None
    id: int | None = None

    @property
    def total_centavos(self) -> int:
        return sum(i.valor_centavos for i in self.itens)

    @property
    def status(self) -> str:
        return "ESTORNADO" if self.estorno else "CONFIRMADO"

    @classmethod
    def novo(cls, dados: dict, atendimento_id: int, tutor_id: int, usuario_id: int | None,
             agora: datetime) -> "Pagamento":
        chave = str(dados.get("chave_idempotencia") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9\-_]{8,64}", chave):
            raise DadosInvalidos("Chave de idempotência inválida.", {"campo": "chave_idempotencia"})
        brutos = dados.get("itens")
        if not isinstance(brutos, list) or not brutos:
            raise DadosInvalidos("Informe ao menos um item a cobrar.", {"campo": "itens"})
        if len(brutos) > 20:
            raise DadosInvalidos("No máximo 20 itens por pagamento.", {"campo": "itens"})
        itens = []
        for n, item in enumerate(brutos, 1):
            if not isinstance(item, dict):
                raise DadosInvalidos(f"Item {n} inválido.", {"campo": "itens"})
            itens.append(ItemCobranca(
                texto_obrigatorio(item.get("descricao"), f"itens[{n}].descricao", 120),
                para_centavos(item.get("valor"), f"itens[{n}].valor"),
            ))
        try:
            forma = FormaPagamento(str(dados.get("forma") or "").upper())
        except ValueError:
            raise DadosInvalidos("Forma de pagamento inválida.", {"campo": "forma"})
        try:
            parcelas = int(dados.get("parcelas") or 1)
        except (TypeError, ValueError):
            raise DadosInvalidos("Número de parcelas inválido.", {"campo": "parcelas"})
        if forma != FormaPagamento.CARTAO_CREDITO and parcelas != 1:
            raise DadosInvalidos("Parcelamento só no cartão de crédito.", {"campo": "parcelas"})
        if not 1 <= parcelas <= 12:
            raise DadosInvalidos("Parcelas devem estar entre 1 e 12.", {"campo": "parcelas"})
        pagamento = cls(atendimento_id, tutor_id, tuple(itens), forma, parcelas, chave, usuario_id,
                        agora.replace(microsecond=0))
        if pagamento.total_centavos <= 0:
            raise DadosInvalidos("O total do pagamento deve ser maior que zero.", {"campo": "itens"})
        return pagamento

    def estornar(self, motivo: object, usuario_id: int | None, agora: datetime) -> Estorno:
        if self.estorno:
            raise Conflito("Este pagamento já foi estornado.")
        texto = texto_obrigatorio(motivo, "motivo", 250)
        if len(texto) < 5:
            raise DadosInvalidos("Explique o motivo do estorno.", {"campo": "motivo"})
        self.estorno = Estorno(texto, usuario_id, agora.replace(microsecond=0))
        return self.estorno
