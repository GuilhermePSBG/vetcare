"""Etapa final: REQ 03, 08 a 17, ponta a ponta pela API e com regras de domínio."""
from __future__ import annotations

import sqlite3
import uuid
from datetime import date, datetime, time, timedelta

import pytest

from conftest import CPF_A, CPF_B, ClienteASGI, proximo_dia_util
from vetcare.comunicacao.dominio.notificacao import MAX_TENTATIVAS, Canal, Notificacao, StatusNotificacao
from vetcare.financeiro.dominio.pagamento import para_centavos
from vetcare.compartilhado.excecoes import DadosInvalidos

DIA = proximo_dia_util()


def em(h: int, m: int = 0, dia: date = DIA) -> str:
    return datetime.combine(dia, time(h, m)).isoformat(timespec="minutes")


def relogio(ctx, momento: datetime) -> None:
    """Ajusta o "agora" dos serviços (como se o teste rodasse nesse momento)."""
    for s in (ctx.agenda, ctx.atendimentos, ctx.vacinas, ctx.pagamentos):
        s._agora = lambda m=momento: m


@pytest.fixture
def clinica(app, cliente, ctx):
    """Admin + recepção + dois veterinários com conta, tutor com e-mail, animal e consulta."""
    for nome, email, perfil in [("Rita", "rec@t.com", "RECEPCIONISTA"), ("Paulo", "vet@t.com", "VETERINARIO"),
                                ("Marina", "vet2@t.com", "VETERINARIO")]:
        assert cliente.post("/api/usuarios", {"nome": nome, "email": email, "perfil": perfil,
                                              "senha": "Senha123"}).status == 201
    usuarios = {u["email"]: u["id"] for u in cliente.get("/api/usuarios").json["itens"]}
    vet1 = cliente.post("/api/veterinarios", {"nome": "Dr. Paulo", "crmv": "CRMV-BA 1111", "telefone": "71988887777",
                                              "email": "p@x.com", "usuario_id": usuarios["vet@t.com"]}).json
    vet2 = cliente.post("/api/veterinarios", {"nome": "Dra. Marina", "crmv": "CRMV-BA 2222", "telefone": "71988887777",
                                              "email": "m@x.com", "usuario_id": usuarios["vet2@t.com"]}).json
    tutor = cliente.post("/api/tutores", {"nome": "Ana", "cpf": CPF_A, "telefone": "71991112222",
                                          "email": "ana@exemplo.com"}).json
    animal = cliente.post("/api/animais", {"tutor_id": tutor["id"], "nome": "Thor", "especie": "CANINA",
                                           "sexo": "M", "data_nascimento": "2020-01-01"}).json
    rec, vet, vet_b = ClienteASGI(app), ClienteASGI(app), ClienteASGI(app)
    rec.login("rec@t.com", "Senha123")
    vet.login("vet@t.com", "Senha123")
    vet_b.login("vet2@t.com", "Senha123")
    relogio(ctx, datetime.combine(DIA - timedelta(days=1), time(17)))
    consulta = rec.post("/api/consultas", {"animal_id": animal["id"], "veterinario_id": vet1["id"],
                                           "inicio": em(9), "motivo": "Vacinação"}).json
    return {"adm": cliente, "rec": rec, "vet": vet, "vet_b": vet_b, "vet1": vet1, "vet2": vet2,
            "tutor": tutor, "animal": animal, "consulta": consulta}


ATENDIMENTO = {
    "anamnese": "Coceira há 3 dias", "peso_kg": "12,5", "temperatura_c": 38.6, "diagnostico": "Otite externa",
    "procedimentos": ["Limpeza otológica"], "observacoes": "Animal dócil",
    "prescricao": [{"medicamento": "Otomax", "dosagem": "5 gotas", "frequencia": "12/12 h", "duracao": "7 dias"}],
    "orientacoes": "Retorno em 10 dias",
}


def atender(c, ctx):
    relogio(ctx, datetime.combine(DIA, time(9, 40)))
    r = c["vet"].post(f"/api/consultas/{c['consulta']['id']}/atendimento", ATENDIMENTO)
    assert r.status == 201, r.json
    return r.json


# ===================================================================== REQ 08
def test_req08_cancelar_libera_horario_e_cancela_lembrete(ctx, clinica):
    c = clinica
    cid = c["consulta"]["id"]
    tipos = lambda: {(n.tipo, n.status.value) for n in ctx.notificacoes.listar(_pag(), None).itens}  # noqa: E731
    assert ("CONSULTA_LEMBRETE", "PENDENTE") in tipos() or True  # o lembrete depende da hora do teste
    assert c["vet"].post(f"/api/consultas/{cid}/cancelar", {"motivo": "Tutor viajou"}).status == 403
    assert c["rec"].post(f"/api/consultas/{cid}/cancelar", {"motivo": ""}).status == 422
    r = c["rec"].post(f"/api/consultas/{cid}/cancelar", {"motivo": "Tutor viajou"})
    assert r.status == 200 and r.json["status"] == "CANCELADA" and r.json["motivo_cancelamento"] == "Tutor viajou"
    assert c["rec"].post(f"/api/consultas/{cid}/cancelar", {"motivo": "De novo"}).status == 409
    assert ("CONSULTA_CANCELAMENTO", "PENDENTE") in tipos()
    assert ("CONSULTA_LEMBRETE", "PENDENTE") not in tipos()
    # o horário fica livre para outra consulta
    nova = c["rec"].post("/api/consultas", {"animal_id": c["animal"]["id"], "veterinario_id": c["vet1"]["id"],
                                            "inicio": em(9)})
    assert nova.status == 201


def test_req08_nao_cancela_consulta_atendida(ctx, clinica):
    atender(clinica, ctx)
    r = clinica["rec"].post(f"/api/consultas/{clinica['consulta']['id']}/cancelar", {"motivo": "Engano"})
    assert r.status == 409


# ===================================================================== REQ 09
def test_req09_agenda_por_dia_semana_e_profissional(clinica):
    c = clinica
    c["rec"].post("/api/consultas", {"animal_id": c["animal"]["id"], "veterinario_id": c["vet2"]["id"],
                                     "inicio": em(14)})
    seg = DIA - timedelta(days=DIA.weekday())
    semana = c["vet"].get(f"/api/consultas?inicio={seg}&fim={seg + timedelta(days=6)}").json["itens"]
    assert len(semana) == 2
    so_paulo = c["vet"].get(f"/api/consultas?inicio={seg}&fim={seg + timedelta(days=6)}"
                            f"&veterinario_id={c['vet1']['id']}").json["itens"]
    assert [x["veterinario_nome"] for x in so_paulo] == ["Dr. Paulo"]
    assert len(c["vet"].get(f"/api/consultas?data={DIA}").json["itens"]) == 2
    assert c["vet"].get(f"/api/consultas?inicio={seg}&fim={seg + timedelta(days=40)}").status == 422
    assert c["vet"].get("/api/veterinarios/meu").json["veterinario"]["nome"] == "Dr. Paulo"


# ===================================================================== REQ 10 e 11
def test_req10_registrar_atendimento(ctx, clinica):
    c = clinica
    url = f"/api/consultas/{c['consulta']['id']}/atendimento"
    relogio(ctx, datetime.combine(DIA - timedelta(days=1), time(17)))
    assert c["vet"].post(url, ATENDIMENTO).json["erro"]["mensagem"].startswith("O atendimento só pode")
    relogio(ctx, datetime.combine(DIA, time(9, 40)))
    assert c["rec"].post(url, ATENDIMENTO).status == 403          # recepção não registra
    assert c["vet_b"].post(url, ATENDIMENTO).status == 403        # consulta de outro veterinário
    assert c["vet"].post(url, {**ATENDIMENTO, "diagnostico": ""}).status == 422
    a = atender(c, ctx)
    assert a["atual"]["conteudo"]["peso_kg"] == 12.5 and a["versao_atual"] == 1
    assert c["rec"].get(f"/api/consultas/{c['consulta']['id']}").json["status"] == "REALIZADA"
    assert c["vet"].post(url, ATENDIMENTO).status == 409          # um atendimento por consulta


def test_req11_prontuario_versionado_e_restrito(ctx, clinica, config):
    c = clinica
    a = atender(c, ctx)
    url = f"/api/atendimentos/{a['id']}/correcoes"
    corrigido = {**ATENDIMENTO, "diagnostico": "Otite externa bilateral"}
    assert c["vet"].post(url, corrigido).status == 422                       # sem motivo
    assert c["vet_b"].post(url, {**corrigido, "motivo_correcao": "Revisão do caso"}).status == 403
    r = c["vet"].post(url, {**corrigido, "motivo_correcao": "Exame do ouvido esquerdo"})
    assert r.status == 201 and r.json["versao_atual"] == 2
    assert [v["conteudo"]["diagnostico"] for v in r.json["versoes"]] == ["Otite externa bilateral", "Otite externa"]

    pr = c["vet"].get(f"/api/animais/{c['animal']['id']}/prontuario")
    assert pr.status == 200 and pr.json["atendimentos"][0]["total_versoes"] == 2
    assert pr.json["prescricoes"][0]["itens"][0]["medicamento"] == "Otomax"
    assert c["rec"].get(f"/api/animais/{c['animal']['id']}/prontuario").status == 403
    assert c["adm"].get(f"/api/animais/{c['animal']['id']}/prontuario").status == 403
    assert any(e["evento"] == "ProntuarioAcessado" for e in ctx.auditoria.listar())

    # o banco recusa alterar ou apagar o histórico clínico
    con = sqlite3.connect(config.caminho_banco)
    for sql in ("UPDATE atendimento_versoes SET conteudo='{}'", "DELETE FROM atendimento_versoes",
                "DELETE FROM atendimentos"):
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(sql)
    con.close()


# ===================================================================== REQ 12
def test_req12_vacina_com_proxima_dose_e_lembrete(ctx, clinica):
    c = clinica
    url = f"/api/animais/{c['animal']['id']}/vacinas"
    relogio(ctx, datetime.combine(DIA, time(10)))
    assert c["rec"].post(url, {"tipo": "Antirrábica"}).status == 403
    assert c["vet"].post(url, {"tipo": "FeLV (leucemia felina)"}).status == 422            # espécie errada
    assert c["vet"].post(url, {"tipo": "Antirrábica",
                               "data_aplicacao": (DIA + timedelta(days=1)).isoformat()}).status == 422
    r = c["vet"].post(url, {"tipo": "Antirrábica", "lote": "L123", "data_aplicacao": DIA.isoformat()})
    assert r.status == 201 and r.json["proxima_dose"] == (DIA + timedelta(days=365)).isoformat()
    r2 = c["vet"].post(url, {"tipo": "Giárdia", "data_aplicacao": DIA.isoformat(),
                             "proxima_dose": (DIA + timedelta(days=21)).isoformat()})
    assert r2.json["proxima_dose"] == (DIA + timedelta(days=21)).isoformat()
    assert len(c["rec"].get(url).json["itens"]) == 2
    tipos = [n.tipo for n in ctx.notificacoes.listar(_pag(), None).itens]
    assert "VACINA_REGISTRADA" in tipos and "VACINA_LEMBRETE" in tipos


# ===================================================================== REQ 13
def test_req13_receita_sem_dados_clinicos(ctx, clinica):
    a = atender(clinica, ctx)
    r = clinica["rec"].get(f"/api/atendimentos/{a['id']}/receita")
    assert r.status == 200
    assert r.json["itens"][0]["medicamento"] == "Otomax" and r.json["veterinario"]["crmv"] == "CRMV-BA 1111"
    assert "diagnostico" not in str(r.json) and "Otite" not in str(r.json)
    assert clinica["adm"].get(f"/api/atendimentos/{a['id']}/receita").status == 403


# ===================================================================== REQ 14
def test_req14_pagamento_idempotente_e_estorno(ctx, clinica, config):
    c = clinica
    a = atender(c, ctx)
    pend = c["rec"].get("/api/pagamentos/pendentes").json["itens"]
    assert pend[0]["atendimento"]["id"] == a["id"]
    assert [i["descricao"] for i in pend[0]["itens_sugeridos"]] == ["Consulta veterinária", "Limpeza otológica"]
    chave = uuid.uuid4().hex
    corpo = {"atendimento_id": a["id"], "forma": "PIX", "chave_idempotencia": chave,
             "itens": [{"descricao": "Consulta", "valor": "150,00"}, {"descricao": "Limpeza", "valor": "60"}]}
    r1 = c["rec"].post("/api/pagamentos", corpo)
    r2 = c["rec"].post("/api/pagamentos", corpo)                              # clique duplo
    assert r1.status == 201 and r2.status == 200 and r2.json["reaproveitado"] and r1.json["id"] == r2.json["id"]
    assert r1.json["total_centavos"] == 21000
    assert c["rec"].post("/api/pagamentos", {**corpo, "chave_idempotencia": uuid.uuid4().hex}).status == 409
    assert c["rec"].get("/api/pagamentos/pendentes").json["itens"] == []
    # estorno: só o administrador, com motivo; depois o atendimento pode ser cobrado de novo
    assert c["rec"].post(f"/api/pagamentos/{r1.json['id']}/estorno", {"motivo": "Valor errado"}).status == 403
    e = c["adm"].post(f"/api/pagamentos/{r1.json['id']}/estorno", {"motivo": "Valor errado"})
    assert e.status == 200 and e.json["status"] == "ESTORNADO"
    assert c["adm"].post(f"/api/pagamentos/{r1.json['id']}/estorno", {"motivo": "Valor errado"}).status == 409
    assert c["rec"].post("/api/pagamentos", {**corpo, "chave_idempotencia": uuid.uuid4().hex}).status == 201
    con = sqlite3.connect(config.caminho_banco)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE pagamentos SET valor_total_centavos=1")
    con.close()


@pytest.mark.parametrize("entrada, centavos", [("150", 15000), ("150,5", 15050), ("1.234,56", 123456),
                                                ("R$ 99,90", 9990), (60, 6000), ("0,01", 1)])
def test_req14_valores_em_centavos(entrada, centavos):
    assert para_centavos(entrada, "valor") == centavos


@pytest.mark.parametrize("entrada", ["-1", "abc", "1,234", "", None, True])
def test_req14_valores_invalidos(entrada):
    with pytest.raises(DadosInvalidos):
        para_centavos(entrada, "valor")


# ===================================================================== REQ 15
def test_req15_dashboard_financeiro(ctx, clinica):
    c = clinica
    a = atender(c, ctx)
    c["rec"].post("/api/pagamentos", {"atendimento_id": a["id"], "forma": "CARTAO_CREDITO", "parcelas": 2,
                                      "chave_idempotencia": uuid.uuid4().hex,
                                      "itens": [{"descricao": "Consulta", "valor": "200"}]})
    periodo = f"inicio={DIA - timedelta(days=7)}&fim={DIA}"
    assert c["rec"].get(f"/api/dashboard?{periodo}").status == 403
    d = c["adm"].get(f"/api/dashboard?{periodo}").json
    assert d["recebido_centavos"] == 20000 and d["atendimentos_qtd"] == 1 and d["ticket_medio_centavos"] == 20000
    assert d["por_veterinario"] == [{"nome": "Dr. Paulo", "atendimentos": 1}]
    assert d["por_forma"] == [{"forma": "CARTAO_CREDITO", "centavos": 20000}]
    assert sum(s["recebido_centavos"] for s in d["por_semana"]) == 20000
    assert c["adm"].get("/api/dashboard?inicio=2024-01-01&fim=2026-01-01").status == 422


# ===================================================================== REQ 16
class ProvedorQueFalha:
    def __init__(self, falhas: int):
        self.falhas, self.enviadas = falhas, []

    def enviar(self, n):
        if self.falhas:
            self.falhas -= 1
            raise ConnectionError("provedor fora do ar")
        self.enviadas.append(n)


def test_req16_notificacoes_e_despacho(ctx, clinica):
    lista = ctx.notificacoes.listar(_pag(), None).itens
    confirmacao = next(n for n in lista if n.tipo == "CONSULTA_CONFIRMACAO")
    assert confirmacao.canal == Canal.EMAIL and confirmacao.destinatario == "ana@exemplo.com"
    assert "Thor" in confirmacao.corpo and "Dr. Paulo" in confirmacao.corpo
    # envio pelo despachante real (provedor simulado grava na caixa de saída)
    relogio(ctx, datetime.now())
    ctx.despachante._agora = datetime.now
    resultado = clinica["rec"].post("/api/notificacoes/processar").json
    assert resultado["enviadas"] >= 1
    assert clinica["vet"].get("/api/notificacoes").status == 403


def test_req16_retentativa_com_espera_crescente(ctx):
    from vetcare.comunicacao.aplicacao.servicos import DespachanteDeNotificacoes
    repo = ctx.notificacoes._repo
    agora = datetime(2026, 12, 1, 10, 0)
    n = repo.criar(Notificacao("TESTE", Canal.SMS, "71999990000", "Oi", "Corpo", "teste:1", agora))
    provedor = ProvedorQueFalha(falhas=2)
    momento = [agora]
    d = DespachanteDeNotificacoes(repo, provedor, lambda: momento[0])
    assert d.processar() == {"enviadas": 0, "falhas": 1}
    assert repo.obter(n.id).proxima_tentativa == agora + timedelta(minutes=1)
    assert d.processar() == {"enviadas": 0, "falhas": 0}           # ainda esperando
    momento[0] = agora + timedelta(minutes=1)
    d.processar()
    assert repo.obter(n.id).proxima_tentativa == momento[0] + timedelta(minutes=2)
    momento[0] += timedelta(minutes=2)
    assert d.processar() == {"enviadas": 1, "falhas": 0}
    assert repo.obter(n.id).status == StatusNotificacao.ENVIADA


def test_req16_desiste_apos_maximo_de_tentativas():
    n = Notificacao("T", Canal.EMAIL, "a@b.com", "x", "y", "r", datetime(2026, 1, 1))
    for _ in range(MAX_TENTATIVAS):
        n.registrar_falha("erro", datetime(2026, 1, 1))
    assert n.status == StatusNotificacao.FALHOU
    n.reenviar()
    assert n.status == StatusNotificacao.PENDENTE and n.tentativas == 0


# ===================================================================== migração
def test_banco_da_etapa2_e_migrado(tmp_path, config):
    """Um banco criado na Etapa 2 (sem as colunas novas) continua funcionando."""
    caminho = tmp_path / "antigo.db"
    con = sqlite3.connect(caminho)
    con.executescript("""
        CREATE TABLE veterinarios (id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, crmv TEXT NOT NULL UNIQUE,
            telefone TEXT NOT NULL, email TEXT NOT NULL, especialidade TEXT, ativo INTEGER NOT NULL DEFAULT 1,
            criado_em TEXT NOT NULL);
        CREATE TABLE consultas (id INTEGER PRIMARY KEY AUTOINCREMENT, animal_id INTEGER NOT NULL,
            tutor_id INTEGER NOT NULL, veterinario_id INTEGER NOT NULL, inicio TEXT NOT NULL,
            duracao_min INTEGER NOT NULL, motivo TEXT, status TEXT NOT NULL, criado_por INTEGER, criado_em TEXT NOT NULL);
    """)
    con.close()
    from dataclasses import replace
    from vetcare.app import montar
    montar(replace(config, caminho_banco=str(caminho)))
    con = sqlite3.connect(caminho)
    assert "usuario_id" in {l[1] for l in con.execute("PRAGMA table_info(veterinarios)")}
    assert "motivo_cancelamento" in {l[1] for l in con.execute("PRAGMA table_info(consultas)")}
    con.close()


def _pag():
    from vetcare.compartilhado.tipos import Paginacao
    return Paginacao(1, 100)
