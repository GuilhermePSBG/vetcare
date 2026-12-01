"""Controladores do módulo Clínico: atendimento, prontuário, vacinas e receita."""
from __future__ import annotations

from datetime import date, timedelta

from vetcare.compartilhado.tipos import validar_data
from vetcare.infraestrutura.http import Requisicao, Resposta, Rota

from ..aplicacao.servicos import AtendimentoService, PrescricaoService, ProntuarioService, VacinaService
from ..dominio.atendimento import Atendimento, VersaoAtendimento
from ..dominio.portas import CadastroLeitura
from ..dominio.vacina import Vacina


def _idade(nascimento: date | None, hoje: date) -> str | None:
    if not nascimento:
        return None
    meses = (hoje.year - nascimento.year) * 12 + hoje.month - nascimento.month - (hoje.day < nascimento.day)
    if meses < 12:
        return f"{max(meses, 0)} {'mês' if meses == 1 else 'meses'}"
    anos = meses // 12
    return f"{anos} {'ano' if anos == 1 else 'anos'}"


def _versao_json(v: VersaoAtendimento) -> dict:
    return {"versao": v.versao, "registrado_em": v.registrado_em.isoformat(timespec="minutes"),
            "registrado_por": v.registrado_por, "motivo_correcao": v.motivo_correcao,
            "conteudo": v.conteudo.para_dict()}


def criar_rotas(atendimentos: AtendimentoService, prontuario: ProntuarioService, vacinas: VacinaService,
                prescricoes: PrescricaoService, cadastro: CadastroLeitura) -> list[Rota]:
    def vet_nome(vid: int) -> str | None:
        v = cadastro.veterinario(vid)
        return v.nome if v else None

    def atendimento_json(a: Atendimento, historico: bool = False) -> dict:
        d = {
            "id": a.id, "consulta_id": a.consulta_id, "animal_id": a.animal_id, "tutor_id": a.tutor_id,
            "veterinario_id": a.veterinario_id, "veterinario_nome": vet_nome(a.veterinario_id),
            "realizado_em": a.realizado_em.isoformat(timespec="minutes"),
            "versao_atual": a.atual.versao, "total_versoes": len(a.versoes),
            "atual": _versao_json(a.atual),
        }
        if historico:
            d["versoes"] = [_versao_json(v) for v in reversed(a.versoes)]
        return d

    def vacina_json(v: Vacina, hoje: date) -> dict:
        if v.proxima_dose is None:
            situacao = "SEM_REFORCO"
        elif v.proxima_dose < hoje:
            situacao = "ATRASADA"
        elif v.proxima_dose <= hoje + timedelta(days=30):
            situacao = "PROXIMA"
        else:
            situacao = "EM_DIA"
        return {
            "id": v.id, "animal_id": v.animal_id, "tipo": v.tipo, "lote": v.lote,
            "data_aplicacao": v.data_aplicacao.isoformat(),
            "proxima_dose": v.proxima_dose.isoformat() if v.proxima_dose else None,
            "situacao": situacao, "veterinario_id": v.veterinario_id, "veterinario_nome": vet_nome(v.veterinario_id),
            "observacoes": v.observacoes,
        }

    def animal_json(a) -> dict:
        hoje = date.today()
        return {
            "id": a.id, "nome": a.nome, "especie": a.especie, "raca": a.raca, "sexo": a.sexo,
            "data_nascimento": a.data_nascimento.isoformat() if a.data_nascimento else None,
            "idade": _idade(a.data_nascimento, hoje),
            "tutor_id": a.tutor_id, "tutor_nome": a.tutor_nome, "tutor_telefone": a.tutor_telefone,
            "tutor_email": a.tutor_email,
        }

    # ------------------------------------------------------------ REQ 10
    def registrar(req: Requisicao) -> Resposta:
        a = atendimentos.registrar(req.id(), req.corpo, req.usuario)
        return Resposta(201, atendimento_json(a, historico=True))

    def corrigir(req: Requisicao) -> Resposta:
        a = atendimentos.corrigir(req.id(), req.corpo, req.usuario)
        return Resposta(201, atendimento_json(a, historico=True))

    # ------------------------------------------------------------ REQ 11
    def obter_atendimento(req: Requisicao) -> Resposta:
        return Resposta(200, atendimento_json(prontuario.atendimento(req.id(), req.usuario), historico=True))

    def obter_prontuario(req: Requisicao) -> Resposta:
        dados = prontuario.do_animal(req.id(), req.usuario)
        hoje = date.today()
        lista = [atendimento_json(a) for a in dados["atendimentos"]]
        receitas = [
            {"atendimento_id": a["id"], "realizado_em": a["realizado_em"], "veterinario_nome": a["veterinario_nome"],
             "itens": a["atual"]["conteudo"]["prescricao"]}
            for a in lista if a["atual"]["conteudo"]["prescricao"]
        ]
        return Resposta(200, {
            "animal": animal_json(dados["animal"]),
            "atendimentos": lista,
            "vacinas": [vacina_json(v, hoje) for v in dados["vacinas"]],
            "prescricoes": receitas,
        })

    # ------------------------------------------------------------ REQ 12
    def listar_vacinas(req: Requisicao) -> Resposta:
        hoje = date.today()
        return Resposta(200, {"itens": [vacina_json(v, hoje) for v in vacinas.do_animal(req.id())]})

    def registrar_vacina(req: Requisicao) -> Resposta:
        return Resposta(201, vacina_json(vacinas.registrar(req.id(), req.corpo, req.usuario), date.today()))

    def catalogo(req: Requisicao) -> Resposta:
        return Resposta(200, {"itens": vacinas.catalogo((req.consulta.get("especie") or "").upper() or None)})

    def previstas(req: Requisicao) -> Resposta:
        hoje = date.today()
        inicio = validar_data(req.consulta["inicio"], "inicio") if req.consulta.get("inicio") else hoje
        fim = validar_data(req.consulta["fim"], "fim") if req.consulta.get("fim") else hoje + timedelta(days=30)
        itens = []
        for v in vacinas.previstas(inicio, fim):
            animal = cadastro.animal(v.animal_id)
            itens.append({**vacina_json(v, hoje), "animal_nome": animal.nome if animal else None,
                          "tutor_nome": animal.tutor_nome if animal else None,
                          "tutor_telefone": animal.tutor_telefone if animal else None})
        return Resposta(200, {"itens": itens})

    # ------------------------------------------------------------ REQ 13
    def receita(req: Requisicao) -> Resposta:
        r = prescricoes.receita(req.id(), req.usuario)
        vet = r["veterinario"]
        return Resposta(200, {
            "atendimento_id": r["atendimento"].id,
            "versao": r["atendimento"].atual.versao,
            "data": r["atendimento"].realizado_em.date().isoformat(),
            "animal": animal_json(r["animal"]),
            "veterinario": {"nome": vet.nome, "crmv": vet.crmv, "especialidade": vet.especialidade} if vet else None,
            "itens": [i.para_dict() for i in r["itens"]],
            "orientacoes": r["orientacoes"],
        })

    return [
        Rota("POST", "/api/consultas/{id:int}/atendimento", registrar, "atendimentos:registrar"),
        Rota("GET", "/api/atendimentos/{id:int}", obter_atendimento, "prontuario:ler"),
        Rota("POST", "/api/atendimentos/{id:int}/correcoes", corrigir, "atendimentos:registrar"),
        Rota("GET", "/api/atendimentos/{id:int}/receita", receita, "prescricoes:ler"),
        Rota("GET", "/api/animais/{id:int}/prontuario", obter_prontuario, "prontuario:ler"),
        Rota("GET", "/api/animais/{id:int}/vacinas", listar_vacinas, "vacinas:ler"),
        Rota("POST", "/api/animais/{id:int}/vacinas", registrar_vacina, "vacinas:registrar"),
        Rota("GET", "/api/vacinas/catalogo", catalogo, "vacinas:ler"),
        Rota("GET", "/api/vacinas/previstas", previstas, "vacinas:ler"),
    ]
