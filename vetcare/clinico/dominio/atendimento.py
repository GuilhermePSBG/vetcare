"""Atendimento (REQ 10), prontuário versionado (REQ 11) e prescrição (REQ 13).

Regras (ADR-004 da Etapa 1, "prontuário só com acréscimos"):
- Um atendimento pertence a uma única consulta e nunca é apagado.
- O conteúdo clínico fica em versões. Corrigir cria a versão N+1 com o motivo
  da correção; as versões anteriores continuam guardadas e legíveis.
- A prescrição faz parte da versão: corrigir uma receita também gera nova versão.
- Só o veterinário responsável pelo atendimento pode corrigi-lo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from vetcare.compartilhado.excecoes import AcessoNegado, DadosInvalidos
from vetcare.compartilhado.tipos import texto_obrigatorio, texto_opcional


def _numero_opcional(valor: object, campo: str, minimo: float, maximo: float) -> float | None:
    if valor in (None, ""):
        return None
    try:
        numero = round(float(str(valor).replace(",", ".")), 2)
    except ValueError:
        raise DadosInvalidos(f"O campo '{campo}' deve ser numérico.", {"campo": campo})
    if not minimo <= numero <= maximo:
        raise DadosInvalidos(f"O campo '{campo}' deve estar entre {minimo:g} e {maximo:g}.", {"campo": campo})
    return numero


@dataclass(frozen=True)
class ItemPrescricao:
    medicamento: str
    dosagem: str
    frequencia: str
    duracao: str
    via: str | None = None

    @classmethod
    def de_dados(cls, dados: object, indice: int) -> "ItemPrescricao":
        if not isinstance(dados, dict):
            raise DadosInvalidos(f"Item {indice} da prescrição inválido.", {"campo": "prescricao"})
        campo = lambda nome: f"prescricao[{indice}].{nome}"  # noqa: E731
        return cls(
            medicamento=texto_obrigatorio(dados.get("medicamento"), campo("medicamento"), 120),
            dosagem=texto_obrigatorio(dados.get("dosagem"), campo("dosagem"), 80),
            frequencia=texto_obrigatorio(dados.get("frequencia"), campo("frequencia"), 80),
            duracao=texto_obrigatorio(dados.get("duracao"), campo("duracao"), 80),
            via=texto_opcional(dados.get("via"), campo("via"), 40),
        )

    def para_dict(self) -> dict:
        return {"medicamento": self.medicamento, "dosagem": self.dosagem, "frequencia": self.frequencia,
                "duracao": self.duracao, "via": self.via}


@dataclass(frozen=True)
class ConteudoClinico:
    """O que o veterinário registra em cada versão do atendimento."""

    diagnostico: str
    anamnese: str | None = None
    peso_kg: float | None = None
    temperatura_c: float | None = None
    procedimentos: tuple[str, ...] = ()
    observacoes: str | None = None
    prescricao: tuple[ItemPrescricao, ...] = ()
    orientacoes: str | None = None

    @classmethod
    def de_dados(cls, dados: dict) -> "ConteudoClinico":
        procedimentos = dados.get("procedimentos") or []
        if isinstance(procedimentos, str):
            procedimentos = [p for p in procedimentos.splitlines()]
        if not isinstance(procedimentos, list):
            raise DadosInvalidos("Procedimentos devem ser uma lista.", {"campo": "procedimentos"})
        procs = tuple(texto_obrigatorio(p, "procedimentos", 120) for p in procedimentos if str(p).strip())
        if len(procs) > 20:
            raise DadosInvalidos("Informe no máximo 20 procedimentos.", {"campo": "procedimentos"})
        itens = dados.get("prescricao") or []
        if not isinstance(itens, list) or len(itens) > 20:
            raise DadosInvalidos("A prescrição deve ser uma lista de até 20 itens.", {"campo": "prescricao"})
        return cls(
            diagnostico=texto_obrigatorio(dados.get("diagnostico"), "diagnostico", 500),
            anamnese=texto_opcional(dados.get("anamnese"), "anamnese", 2000),
            peso_kg=_numero_opcional(dados.get("peso_kg"), "peso_kg", 0.01, 200),
            temperatura_c=_numero_opcional(dados.get("temperatura_c"), "temperatura_c", 30, 45),
            procedimentos=procs,
            observacoes=texto_opcional(dados.get("observacoes"), "observacoes", 2000),
            prescricao=tuple(ItemPrescricao.de_dados(i, n + 1) for n, i in enumerate(itens)),
            orientacoes=texto_opcional(dados.get("orientacoes"), "orientacoes", 1000),
        )

    def para_dict(self) -> dict:
        return {
            "diagnostico": self.diagnostico, "anamnese": self.anamnese, "peso_kg": self.peso_kg,
            "temperatura_c": self.temperatura_c, "procedimentos": list(self.procedimentos),
            "observacoes": self.observacoes, "prescricao": [i.para_dict() for i in self.prescricao],
            "orientacoes": self.orientacoes,
        }

    @classmethod
    def de_dict(cls, d: dict) -> "ConteudoClinico":
        return cls(
            diagnostico=d["diagnostico"], anamnese=d.get("anamnese"), peso_kg=d.get("peso_kg"),
            temperatura_c=d.get("temperatura_c"), procedimentos=tuple(d.get("procedimentos") or ()),
            observacoes=d.get("observacoes"),
            prescricao=tuple(ItemPrescricao(**i) for i in d.get("prescricao") or ()),
            orientacoes=d.get("orientacoes"),
        )


@dataclass(frozen=True)
class VersaoAtendimento:
    versao: int
    conteudo: ConteudoClinico
    registrado_por: int | None
    registrado_em: datetime
    motivo_correcao: str | None = None


@dataclass
class Atendimento:
    consulta_id: int
    animal_id: int
    tutor_id: int
    veterinario_id: int
    realizado_em: datetime
    registrado_por: int | None
    versoes: list[VersaoAtendimento] = field(default_factory=list)
    id: int | None = None

    @property
    def atual(self) -> VersaoAtendimento:
        return self.versoes[-1]

    def nova_versao(
        self, conteudo: ConteudoClinico, veterinario_id: int, usuario_id: int | None,
        motivo: object, agora: datetime,
    ) -> VersaoAtendimento:
        if veterinario_id != self.veterinario_id:
            raise AcessoNegado("Só o veterinário responsável pode corrigir este atendimento.")
        motivo_txt = texto_obrigatorio(motivo, "motivo_correcao", 250)
        if len(motivo_txt) < 5:
            raise DadosInvalidos("Explique o motivo da correção.", {"campo": "motivo_correcao"})
        versao = VersaoAtendimento(self.atual.versao + 1, conteudo, usuario_id, agora.replace(microsecond=0), motivo_txt)
        self.versoes.append(versao)
        return versao
