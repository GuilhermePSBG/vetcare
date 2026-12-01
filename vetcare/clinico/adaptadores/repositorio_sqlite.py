"""Persistência do módulo Clínico (SQLite).

"Prontuário só com acréscimos" (ADR-004) garantido pelo próprio banco: gatilhos
impedem UPDATE e DELETE em atendimentos, nas versões e nas vacinas. Correções
entram como novas linhas em `atendimento_versoes`.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime

from vetcare.compartilhado.excecoes import Conflito
from vetcare.infraestrutura.banco import BancoDeDados

from ..dominio.atendimento import Atendimento, ConteudoClinico, VersaoAtendimento
from ..dominio.vacina import Vacina

ESQUEMA = """
CREATE TABLE IF NOT EXISTS atendimentos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    consulta_id     INTEGER NOT NULL UNIQUE REFERENCES consultas(id) ON DELETE RESTRICT,
    animal_id       INTEGER NOT NULL REFERENCES animais(id) ON DELETE RESTRICT,
    tutor_id        INTEGER NOT NULL REFERENCES tutores(id) ON DELETE RESTRICT,
    veterinario_id  INTEGER NOT NULL REFERENCES veterinarios(id) ON DELETE RESTRICT,
    realizado_em    TEXT NOT NULL,
    registrado_por  INTEGER
);
CREATE INDEX IF NOT EXISTS ix_atendimentos_animal ON atendimentos(animal_id, realizado_em);
CREATE INDEX IF NOT EXISTS ix_atendimentos_data ON atendimentos(realizado_em);

CREATE TABLE IF NOT EXISTS atendimento_versoes (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    atendimento_id   INTEGER NOT NULL REFERENCES atendimentos(id) ON DELETE RESTRICT,
    versao           INTEGER NOT NULL CHECK (versao >= 1),
    conteudo         TEXT NOT NULL,
    motivo_correcao  TEXT,
    registrado_por   INTEGER,
    registrado_em    TEXT NOT NULL,
    UNIQUE (atendimento_id, versao),
    CHECK (versao = 1 OR motivo_correcao IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS vacinas (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    animal_id       INTEGER NOT NULL REFERENCES animais(id) ON DELETE RESTRICT,
    tipo            TEXT NOT NULL,
    lote            TEXT,
    data_aplicacao  TEXT NOT NULL,
    proxima_dose    TEXT,
    veterinario_id  INTEGER NOT NULL REFERENCES veterinarios(id) ON DELETE RESTRICT,
    atendimento_id  INTEGER REFERENCES atendimentos(id),
    observacoes     TEXT,
    registrado_por  INTEGER,
    registrado_em   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_vacinas_animal ON vacinas(animal_id, data_aplicacao);
CREATE INDEX IF NOT EXISTS ix_vacinas_proxima ON vacinas(proxima_dose);

CREATE TRIGGER IF NOT EXISTS tg_atendimentos_imutavel BEFORE UPDATE ON atendimentos
BEGIN SELECT RAISE(ABORT, 'prontuario e somente de acrescimo'); END;
CREATE TRIGGER IF NOT EXISTS tg_atendimentos_sem_delete BEFORE DELETE ON atendimentos
BEGIN SELECT RAISE(ABORT, 'prontuario e somente de acrescimo'); END;
CREATE TRIGGER IF NOT EXISTS tg_versoes_imutavel BEFORE UPDATE ON atendimento_versoes
BEGIN SELECT RAISE(ABORT, 'prontuario e somente de acrescimo'); END;
CREATE TRIGGER IF NOT EXISTS tg_versoes_sem_delete BEFORE DELETE ON atendimento_versoes
BEGIN SELECT RAISE(ABORT, 'prontuario e somente de acrescimo'); END;
CREATE TRIGGER IF NOT EXISTS tg_vacinas_imutavel BEFORE UPDATE ON vacinas
BEGIN SELECT RAISE(ABORT, 'registro de vacina e imutavel'); END;
CREATE TRIGGER IF NOT EXISTS tg_vacinas_sem_delete BEFORE DELETE ON vacinas
BEGIN SELECT RAISE(ABORT, 'registro de vacina e imutavel'); END;
"""


def _versao(l: sqlite3.Row) -> VersaoAtendimento:
    return VersaoAtendimento(
        versao=l["versao"], conteudo=ConteudoClinico.de_dict(json.loads(l["conteudo"])),
        registrado_por=l["registrado_por"], registrado_em=datetime.fromisoformat(l["registrado_em"]),
        motivo_correcao=l["motivo_correcao"],
    )


class RepositorioDeAtendimentosSQLite:
    def __init__(self, banco: BancoDeDados) -> None:
        self._banco = banco

    def criar(self, a: Atendimento) -> Atendimento:
        try:
            with self._banco.transacao() as c:
                a.id = c.execute(
                    "INSERT INTO atendimentos (consulta_id, animal_id, tutor_id, veterinario_id, realizado_em,"
                    " registrado_por) VALUES (?,?,?,?,?,?)",
                    (a.consulta_id, a.animal_id, a.tutor_id, a.veterinario_id, a.realizado_em.isoformat(),
                     a.registrado_por),
                ).lastrowid
                for v in a.versoes:
                    self._inserir_versao(c, a.id, v)
        except sqlite3.IntegrityError as erro:
            if "UNIQUE" in str(erro):
                raise Conflito("Esta consulta já tem atendimento registrado.")
            raise
        return a

    @staticmethod
    def _inserir_versao(c, atendimento_id: int, v: VersaoAtendimento) -> None:
        c.execute(
            "INSERT INTO atendimento_versoes (atendimento_id, versao, conteudo, motivo_correcao,"
            " registrado_por, registrado_em) VALUES (?,?,?,?,?,?)",
            (atendimento_id, v.versao, json.dumps(v.conteudo.para_dict(), ensure_ascii=False),
             v.motivo_correcao, v.registrado_por, v.registrado_em.isoformat()),
        )

    def acrescentar_versao(self, atendimento_id: int, versao: VersaoAtendimento) -> None:
        try:
            with self._banco.transacao() as c:
                self._inserir_versao(c, atendimento_id, versao)
        except sqlite3.IntegrityError:
            raise Conflito("O atendimento foi corrigido por outra pessoa. Recarregue e tente de novo.")

    def _carregar(self, c, linhas) -> list[Atendimento]:
        if not linhas:
            return []
        ids = [l["id"] for l in linhas]
        marcas = ",".join("?" * len(ids))
        versoes: dict[int, list[VersaoAtendimento]] = {i: [] for i in ids}
        for v in c.execute(
            f"SELECT * FROM atendimento_versoes WHERE atendimento_id IN ({marcas}) ORDER BY versao", ids
        ):
            versoes[v["atendimento_id"]].append(_versao(v))
        return [
            Atendimento(
                id=l["id"], consulta_id=l["consulta_id"], animal_id=l["animal_id"], tutor_id=l["tutor_id"],
                veterinario_id=l["veterinario_id"], realizado_em=datetime.fromisoformat(l["realizado_em"]),
                registrado_por=l["registrado_por"], versoes=versoes[l["id"]],
            )
            for l in linhas
        ]

    def obter(self, id: int) -> Atendimento | None:
        with self._banco.transacao() as c:
            r = self._carregar(c, c.execute("SELECT * FROM atendimentos WHERE id=?", (id,)).fetchall())
        return r[0] if r else None

    def do_animal(self, animal_id: int) -> list[Atendimento]:
        with self._banco.transacao() as c:
            return self._carregar(c, c.execute(
                "SELECT * FROM atendimentos WHERE animal_id=? ORDER BY realizado_em DESC", (animal_id,)
            ).fetchall())

    def no_periodo(self, inicio: datetime, fim: datetime) -> list[Atendimento]:
        with self._banco.transacao() as c:
            return self._carregar(c, c.execute(
                "SELECT * FROM atendimentos WHERE realizado_em>=? AND realizado_em<? ORDER BY realizado_em",
                (inicio.isoformat(), fim.isoformat()),
            ).fetchall())


def _vacina(l: sqlite3.Row) -> Vacina:
    return Vacina(
        id=l["id"], animal_id=l["animal_id"], tipo=l["tipo"], lote=l["lote"],
        data_aplicacao=date.fromisoformat(l["data_aplicacao"]),
        proxima_dose=date.fromisoformat(l["proxima_dose"]) if l["proxima_dose"] else None,
        veterinario_id=l["veterinario_id"], atendimento_id=l["atendimento_id"], observacoes=l["observacoes"],
        registrado_por=l["registrado_por"], registrado_em=datetime.fromisoformat(l["registrado_em"]),
    )


class RepositorioDeVacinasSQLite:
    def __init__(self, banco: BancoDeDados) -> None:
        self._banco = banco

    def criar(self, v: Vacina) -> Vacina:
        with self._banco.transacao() as c:
            v.id = c.execute(
                "INSERT INTO vacinas (animal_id, tipo, lote, data_aplicacao, proxima_dose, veterinario_id,"
                " atendimento_id, observacoes, registrado_por, registrado_em) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (v.animal_id, v.tipo, v.lote, v.data_aplicacao.isoformat(),
                 v.proxima_dose.isoformat() if v.proxima_dose else None, v.veterinario_id, v.atendimento_id,
                 v.observacoes, v.registrado_por, v.registrado_em.isoformat()),
            ).lastrowid
        return v

    def _buscar(self, filtro: str, args: tuple, ordem: str) -> list[Vacina]:
        with self._banco.transacao() as c:
            return [_vacina(l) for l in c.execute(f"SELECT * FROM vacinas WHERE {filtro} ORDER BY {ordem}", args)]

    def do_animal(self, animal_id: int) -> list[Vacina]:
        return self._buscar("animal_id=?", (animal_id,), "data_aplicacao DESC, id DESC")

    def previstas_entre(self, inicio: date, fim: date) -> list[Vacina]:
        return self._buscar("proxima_dose>=? AND proxima_dose<=?", (inicio.isoformat(), fim.isoformat()),
                            "proxima_dose")

    def aplicadas_entre(self, inicio: date, fim: date) -> list[Vacina]:
        return self._buscar("data_aplicacao>=? AND data_aplicacao<=?", (inicio.isoformat(), fim.isoformat()),
                            "data_aplicacao")
