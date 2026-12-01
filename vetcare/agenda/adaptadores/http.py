"""AgendaController: agendar, cancelar e consultar a agenda (REQ 07, 08 e 09)."""
from __future__ import annotations

from datetime import date

from vetcare.compartilhado.tipos import validar_data
from vetcare.infraestrutura.http import Requisicao, Resposta, Rota

from ..aplicacao.servicos import AgendamentoService
from ..dominio.consulta import Consulta
from ..dominio.portas import CadastroLeitura


def consulta_para_json(c: Consulta, cadastro: CadastroLeitura, cache: dict | None = None) -> dict:
    cache = cache if cache is not None else {}
    chave_a, chave_v = ("a", c.animal_id), ("v", c.veterinario_id)
    if chave_a not in cache:
        cache[chave_a] = cadastro.animal(c.animal_id)
    if chave_v not in cache:
        cache[chave_v] = cadastro.veterinario(c.veterinario_id)
    animal, vet = cache[chave_a], cache[chave_v]
    return {
        "id": c.id,
        "animal_id": c.animal_id,
        "animal_nome": animal.nome if animal else None,
        "animal_especie": getattr(animal, "especie", None) if animal else None,
        "tutor_id": c.tutor_id,
        "tutor_nome": animal.tutor_nome if animal else None,
        "tutor_telefone": getattr(animal, "tutor_telefone", None) if animal else None,
        "veterinario_id": c.veterinario_id,
        "veterinario_nome": vet.nome if vet else None,
        "inicio": c.inicio.isoformat(timespec="minutes"),
        "fim": c.fim.isoformat(timespec="minutes"),
        "duracao_min": c.duracao_min,
        "motivo": c.motivo,
        "status": c.status.value,
        "motivo_cancelamento": c.motivo_cancelamento,
        "cancelado_em": c.cancelado_em.isoformat(timespec="minutes") if c.cancelado_em else None,
    }


def criar_rotas(agenda: AgendamentoService, cadastro: CadastroLeitura) -> list[Rota]:
    def _data(req: Requisicao, nome: str = "data") -> date:
        valor = req.consulta.get(nome)
        return validar_data(valor, nome) if valor else date.today()

    def agendar(req: Requisicao) -> Resposta:
        return Resposta(201, consulta_para_json(agenda.agendar(req.corpo, req.usuario), cadastro))

    def cancelar(req: Requisicao) -> Resposta:
        return Resposta(200, consulta_para_json(agenda.cancelar(req.id(), req.corpo, req.usuario), cadastro))

    def obter(req: Requisicao) -> Resposta:
        return Resposta(200, consulta_para_json(agenda.obter(req.id()), cadastro))

    def listar(req: Requisicao) -> Resposta:
        """?data=AAAA-MM-DD (um dia) ou ?inicio=...&fim=... (semana/período),
        com filtros opcionais veterinario_id e status (REQ 09)."""
        vet = req.consulta.get("veterinario_id")
        vet_id = int(vet) if vet else None
        status = (req.consulta.get("status") or "").upper() or None
        if req.consulta.get("inicio"):
            inicio = _data(req, "inicio")
            fim = _data(req, "fim") if req.consulta.get("fim") else inicio
            consultas = agenda.no_periodo(inicio, fim, vet_id, status)
        else:
            dia = _data(req)
            consultas = agenda.no_periodo(dia, dia, vet_id, status)
        cache: dict = {}
        return Resposta(200, {"itens": [consulta_para_json(c, cadastro, cache) for c in consultas]})

    def livres(req: Requisicao) -> Resposta:
        vet_id = int(req.consulta.get("veterinario_id") or 0)
        horarios = agenda.horarios_livres(vet_id, _data(req))
        return Resposta(200, {"horarios": [h.isoformat(timespec="minutes") for h in horarios]})

    return [
        Rota("POST", "/api/consultas", agendar, "consultas:agendar"),
        Rota("GET", "/api/consultas", listar, "consultas:ler"),
        Rota("GET", "/api/consultas/{id:int}", obter, "consultas:ler"),
        Rota("POST", "/api/consultas/{id:int}/cancelar", cancelar, "consultas:cancelar"),
        Rota("GET", "/api/agenda/horarios-livres", livres, "consultas:ler"),
    ]
