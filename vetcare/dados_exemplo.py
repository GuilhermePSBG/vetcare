"""Popula um banco vazio com dados de demonstração:  python -m vetcare.dados_exemplo

Cria usuários dos três perfis, veterinários (dois com conta de acesso), tutores,
animais e um histórico de 8 semanas com consultas, atendimentos, prescrições,
vacinas, pagamentos, cancelamentos e estornos, para o dashboard e os relatórios
terem conteúdo. Também agenda consultas para hoje e para os próximos dias.

O histórico é gerado pelos próprios serviços (com o relógio ajustado para cada
dia do passado), então respeita todas as regras de negócio.
"""
from __future__ import annotations

import random
import uuid
from datetime import date, datetime, time, timedelta

from vetcare.app import montar
from vetcare.compartilhado.excecoes import ErroDeDominio
from vetcare.compartilhado.tipos import Paginacao, Perfil, UsuarioAutenticado

SENHA = "Senha@123"
rnd = random.Random(42)


def cpf_valido(base9: str) -> str:
    digitos = [int(d) for d in base9]
    for tamanho in (9, 10):
        soma = sum(d * (tamanho + 1 - i) for i, d in enumerate(digitos))
        digitos.append((soma * 10) % 11 % 10)
    return "".join(map(str, digitos))


def proximo_dia_util(hoje: date) -> date:
    dia = hoje + timedelta(days=1)
    while dia.weekday() == 6:
        dia += timedelta(days=1)
    return dia


TUTORES = [
    ("Ana Souza", "ana@exemplo.com", [("Thor", "CANINA", "Labrador", "M", "2019-04-12"), ("Mia", "FELINA", "SRD", "F", "2021-08-03")]),
    ("Bruno Lima", "bruno@exemplo.com", [("Pipoca", "CANINA", "Shih-tzu", "F", "2020-01-20")]),
    ("Carla Menezes", "carla@exemplo.com", [("Frajola", "FELINA", "Siamês", "M", "2018-11-30"), ("Kiwi", "AVE", "Calopsita", "M", "2022-06-15")]),
    ("Diego Santos", None, [("Rex", "CANINA", "Pastor Alemão", "M", "2017-09-09")]),
    ("Elisa Prado", "elisa@exemplo.com", [("Luna", "FELINA", "Persa", "F", "2020-05-02"), ("Sol", "FELINA", "SRD", "M", "2023-02-14")]),
    ("Fábio Rocha", "fabio@exemplo.com", [("Bolt", "CANINA", "Border Collie", "M", "2021-03-30")]),
    ("Gabriela Nunes", None, [("Nina", "CANINA", "Poodle", "F", "2016-07-21")]),
    ("Henrique Alves", "henrique@exemplo.com", [("Mel", "CANINA", "Golden Retriever", "F", "2022-10-05"), ("Pingo", "ROEDOR", "Hamster", "M", "2024-01-10")]),
]

DIAGNOSTICOS = {
    "CANINA": [("Otite externa", ["Limpeza otológica"], [("Otomax", "5 gotas", "12/12 h", "7 dias", "otológica")]),
               ("Dermatite alérgica", ["Raspado de pele"], [("Apoquel 5,4 mg", "1 comprimido", "12/12 h", "14 dias", "oral")]),
               ("Gastroenterite leve", ["Hemograma"], [("Metronidazol 250 mg", "1 comprimido", "12/12 h", "5 dias", "oral")]),
               ("Check-up anual: saudável", ["Exame físico completo"], []),
               ("Doença periodontal", ["Limpeza de tártaro"], [("Amoxicilina 250 mg", "1 comprimido", "12/12 h", "7 dias", "oral")])],
    "FELINA": [("Cistite idiopática", ["Urinálise"], [("Meloxicam 0,5 mg/ml", "0,2 ml", "24/24 h", "3 dias", "oral")]),
               ("Check-up anual: saudável", ["Exame físico completo"], []),
               ("Conjuntivite", ["Teste de fluoresceína"], [("Tobramicina colírio", "1 gota", "8/8 h", "7 dias", "ocular")])],
    "OUTRA": [("Consulta de rotina: saudável", ["Exame físico completo"], [])],
}
PRECOS = {"Limpeza otológica": 6000, "Raspado de pele": 8000, "Hemograma": 9000, "Exame físico completo": 0,
          "Limpeza de tártaro": 35000, "Urinálise": 7000, "Teste de fluoresceína": 5000}
VACINAS = {"CANINA": ["V10 (polivalente canina)", "Antirrábica", "Gripe canina (tosse dos canis)"],
           "FELINA": ["V4 (polivalente felina)", "Antirrábica", "FeLV (leucemia felina)"]}
PESO_BASE = {"Thor": 31.0, "Mia": 4.2, "Pipoca": 6.5, "Frajola": 5.1, "Kiwi": 0.09, "Rex": 34.0, "Luna": 3.9,
             "Sol": 4.6, "Bolt": 19.0, "Nina": 7.8, "Mel": 27.5, "Pingo": 0.04}
FORMAS = ["PIX", "PIX", "CARTAO_DEBITO", "CARTAO_CREDITO", "DINHEIRO"]


def _tentar(funcao, *args):
    try:
        return funcao(*args)
    except ErroDeDominio as e:
        print(f"  - ignorado: {e.mensagem}")
        return None


def main() -> None:
    ctx = montar()
    if ctx.tutores.listar(Paginacao(1, 1)).total > 0:
        print("O banco já tem dados. Para recomeçar do zero, use resetar_dados.bat "
              "(ou apague o arquivo vetcare.db) e rode este comando de novo.")
        return

    print("Criando usuários e veterinários...")
    rec = ctx.usuarios.criar({"nome": "Rita Recepção", "email": "recepcao@vetcare.local", "perfil": "RECEPCIONISTA", "senha": SENHA}, None)
    u_paulo = ctx.usuarios.criar({"nome": "Dr. Paulo Andrade", "email": "vet@vetcare.local", "perfil": "VETERINARIO", "senha": SENHA}, None)
    u_marina = ctx.usuarios.criar({"nome": "Dra. Marina Lopes", "email": "marina@vetcare.local", "perfil": "VETERINARIO", "senha": SENHA}, None)
    vets = [
        ctx.veterinarios.cadastrar({"nome": "Dr. Paulo Andrade", "crmv": "CRMV-BA 10234", "telefone": "71988887777",
                                    "email": "paulo@vetcare.local", "especialidade": "Clínica geral", "usuario_id": u_paulo.id}, None),
        ctx.veterinarios.cadastrar({"nome": "Dra. Marina Lopes", "crmv": "CRMV-BA 11876", "telefone": "71977776666",
                                    "email": "marina@vetcare.local", "especialidade": "Dermatologia", "usuario_id": u_marina.id}, None),
        ctx.veterinarios.cadastrar({"nome": "Dr. Caio Ribeiro", "crmv": "CRMV-BA 09345", "telefone": "71966665555",
                                    "email": "caio@vetcare.local", "especialidade": "Ortopedia"}, None),
    ]
    autores_vet = {
        vets[0].id: UsuarioAutenticado(u_paulo.id, u_paulo.nome, u_paulo.email, Perfil.VETERINARIO),
        vets[1].id: UsuarioAutenticado(u_marina.id, u_marina.nome, u_marina.email, Perfil.VETERINARIO),
    }
    recepcao = UsuarioAutenticado(rec.id, rec.nome, rec.email, Perfil.RECEPCIONISTA)

    print("Criando tutores e animais...")
    hoje = date.today()
    animais = []
    for n, (nome, email, pets) in enumerate(TUTORES):
        tutor = ctx.tutores.cadastrar({"nome": nome, "cpf": cpf_valido(f"{123456789 + n * 111111:09d}"[:9]),
                                       "telefone": f"7199{n:01d}11{n:01d}222", "email": email}, None)
        for a_nome, especie, raca, sexo, nasc in pets:
            animais.append(ctx.animais.cadastrar({"tutor_id": tutor.id, "nome": a_nome, "especie": especie,
                                                  "raca": raca, "sexo": sexo, "data_nascimento": nasc}, None))

    # ------------------------------------------------------------ histórico
    print("Gerando 8 semanas de histórico (consultas, atendimentos, vacinas e pagamentos)...")
    relogios = [ctx.agenda, ctx.atendimentos, ctx.vacinas, ctx.pagamentos]
    originais = [s._agora for s in relogios]
    vets_com_conta = [vets[0], vets[1]]
    estornos = 0
    try:
        for dias_atras in range(56, 0, -1):
            dia = hoje - timedelta(days=dias_atras)
            if dia.weekday() == 6:
                continue
            for s in relogios:
                s._agora = lambda d=dia: datetime.combine(d - timedelta(days=1), time(17, 0))
            horas = rnd.sample([9, 10, 11, 14, 15, 16], k=rnd.randint(3, 5))
            consultas = []
            for h in sorted(horas):
                animal = rnd.choice(animais)
                vet = rnd.choice(vets_com_conta)
                c = _tentar(ctx.agenda.agendar, {"animal_id": animal.id, "veterinario_id": vet.id,
                                                 "inicio": datetime.combine(dia, time(h)).isoformat(),
                                                 "motivo": rnd.choice(["Consulta de rotina", "Retorno", "Vacinação",
                                                                       "Coceira", "Vômito", "Check-up"])}, recepcao)
                if c:
                    consultas.append((c, animal, vet))
            for s in relogios:
                s._agora = lambda d=dia: datetime.combine(d, time(18, 30))
            for c, animal, vet in consultas:
                if rnd.random() < 0.1:
                    ctx.agenda.cancelar(c.id, {"motivo": rnd.choice(["Tutor não pôde comparecer", "Remarcação pedida pelo tutor"])}, recepcao)
                    continue
                especie = animal.especie.value if animal.especie.value in DIAGNOSTICOS else "OUTRA"
                diag, procs, presc = rnd.choice(DIAGNOSTICOS[especie])
                peso = PESO_BASE.get(animal.nome, 0.1) * rnd.uniform(0.97, 1.03)
                at = ctx.atendimentos.registrar(c.id, {
                    "anamnese": f"Tutor relata: {c.motivo.lower()}.", "peso_kg": round(peso, 2 if peso < 1 else 1),
                    "temperatura_c": round(rnd.uniform(37.8, 39.2), 1), "diagnostico": diag,
                    "procedimentos": procs, "observacoes": "Animal dócil durante o exame.",
                    "prescricao": [dict(zip(("medicamento", "dosagem", "frequencia", "duracao", "via"), p)) for p in presc],
                    "orientacoes": "Retornar se os sintomas persistirem." if presc else None,
                }, autores_vet[vet.id])
                if especie in VACINAS and (c.motivo == "Vacinação" or rnd.random() < 0.2):
                    reforco = dia + timedelta(days=rnd.choice([21, 30, 60]))  # filhotes: reforço em semanas
                    ctx.vacinas.registrar(animal.id, {
                        "tipo": rnd.choice(VACINAS[especie]), "lote": f"L{rnd.randint(1000, 9999)}",
                        "data_aplicacao": dia.isoformat(), "atendimento_id": at.id,
                        "proxima_dose": reforco.isoformat() if rnd.random() < 0.35 and reforco > hoje else None,
                    }, autores_vet[vet.id])
                if dias_atras <= 3 and rnd.random() < 0.5:
                    continue  # alguns atendimentos recentes ficam "a receber"
                itens = [{"descricao": "Consulta veterinária", "valor": "150,00"}]
                itens += [{"descricao": p, "valor": f"{PRECOS[p] / 100:.2f}".replace(".", ",")} for p in procs if PRECOS[p]]
                forma = rnd.choice(FORMAS)
                pag, _ = ctx.pagamentos.registrar({
                    "atendimento_id": at.id, "itens": itens, "forma": forma,
                    "parcelas": rnd.choice([1, 2, 3]) if forma == "CARTAO_CREDITO" else 1,
                    "chave_idempotencia": uuid.uuid4().hex,
                }, recepcao)
                if estornos < 2 and rnd.random() < 0.04:
                    ctx.pagamentos.estornar(pag.id, {"motivo": "Valor lançado errado; cobrado novamente"}, None)
                    ctx.pagamentos.registrar({"atendimento_id": at.id, "itens": itens, "forma": "PIX",
                                              "chave_idempotencia": uuid.uuid4().hex}, recepcao)
                    estornos += 1
    finally:
        for s, original in zip(relogios, originais):
            s._agora = original
    # Avisos imediatos gerados pelo histórico seriam "do passado": saem da fila.
    # Os lembretes futuros (ex.: reforço de vacina) continuam agendados.
    with ctx.banco.transacao() as c:
        c.execute("DELETE FROM notificacoes WHERE agendada_para <= ?", (datetime.now().isoformat(),))

    # ------------------------------------------------------------ hoje e próximos dias
    print("Agendando consultas para hoje e para os próximos dias...")
    agora = datetime.now()
    ctx.agenda._agora = lambda: datetime.combine(hoje, time(7, 0))
    for h, m, idx in [(8, 0, 0), (9, 30, 1), (10, 30, 5)]:  # consultas de hoje do Dr. Paulo (para atender)
        if hoje.weekday() != 6:
            _tentar(ctx.agenda.agendar, {"animal_id": animais[idx].id, "veterinario_id": vets[0].id,
                                         "inicio": datetime.combine(hoje, time(h, m)).isoformat(),
                                         "motivo": ["Retorno", "Vacinação", "Check-up"][idx % 3]}, recepcao)
    ctx.agenda._agora = originais[0]
    dia = hoje
    for _ in range(4):
        dia = proximo_dia_util(dia)
        for h, vet in [(9, vets[0]), (10, vets[1]), (14, vets[0]), (15, vets[2]), (16, vets[1])]:
            animal = rnd.choice(animais)
            if datetime.combine(dia, time(h)) > agora:
                _tentar(ctx.agenda.agendar, {"animal_id": animal.id, "veterinario_id": vet.id,
                                             "inicio": datetime.combine(dia, time(h)).isoformat(),
                                             "motivo": rnd.choice(["Consulta de rotina", "Retorno", "Vacinação"])}, recepcao)

    print("\nPronto! Usuários de demonstração (senha Senha@123):")
    print("  recepcao@vetcare.local (Recepcionista)")
    print("  vet@vetcare.local      (Veterinário: Dr. Paulo Andrade)")
    print("  marina@vetcare.local   (Veterinária: Dra. Marina Lopes)")
    print(f"  {ctx.config.admin_email} / {ctx.config.admin_senha} (Administrador)")


if __name__ == "__main__":
    main()
