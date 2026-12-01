"""Persistência da Cobrança. Pagamentos e estornos são somente de inserção
(gatilhos no banco); o status "estornado" vem da existência do estorno."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from vetcare.compartilhado.excecoes import Conflito
from vetcare.compartilhado.tipos import Pagina, Paginacao
from vetcare.infraestrutura.banco import BancoDeDados

from ..dominio.pagamento import Estorno, FormaPagamento, ItemCobranca, Pagamento

ESQUEMA = """
CREATE TABLE IF NOT EXISTS pagamentos (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    atendimento_id      INTEGER NOT NULL REFERENCES atendimentos(id) ON DELETE RESTRICT,
    tutor_id            INTEGER NOT NULL REFERENCES tutores(id) ON DELETE RESTRICT,
    itens               TEXT NOT NULL,
    valor_total_centavos INTEGER NOT NULL CHECK (valor_total_centavos > 0),
    forma               TEXT NOT NULL CHECK (forma IN ('DINHEIRO','PIX','CARTAO_DEBITO','CARTAO_CREDITO')),
    parcelas            INTEGER NOT NULL DEFAULT 1 CHECK (parcelas BETWEEN 1 AND 12),
    chave_idempotencia  TEXT NOT NULL UNIQUE,
    registrado_por      INTEGER,
    registrado_em       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_pagamentos_data ON pagamentos(registrado_em);
CREATE INDEX IF NOT EXISTS ix_pagamentos_atendimento ON pagamentos(atendimento_id);

CREATE TABLE IF NOT EXISTS estornos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    pagamento_id  INTEGER NOT NULL UNIQUE REFERENCES pagamentos(id) ON DELETE RESTRICT,
    motivo        TEXT NOT NULL,
    estornado_por INTEGER,
    estornado_em  TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS tg_pagamentos_imutavel BEFORE UPDATE ON pagamentos
BEGIN SELECT RAISE(ABORT, 'pagamento nao e editado: use estorno'); END;
CREATE TRIGGER IF NOT EXISTS tg_pagamentos_sem_delete BEFORE DELETE ON pagamentos
BEGIN SELECT RAISE(ABORT, 'pagamento nao e apagado: use estorno'); END;
CREATE TRIGGER IF NOT EXISTS tg_estornos_imutavel BEFORE UPDATE ON estornos
BEGIN SELECT RAISE(ABORT, 'estorno e imutavel'); END;
CREATE TRIGGER IF NOT EXISTS tg_estornos_sem_delete BEFORE DELETE ON estornos
BEGIN SELECT RAISE(ABORT, 'estorno e imutavel'); END;
"""

_SELECT = """SELECT p.*, e.motivo AS e_motivo, e.estornado_por AS e_por, e.estornado_em AS e_em
FROM pagamentos p LEFT JOIN estornos e ON e.pagamento_id = p.id"""


def _pagamento(l: sqlite3.Row) -> Pagamento:
    estorno = None
    if l["e_em"]:
        estorno = Estorno(l["e_motivo"], l["e_por"], datetime.fromisoformat(l["e_em"]))
    return Pagamento(
        id=l["id"], atendimento_id=l["atendimento_id"], tutor_id=l["tutor_id"],
        itens=tuple(ItemCobranca(i["descricao"], i["valor_centavos"]) for i in json.loads(l["itens"])),
        forma=FormaPagamento(l["forma"]), parcelas=l["parcelas"], chave_idempotencia=l["chave_idempotencia"],
        registrado_por=l["registrado_por"], registrado_em=datetime.fromisoformat(l["registrado_em"]),
        estorno=estorno,
    )


class RepositorioDePagamentosSQLite:
    def __init__(self, banco: BancoDeDados) -> None:
        self._banco = banco

    def criar(self, p: Pagamento) -> Pagamento:
        itens = json.dumps([{"descricao": i.descricao, "valor_centavos": i.valor_centavos} for i in p.itens],
                           ensure_ascii=False)
        try:
            with self._banco.transacao() as c:
                p.id = c.execute(
                    "INSERT INTO pagamentos (atendimento_id, tutor_id, itens, valor_total_centavos, forma, parcelas,"
                    " chave_idempotencia, registrado_por, registrado_em) VALUES (?,?,?,?,?,?,?,?,?)",
                    (p.atendimento_id, p.tutor_id, itens, p.total_centavos, p.forma.value, p.parcelas,
                     p.chave_idempotencia, p.registrado_por, p.registrado_em.isoformat()),
                ).lastrowid
        except sqlite3.IntegrityError as erro:
            if "chave_idempotencia" in str(erro):
                raise Conflito("Pagamento já registrado com esta chave.")
            raise
        return p

    def registrar_estorno(self, pagamento_id: int, estorno: Estorno) -> None:
        try:
            with self._banco.transacao() as c:
                c.execute("INSERT INTO estornos (pagamento_id, motivo, estornado_por, estornado_em) VALUES (?,?,?,?)",
                          (pagamento_id, estorno.motivo, estorno.estornado_por, estorno.estornado_em.isoformat()))
        except sqlite3.IntegrityError:
            raise Conflito("Este pagamento já foi estornado.")

    def _um(self, filtro: str, args: tuple) -> Pagamento | None:
        with self._banco.transacao() as c:
            l = c.execute(f"{_SELECT} WHERE {filtro}", args).fetchone()
        return _pagamento(l) if l else None

    def obter(self, id: int) -> Pagamento | None:
        return self._um("p.id=?", (id,))

    def por_chave(self, chave: str) -> Pagamento | None:
        return self._um("p.chave_idempotencia=?", (chave,))

    def valido_do_atendimento(self, atendimento_id: int) -> Pagamento | None:
        return self._um("p.atendimento_id=? AND e.id IS NULL", (atendimento_id,))

    def atendimentos_pagos(self, ids: list[int]) -> set[int]:
        if not ids:
            return set()
        marcas = ",".join("?" * len(ids))
        with self._banco.transacao() as c:
            linhas = c.execute(
                f"SELECT p.atendimento_id FROM pagamentos p LEFT JOIN estornos e ON e.pagamento_id=p.id"
                f" WHERE e.id IS NULL AND p.atendimento_id IN ({marcas})", ids).fetchall()
        return {l[0] for l in linhas}

    def listar(self, paginacao: Paginacao, inicio: datetime | None, fim: datetime | None) -> Pagina[Pagamento]:
        filtro, args = [], []
        if inicio:
            filtro.append("p.registrado_em>=?"); args.append(inicio.isoformat())
        if fim:
            filtro.append("p.registrado_em<?"); args.append(fim.isoformat())
        where = ("WHERE " + " AND ".join(filtro)) if filtro else ""
        with self._banco.transacao() as c:
            total = c.execute(f"SELECT COUNT(*) FROM pagamentos p {where}", args).fetchone()[0]
            linhas = c.execute(f"{_SELECT} {where} ORDER BY p.registrado_em DESC, p.id DESC LIMIT ? OFFSET ?",
                               [*args, paginacao.tamanho, paginacao.offset]).fetchall()
        return Pagina([_pagamento(l) for l in linhas], total, paginacao.pagina, paginacao.tamanho)

    def no_periodo(self, inicio: datetime, fim: datetime) -> list[Pagamento]:
        with self._banco.transacao() as c:
            linhas = c.execute(f"{_SELECT} WHERE p.registrado_em>=? AND p.registrado_em<? ORDER BY p.registrado_em",
                               (inicio.isoformat(), fim.isoformat())).fetchall()
        return [_pagamento(l) for l in linhas]
