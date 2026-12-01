"""Interface pública do módulo Cadastro: CadastroPort.

Consumida pela Agenda e pelo Clínico (dados de animal, tutor e veterinário) e,
somente para leitura, pelo Gerencial (ADR-017). Ninguém acessa as tabelas do
Cadastro diretamente (regra 1 do diagrama de pacotes).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from vetcare.compartilhado.excecoes import NaoEncontrado

from .aplicacao.servicos import AnimalService, TutorService, VeterinarioService


@dataclass(frozen=True)
class AnimalResumo:
    id: int
    nome: str
    especie: str
    tutor_id: int
    tutor_nome: str
    tutor_telefone: str
    tutor_email: str | None = None
    raca: str | None = None
    sexo: str | None = None
    data_nascimento: date | None = None
    tutor_cpf: str | None = None


@dataclass(frozen=True)
class VeterinarioResumo:
    id: int
    nome: str
    ativo: bool
    crmv: str | None = None
    especialidade: str | None = None


class CadastroPort:
    def __init__(
        self, tutores: TutorService, animais: AnimalService, veterinarios: VeterinarioService
    ) -> None:
        self._tutores = tutores
        self._animais = animais
        self._vets = veterinarios

    def animal(self, id: int) -> AnimalResumo | None:
        try:
            a = self._animais.obter(id)
            t = self._tutores.obter(a.tutor_id)
        except NaoEncontrado:
            return None
        return AnimalResumo(
            a.id, a.nome, a.especie.value, t.id, t.nome, t.telefone, t.email,
            a.raca, a.sexo.value, a.data_nascimento, t.cpf,
        )

    def veterinario(self, id: int) -> VeterinarioResumo | None:
        try:
            v = self._vets.obter(id)
        except NaoEncontrado:
            return None
        return VeterinarioResumo(v.id, v.nome, v.ativo, v.crmv, v.especialidade)

    def veterinario_do_usuario(self, usuario_id: int) -> VeterinarioResumo | None:
        """Qual veterinário corresponde à conta logada (ADR-019)."""
        v = self._vets.do_usuario(usuario_id)
        return VeterinarioResumo(v.id, v.nome, v.ativo, v.crmv, v.especialidade) if v else None

    # ------------------------------------------------ leitura para o Gerencial
    def animais_por_especie(self, ate: date | None = None, desde: date | None = None) -> dict[str, int]:
        para_iso = lambda d: datetime.combine(d, time(0)).isoformat()  # noqa: E731
        return self._animais.contagem_por_especie(
            para_iso(ate + timedelta(days=1)) if ate else None, para_iso(desde) if desde else None
        )
