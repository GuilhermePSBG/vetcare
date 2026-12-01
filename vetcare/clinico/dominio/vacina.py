"""Imunização (REQ 12): registro de vacinas e cálculo da data da próxima dose."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from vetcare.compartilhado.excecoes import DadosInvalidos
from vetcare.compartilhado.tipos import texto_obrigatorio, texto_opcional, validar_data


@dataclass(frozen=True)
class TipoDeVacina:
    nome: str
    especies: frozenset[str]  # vazio = qualquer espécie
    intervalo_dias: int | None  # None = o veterinário informa a próxima dose


# Intervalos de reforço usuais (anual). O veterinário pode informar outra data.
CATALOGO: tuple[TipoDeVacina, ...] = (
    TipoDeVacina("V8 (polivalente canina)", frozenset({"CANINA"}), 365),
    TipoDeVacina("V10 (polivalente canina)", frozenset({"CANINA"}), 365),
    TipoDeVacina("Antirrábica", frozenset({"CANINA", "FELINA"}), 365),
    TipoDeVacina("Gripe canina (tosse dos canis)", frozenset({"CANINA"}), 365),
    TipoDeVacina("Giárdia", frozenset({"CANINA"}), 365),
    TipoDeVacina("V4 (polivalente felina)", frozenset({"FELINA"}), 365),
    TipoDeVacina("V5 (polivalente felina)", frozenset({"FELINA"}), 365),
    TipoDeVacina("FeLV (leucemia felina)", frozenset({"FELINA"}), 365),
    TipoDeVacina("Outra", frozenset(), None),
)
_POR_NOME = {t.nome: t for t in CATALOGO}


@dataclass
class Vacina:
    animal_id: int
    tipo: str
    data_aplicacao: date
    proxima_dose: date | None
    veterinario_id: int
    registrado_por: int | None
    lote: str | None = None
    observacoes: str | None = None
    atendimento_id: int | None = None
    id: int | None = None
    registrado_em: datetime = field(default_factory=lambda: datetime.now().replace(microsecond=0))

    @classmethod
    def nova(cls, dados: dict, animal_id: int, especie: str, veterinario_id: int,
             usuario_id: int | None, hoje: date) -> "Vacina":
        nome = texto_obrigatorio(dados.get("tipo"), "tipo", 80)
        tipo = _POR_NOME.get(nome)
        if tipo is None:
            raise DadosInvalidos("Tipo de vacina inválido.", {"campo": "tipo"})
        if tipo.especies and especie not in tipo.especies:
            raise DadosInvalidos(f"A vacina {tipo.nome} não se aplica a esta espécie.", {"campo": "tipo"})
        aplicacao = validar_data(dados.get("data_aplicacao") or hoje.isoformat(), "data_aplicacao")
        if aplicacao > hoje:
            raise DadosInvalidos("A data de aplicação não pode estar no futuro.", {"campo": "data_aplicacao"})
        proxima = calcular_proxima_dose(tipo, aplicacao, dados.get("proxima_dose"))
        descricao = texto_opcional(dados.get("descricao"), "descricao", 80)
        if tipo.nome == "Outra" and not descricao:
            raise DadosInvalidos("Informe qual é a vacina.", {"campo": "descricao"})
        return cls(
            animal_id=animal_id,
            tipo=f"Outra: {descricao}" if tipo.nome == "Outra" else tipo.nome,
            data_aplicacao=aplicacao,
            proxima_dose=proxima,
            veterinario_id=veterinario_id,
            registrado_por=usuario_id,
            lote=texto_opcional(dados.get("lote"), "lote", 40),
            observacoes=texto_opcional(dados.get("observacoes"), "observacoes", 300),
            atendimento_id=int(dados["atendimento_id"]) if dados.get("atendimento_id") else None,
        )


def calcular_proxima_dose(tipo: TipoDeVacina, aplicacao: date, informada: object) -> date:
    """Usa a data informada pelo veterinário ou, se não houver, o intervalo do catálogo."""
    if informada not in (None, ""):
        proxima = validar_data(informada, "proxima_dose")
    elif tipo.intervalo_dias is not None:
        proxima = aplicacao + timedelta(days=tipo.intervalo_dias)
    else:
        raise DadosInvalidos("Informe a data prevista da próxima dose.", {"campo": "proxima_dose"})
    if proxima <= aplicacao:
        raise DadosInvalidos("A próxima dose deve ser depois da aplicação.", {"campo": "proxima_dose"})
    if proxima > aplicacao + timedelta(days=3 * 365):
        raise DadosInvalidos("A próxima dose deve estar em até 3 anos.", {"campo": "proxima_dose"})
    return proxima
