/* VetCare - telas da etapa final (REQ 03, 08 a 17).
   Usa os utilitários de app.js ($, esc, api, pode, aviso, sessao...), carregado em seguida. */
"use strict";

// ------------------------------------------------------------------ utilidades de tela
const STATUS_CONSULTA = { AGENDADA: ["Agendada", "laranja"], REALIZADA: ["Realizada", ""], CANCELADA: ["Cancelada", "cinza"] };
const FORMAS_PAG = { PIX: "Pix", DINHEIRO: "Dinheiro", CARTAO_DEBITO: "Cartão de débito", CARTAO_CREDITO: "Cartão de crédito" };
const SITUACAO_VACINA = { EM_DIA: ["Em dia", ""], PROXIMA: ["Próxima em até 30 dias", "laranja"], ATRASADA: ["Atrasada", "vermelha"], SEM_REFORCO: ["Sem reforço", "cinza"] };
const TIPOS_NOTIF = {
  CONSULTA_CONFIRMACAO: "Confirmação de consulta", CONSULTA_LEMBRETE: "Lembrete de consulta",
  CONSULTA_CANCELAMENTO: "Aviso de cancelamento", VACINA_REGISTRADA: "Vacina registrada",
  VACINA_LEMBRETE: "Lembrete de vacina",
};
const STATUS_NOTIF = { PENDENTE: ["Pendente", "laranja"], ENVIADA: ["Enviada", ""], FALHOU: ["Falhou", "vermelha"], CANCELADA: ["Cancelada", "cinza"] };
const DIAS_SEMANA = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"];

const etiqueta = ([texto, cor], titulo = "") => `<span class="etiqueta ${cor}" ${titulo ? `title="${esc(titulo)}"` : ""}>${esc(texto)}</span>`;
const diaSemana = (iso) => DIAS_SEMANA[new Date(`${iso}T12:00:00`).getDay()];
const paraReais = (centavos) => (centavos == null ? "" : (centavos / 100).toFixed(2).replace(".", ","));
const lerCentavos = (texto) => {
  const t = String(texto || "").replace(/[R$\s]/g, "");
  const n = Number(t.includes(",") ? t.replace(/\./g, "").replace(",", ".") : t);
  return Number.isFinite(n) ? Math.round(n * 100) : NaN;
};

function cabecalho(titulo, subtitulo, acoes = "") {
  return `<div class="cabecalho-pagina"><div><h1>${esc(titulo)}</h1>${subtitulo ? `<div class="sutil">${subtitulo}</div>` : ""}</div>
    <div class="barra nao-imprimir">${acoes}</div></div>`;
}

/** Diálogo livre (HTML próprio) usando o mesmo <dialog> do app. */
function abrirDialogo({ titulo, corpo, rotuloSalvar = "Salvar", aoSalvar, aoAbrir, largo = false }) {
  const dlg = $("#modal"), form = $("#modal-form");
  dlg.classList.toggle("largo", largo);
  form.innerHTML = `<h2>${esc(titulo)}</h2>${corpo}
    <div id="erro-modal" class="alerta erro" hidden></div>
    <div class="rodape-modal"><button class="btn" value="cancelar" formnovalidate>Fechar</button>
    ${aoSalvar ? `<button class="btn primario" id="btn-salvar" type="button">${esc(rotuloSalvar)}</button>` : ""}</div>`;
  form.onsubmit = (ev) => { if (ev.submitter?.value === "cancelar") return; ev.preventDefault(); $("#btn-salvar")?.click(); };
  if (aoSalvar) {
    $("#btn-salvar").onclick = async () => {
      const botao = $("#btn-salvar");
      botao.disabled = true; // evita clique duplo (o pagamento também tem chave de idempotência)
      try { await aoSalvar(form); dlg.close(); }
      catch (e) {
        const caixa = $("#erro-modal"); caixa.textContent = e.message; caixa.hidden = false;
        const campo = e.detalhes?.campo && form.querySelector(`[name="${e.detalhes.campo}"]`);
        if (campo?.focus) campo.focus();
      } finally { botao.disabled = false; }
    };
  }
  dlg.showModal();
  aoAbrir?.(form);
  return form;
}

// =================================================================== AGENDA (REQ 07, 08, 09)
async function paginaAgenda(_param, estado) {
  estado = estado || paginaAgenda.estado || { modo: "dia", data: hojeISO(), vet: sessao.vet ? String(sessao.vet.id) : "" };
  paginaAgenda.estado = estado;
  const vets = (await api("GET", "/api/veterinarios?tamanho=100")).itens;
  if (estado.modo === "profissional" && !estado.vet) estado.vet = String((sessao.vet || vets[0] || {}).id || "");
  let inicio = estado.data, fim = estado.data, titulo = `${diaSemana(estado.data)}, ${dataBR(estado.data)}`;
  if (estado.modo === "semana") { inicio = segunda(estado.data); fim = somarDias(inicio, 5); titulo = `Semana de ${dataBR(inicio)} a ${dataBR(fim)}`; }
  if (estado.modo === "profissional") { fim = somarDias(inicio, 13); titulo = `Próximos 14 dias a partir de ${dataBR(inicio)}`; }
  const qs = new URLSearchParams({ inicio, fim, ...(estado.vet ? { veterinario_id: estado.vet } : {}) });
  const itens = (await api("GET", `/api/consultas?${qs}`)).itens;
  const passo = estado.modo === "dia" ? 1 : 7;
  const vetSel = vets.find((v) => String(v.id) === estado.vet);

  $("#conteudo").innerHTML = `
    ${cabecalho("Agenda", esc(titulo) + (vetSel ? ` · ${esc(vetSel.nome)}` : ""), `
      <div class="segmentado" role="group" aria-label="Visão da agenda">
        ${["dia", "semana", "profissional"].map((m) => `<button class="${estado.modo === m ? "ativo" : ""}" data-modo="${m}">${{ dia: "Dia", semana: "Semana", profissional: "Profissional" }[m]}</button>`).join("")}
      </div>
      <button class="btn mini" id="ant" title="Anterior">‹</button>
      <input type="date" id="data" value="${estado.data}">
      <button class="btn mini" id="prox" title="Próximo">›</button>
      <button class="btn mini" id="hoje">Hoje</button>
      <select id="vet">${estado.modo === "profissional" ? "" : '<option value="">Todos os veterinários</option>'}
        ${vets.map((v) => `<option value="${v.id}" ${String(v.id) === estado.vet ? "selected" : ""}>${esc(v.nome)}</option>`).join("")}</select>
      ${pode("consultas:agendar") ? '<button class="btn primario" id="btn-nova">+ Nova consulta</button>' : ""}`)}
    ${estado.modo === "semana" ? agendaSemana(itens, inicio) : estado.modo === "profissional" ? agendaPorDia(itens) : agendaDia(itens)}`;

  const recarregar = (mud) => paginaAgenda(null, { ...estado, ...mud });
  document.querySelectorAll("[data-modo]").forEach((b) => (b.onclick = () => recarregar({ modo: b.dataset.modo })));
  $("#data").onchange = (e) => recarregar({ data: e.target.value || hojeISO() });
  $("#ant").onclick = () => recarregar({ data: somarDias(estado.data, -passo) });
  $("#prox").onclick = () => recarregar({ data: somarDias(estado.data, passo) });
  $("#hoje").onclick = () => recarregar({ data: hojeISO() });
  $("#vet").onchange = (e) => recarregar({ vet: e.target.value });
  if ($("#btn-nova")) $("#btn-nova").onclick = () => novaConsulta(estado.data, vets.filter((v) => v.ativo), (data) => recarregar({ data }));
  ligarAcoesConsulta(itens, () => recarregar({}));
}

function acoesConsulta(c) {
  const b = [];
  const hoje = hojeISO();
  if (c.status === "AGENDADA" && sessao.vet && c.veterinario_id === sessao.vet.id && pode("atendimentos:registrar") && c.inicio.slice(0, 10) <= hoje)
    b.push(`<a class="btn mini primario" href="#/atender/${c.id}">Atender</a>`);
  if (pode("prontuario:ler")) b.push(`<a class="btn mini" href="#/prontuario/${c.animal_id}">Prontuário</a>`);
  if (c.status === "AGENDADA" && pode("consultas:cancelar")) b.push(`<button class="btn mini perigo" data-cancelar="${c.id}">Cancelar</button>`);
  return b.join(" ");
}

function linhaConsulta(c) {
  const st = STATUS_CONSULTA[c.status];
  return `<div class="horario ${c.status === "CANCELADA" ? "cancelada" : ""}">
    <span class="hora">${hora(c.inicio)}</span>
    <div><strong>${esc(c.animal_nome)}</strong> <span class="sutil pequeno">${esc(ESPECIES[c.animal_especie] || "")}</span><br>
      <span class="sutil pequeno">Tutor: ${esc(c.tutor_nome)} · ${fmtTel(c.tutor_telefone)}</span></div>
    <div>${esc(c.veterinario_nome)}<br><span class="sutil pequeno">${esc(c.status === "CANCELADA" ? `Cancelada: ${c.motivo_cancelamento}` : c.motivo || "—")}</span></div>
    <div class="acoes-consulta">${etiqueta(st)} ${acoesConsulta(c)}</div>
  </div>`;
}

function agendaDia(itens) {
  const cont = { AGENDADA: 0, REALIZADA: 0, CANCELADA: 0 };
  const porVet = {};
  itens.forEach((c) => { cont[c.status]++; if (c.status !== "CANCELADA") porVet[c.veterinario_nome] = (porVet[c.veterinario_nome] || 0) + 1; });
  return `<div class="agenda-grade">
    <div class="cartao">${itens.length ? itens.map(linhaConsulta).join("") : '<div class="vazio">Nenhuma consulta neste dia.</div>'}</div>
    <div class="cartao pad resumo-dia">
      <h2 style="margin-bottom:10px">Resumo do dia</h2>
      <div><span>Agendadas</span><strong>${cont.AGENDADA}</strong></div>
      <div><span>Realizadas</span><strong>${cont.REALIZADA}</strong></div>
      <div><span>Canceladas</span><strong>${cont.CANCELADA}</strong></div>
      ${Object.keys(porVet).length ? `<h3 class="sub">Por veterinário</h3>${Object.entries(porVet).map(([n, q]) => `<div><span class="sutil">${esc(n)}</span><span>${q}</span></div>`).join("")}` : ""}
    </div></div>`;
}

function agendaSemana(itens, inicio) {
  const dias = [0, 1, 2, 3, 4, 5].map((n) => somarDias(inicio, n));
  const hoje = hojeISO();
  return `<div class="semana">${dias.map((d) => {
    const doDia = itens.filter((c) => c.inicio.slice(0, 10) === d);
    return `<div class="dia-semana ${d === hoje ? "hoje" : ""}">
      <div class="dia-cab"><strong>${diaSemana(d)}</strong> <span class="sutil">${dataBR(d).slice(0, 5)}</span><span class="sutil pequeno">${doDia.filter((c) => c.status !== "CANCELADA").length} consulta(s)</span></div>
      ${doDia.map((c) => `<button class="cartao-consulta st-${c.status.toLowerCase()}" data-detalhe="${c.id}">
          <span class="hora">${hora(c.inicio)}</span> <strong>${esc(c.animal_nome)}</strong><br>
          <span class="sutil pequeno">${esc(c.veterinario_nome)}</span></button>`).join("") || '<div class="sutil pequeno vazio-dia">Livre</div>'}
    </div>`;
  }).join("")}</div>`;
}

function agendaPorDia(itens) {
  if (!itens.length) return '<div class="cartao"><div class="vazio">Nenhuma consulta para este profissional no período.</div></div>';
  const dias = [...new Set(itens.map((c) => c.inicio.slice(0, 10)))];
  return dias.map((d) => `<h3 class="dia-titulo">${diaSemana(d)}, ${dataBR(d)}</h3>
    <div class="cartao">${itens.filter((c) => c.inicio.slice(0, 10) === d).map(linhaConsulta).join("")}</div>`).join("");
}

function ligarAcoesConsulta(itens, recarregar) {
  document.querySelectorAll("[data-cancelar]").forEach((b) => (b.onclick = () => cancelarConsulta(itens.find((c) => c.id === +b.dataset.cancelar), recarregar)));
  document.querySelectorAll("[data-detalhe]").forEach((b) => (b.onclick = () => {
    const c = itens.find((x) => x.id === +b.dataset.detalhe);
    abrirDialogo({ titulo: `${c.animal_nome} · ${dataBR(c.inicio)} ${hora(c.inicio)}`, corpo: `
      <div class="detalhes">
        <div><span class="sutil">Situação</span>${etiqueta(STATUS_CONSULTA[c.status])}</div>
        <div><span class="sutil">Tutor</span>${esc(c.tutor_nome)} · ${fmtTel(c.tutor_telefone)}</div>
        <div><span class="sutil">Veterinário</span>${esc(c.veterinario_nome)}</div>
        <div><span class="sutil">Motivo</span>${esc(c.motivo || "—")}</div>
        ${c.status === "CANCELADA" ? `<div><span class="sutil">Cancelamento</span>${esc(c.motivo_cancelamento)} (${dataHoraBR(c.cancelado_em)})</div>` : ""}
      </div><div class="barra">${acoesConsulta(c)}</div>` });
    document.querySelectorAll("#modal [data-cancelar]").forEach((x) => (x.onclick = () => { $("#modal").close(); cancelarConsulta(c, recarregar); }));
    document.querySelectorAll("#modal a").forEach((a) => a.addEventListener("click", () => $("#modal").close()));
  }));
}

function cancelarConsulta(c, recarregar) {
  abrirDialogo({
    titulo: "Cancelar consulta", rotuloSalvar: "Confirmar cancelamento",
    corpo: `<p>Consulta de <strong>${esc(c.animal_nome)}</strong> com ${esc(c.veterinario_nome)} em ${dataBR(c.inicio)} às ${hora(c.inicio)}.
      O horário fica livre e o tutor recebe um aviso.</p>
      <label>Motivo do cancelamento<textarea name="motivo" rows="2" required placeholder="Ex.: tutor não poderá comparecer"></textarea></label>`,
    aoSalvar: async (f) => {
      await api("POST", `/api/consultas/${c.id}/cancelar`, { motivo: f.motivo.value });
      aviso("Consulta cancelada. O tutor será avisado.");
      recarregar();
    },
  });
}

// =================================================================== ATENDIMENTO (REQ 10, 13)
function formClinico(v = {}) {
  const procs = (v.procedimentos || []).join("\n");
  const itens = (v.prescricao && v.prescricao.length ? v.prescricao : []);
  return `<div class="campos">
    <label class="inteiro">Anamnese / queixa<textarea name="anamnese" rows="2">${esc(v.anamnese || "")}</textarea></label>
    <label>Peso (kg)<input name="peso_kg" inputmode="decimal" value="${esc(v.peso_kg ?? "")}"></label>
    <label>Temperatura (°C)<input name="temperatura_c" inputmode="decimal" value="${esc(v.temperatura_c ?? "")}"></label>
    <label class="inteiro">Diagnóstico *<input name="diagnostico" required value="${esc(v.diagnostico || "")}"></label>
    <label class="inteiro">Procedimentos realizados <span class="sutil pequeno">(um por linha)</span><textarea name="procedimentos" rows="2">${esc(procs)}</textarea></label>
    <label class="inteiro">Observações<textarea name="observacoes" rows="2">${esc(v.observacoes || "")}</textarea></label>
  </div>
  <div class="bloco-prescricao">
    <div class="titulo-bloco"><strong>Prescrição</strong> <span class="sutil pequeno">(opcional)</span>
      <button type="button" class="btn mini" id="add-item">+ Medicamento</button></div>
    <div id="itens-prescricao">${itens.map(linhaItemPrescricao).join("")}</div>
    <label>Orientações ao tutor<textarea name="orientacoes" rows="2">${esc(v.orientacoes || "")}</textarea></label>
  </div>`;
}

function linhaItemPrescricao(i = {}) {
  return `<div class="item-prescricao">
    <input data-c="medicamento" placeholder="Medicamento" value="${esc(i.medicamento || "")}">
    <input data-c="dosagem" placeholder="Dose" value="${esc(i.dosagem || "")}">
    <input data-c="via" placeholder="Via" value="${esc(i.via || "")}">
    <input data-c="frequencia" placeholder="Frequência" value="${esc(i.frequencia || "")}">
    <input data-c="duracao" placeholder="Duração" value="${esc(i.duracao || "")}">
    <button type="button" class="btn mini perigo" data-remover title="Remover">×</button></div>`;
}

function ligarFormClinico(raiz) {
  const lista = raiz.querySelector("#itens-prescricao");
  const ligar = () => lista.querySelectorAll("[data-remover]").forEach((b) => (b.onclick = () => b.parentElement.remove()));
  raiz.querySelector("#add-item").onclick = () => { lista.insertAdjacentHTML("beforeend", linhaItemPrescricao()); ligar(); lista.lastElementChild.querySelector("input").focus(); };
  ligar();
}

function lerFormClinico(raiz) {
  const val = (n) => raiz.querySelector(`[name="${n}"]`).value;
  return {
    anamnese: val("anamnese"), peso_kg: val("peso_kg"), temperatura_c: val("temperatura_c"), diagnostico: val("diagnostico"),
    procedimentos: val("procedimentos").split("\n").map((p) => p.trim()).filter(Boolean),
    observacoes: val("observacoes"), orientacoes: val("orientacoes"),
    prescricao: [...raiz.querySelectorAll(".item-prescricao")].map((l) => Object.fromEntries([...l.querySelectorAll("input")].map((i) => [i.dataset.c, i.value.trim()])))
      .filter((i) => Object.values(i).some(Boolean)),
  };
}

async function telaAtender(consultaId) {
  const c = await api("GET", `/api/consultas/${consultaId}`);
  const pr = await api("GET", `/api/animais/${c.animal_id}/prontuario`);
  const ultimo = pr.atendimentos[0];
  $("#conteudo").innerHTML = `
    ${cabecalho(`Atendimento de ${c.animal_nome}`, `${dataBR(c.inicio)} às ${hora(c.inicio)} · ${esc(c.veterinario_nome)} · motivo: ${esc(c.motivo || "—")}`,
      `<a class="btn" href="#/agenda">Voltar</a>`)}
    <div class="agenda-grade">
      <form class="cartao pad" id="form-atendimento" novalidate>
        ${formClinico()}
        <div id="erro-atendimento" class="alerta erro" hidden></div>
        <div class="rodape-modal"><a class="btn" href="#/agenda">Cancelar</a><button class="btn primario" type="submit">Registrar atendimento</button></div>
      </form>
      <div class="cartao pad resumo-dia">
        <h2>${esc(pr.animal.nome)}</h2>
        <p class="sutil">${esc(ESPECIES[pr.animal.especie])}${pr.animal.raca ? ` · ${esc(pr.animal.raca)}` : ""} · ${pr.animal.sexo === "M" ? "Macho" : "Fêmea"} · ${esc(pr.animal.idade || "")}</p>
        <div><span class="sutil">Tutor</span><span>${esc(pr.animal.tutor_nome)}</span></div>
        <h3 class="sub">Último atendimento</h3>
        ${ultimo ? `<p><strong>${esc(ultimo.atual.conteudo.diagnostico)}</strong><br><span class="sutil pequeno">${dataBR(ultimo.realizado_em)} · ${esc(ultimo.veterinario_nome)}</span></p>` : '<p class="sutil">Primeiro atendimento.</p>'}
        <h3 class="sub">Vacinas</h3>
        ${pr.vacinas.slice(0, 4).map((v) => `<div><span>${esc(v.tipo)}</span>${etiqueta(SITUACAO_VACINA[v.situacao])}</div>`).join("") || '<p class="sutil">Nenhuma registrada.</p>'}
        <p><a href="#/prontuario/${c.animal_id}">Abrir prontuário completo</a></p>
      </div>
    </div>`;
  const form = $("#form-atendimento");
  ligarFormClinico(form);
  form.onsubmit = async (ev) => {
    ev.preventDefault();
    const botao = form.querySelector("[type=submit]"); botao.disabled = true;
    try {
      await api("POST", `/api/consultas/${consultaId}/atendimento`, lerFormClinico(form));
      aviso("Atendimento registrado no prontuário.");
      location.hash = `#/prontuario/${c.animal_id}`;
    } catch (e) {
      const caixa = $("#erro-atendimento"); caixa.textContent = e.message; caixa.hidden = false;
      const campo = e.detalhes?.campo && form.querySelector(`[name="${e.detalhes.campo}"]`); campo?.focus();
    } finally { botao.disabled = false; }
  };
}

// =================================================================== PRONTUÁRIO (REQ 11, 12, 13)
async function telaProntuario(animalId, aba) {
  aba = aba || telaProntuario.aba || "atendimentos";
  telaProntuario.aba = aba;
  const pr = await api("GET", `/api/animais/${animalId}/prontuario`);
  const a = pr.animal;
  const abas = { atendimentos: `Atendimentos (${pr.atendimentos.length})`, vacinas: `Vacinas (${pr.vacinas.length})`, prescricoes: `Prescrições (${pr.prescricoes.length})` };
  $("#conteudo").innerHTML = `
    ${cabecalho(`Prontuário de ${a.nome}`, "Acesso restrito a veterinários. Cada leitura fica registrada na auditoria.",
      `<a class="btn" href="#/pacientes">Voltar</a>`)}
    <div class="cartao pad ficha">
      <div class="ficha-animal"><span class="avatar-animal">${esc(a.nome[0])}</span>
        <div><h2>${esc(a.nome)}</h2><div class="sutil">${esc(ESPECIES[a.especie])}${a.raca ? ` · ${esc(a.raca)}` : ""} · ${a.sexo === "M" ? "Macho" : "Fêmea"} · ${esc(a.idade || "")} (nasc. ${dataBR(a.data_nascimento)})</div></div></div>
      <div class="ficha-tutor"><span class="sutil pequeno">Tutor</span><strong>${esc(a.tutor_nome)}</strong><span class="sutil">${fmtTel(a.tutor_telefone)}${a.tutor_email ? ` · ${esc(a.tutor_email)}` : ""}</span></div>
    </div>
    <div class="abas" role="tablist">${Object.entries(abas).map(([k, t]) => `<button role="tab" class="${k === aba ? "ativo" : ""}" data-aba="${k}">${t}</button>`).join("")}</div>
    <div id="conteudo-aba"></div>`;
  document.querySelectorAll("[data-aba]").forEach((b) => (b.onclick = () => telaProntuario(animalId, b.dataset.aba)));
  const alvo = $("#conteudo-aba");
  if (aba === "atendimentos") abaAtendimentos(alvo, pr, () => telaProntuario(animalId, "atendimentos"));
  if (aba === "vacinas") abaVacinas(alvo, pr, () => telaProntuario(animalId, "vacinas"));
  if (aba === "prescricoes") alvo.innerHTML = pr.prescricoes.length ? pr.prescricoes.map((r) => `
    <div class="cartao pad registro"><div class="registro-cab"><div><strong>Receita de ${dataBR(r.realizado_em)}</strong><br><span class="sutil pequeno">${esc(r.veterinario_nome)}</span></div>
      <a class="btn mini" href="#/receita/${r.atendimento_id}">Ver e imprimir</a></div>
      <ol class="lista-rx">${r.itens.map((i) => `<li><strong>${esc(i.medicamento)}</strong> — ${esc(i.dosagem)}${i.via ? `, via ${esc(i.via)}` : ""}, ${esc(i.frequencia)}, por ${esc(i.duracao)}</li>`).join("")}</ol></div>`).join("")
    : '<div class="cartao"><div class="vazio">Nenhuma prescrição emitida.</div></div>';
}

function registroClinicoHTML(at, conteudo) {
  const c = conteudo;
  return `<p class="diagnostico">${esc(c.diagnostico)}</p>
    <div class="sinais">${c.peso_kg != null ? `<span>Peso <strong>${String(c.peso_kg).replace(".", ",")} kg</strong></span>` : ""}
      ${c.temperatura_c != null ? `<span>Temperatura <strong>${String(c.temperatura_c).replace(".", ",")} °C</strong></span>` : ""}</div>
    ${c.anamnese ? `<p><span class="sutil">Anamnese:</span> ${esc(c.anamnese)}</p>` : ""}
    ${c.procedimentos.length ? `<p><span class="sutil">Procedimentos:</span> ${c.procedimentos.map((p) => `<span class="chip">${esc(p)}</span>`).join(" ")}</p>` : ""}
    ${c.observacoes ? `<p><span class="sutil">Observações:</span> ${esc(c.observacoes)}</p>` : ""}
    ${c.prescricao.length ? `<p class="sutil" style="margin-bottom:4px">Prescrição:</p><ol class="lista-rx">${c.prescricao.map((i) => `<li><strong>${esc(i.medicamento)}</strong> — ${esc(i.dosagem)}${i.via ? `, via ${esc(i.via)}` : ""}, ${esc(i.frequencia)}, por ${esc(i.duracao)}</li>`).join("")}</ol>` : ""}
    ${c.orientacoes ? `<p><span class="sutil">Orientações:</span> ${esc(c.orientacoes)}</p>` : ""}`;
}

function abaAtendimentos(alvo, pr, recarregar) {
  if (!pr.atendimentos.length) { alvo.innerHTML = '<div class="cartao"><div class="vazio">Nenhum atendimento registrado.</div></div>'; return; }
  alvo.innerHTML = pr.atendimentos.map((at) => `
    <div class="cartao pad registro">
      <div class="registro-cab"><div><strong>${dataHoraBR(at.realizado_em)}</strong> · ${esc(at.veterinario_nome)}
        ${at.total_versoes > 1 ? `<span class="etiqueta laranja" title="Corrigido: ${esc(at.atual.motivo_correcao)}">v${at.versao_atual} · corrigido</span>` : ""}</div>
        <div class="barra">${at.total_versoes > 1 ? `<button class="btn mini" data-versoes="${at.id}">Histórico de versões</button>` : ""}
          ${sessao.vet && sessao.vet.id === at.veterinario_id ? `<button class="btn mini" data-corrigir="${at.id}">Corrigir</button>` : ""}
          ${at.atual.conteudo.prescricao.length ? `<a class="btn mini" href="#/receita/${at.id}">Receita</a>` : ""}</div></div>
      ${registroClinicoHTML(at, at.atual.conteudo)}
    </div>`).join("");
  alvo.querySelectorAll("[data-versoes]").forEach((b) => (b.onclick = async () => {
    const at = await api("GET", `/api/atendimentos/${b.dataset.versoes}`);
    abrirDialogo({ titulo: "Histórico de versões", largo: true, corpo: `<p class="sutil">O prontuário só aceita acréscimos: cada correção cria uma nova versão e as anteriores ficam guardadas.</p>
      ${at.versoes.map((v) => `<div class="versao"><div class="registro-cab"><strong>Versão ${v.versao}</strong><span class="sutil pequeno">${dataHoraBR(v.registrado_em)}</span></div>
        ${v.motivo_correcao ? `<p class="pequeno"><span class="sutil">Motivo da correção:</span> ${esc(v.motivo_correcao)}</p>` : '<p class="pequeno sutil">Registro original.</p>'}
        ${registroClinicoHTML(at, v.conteudo)}</div>`).join("")}` });
  }));
  alvo.querySelectorAll("[data-corrigir]").forEach((b) => (b.onclick = () => {
    const at = pr.atendimentos.find((x) => x.id === +b.dataset.corrigir);
    abrirDialogo({
      titulo: "Corrigir atendimento", largo: true, rotuloSalvar: "Salvar nova versão",
      corpo: `<p class="sutil">A versão atual (v${at.versao_atual}) não será apagada: a correção vira a versão ${at.versao_atual + 1}.</p>
        ${formClinico(at.atual.conteudo)}
        <label>Motivo da correção *<input name="motivo_correcao" required placeholder="Ex.: resultado do exame complementar"></label>`,
      aoAbrir: ligarFormClinico,
      aoSalvar: async (f) => {
        await api("POST", `/api/atendimentos/${at.id}/correcoes`, { ...lerFormClinico(f), motivo_correcao: f.motivo_correcao.value });
        aviso("Correção salva como nova versão."); recarregar();
      },
    });
  }));
}

function abaVacinas(alvo, pr, recarregar) {
  const podeRegistrar = pode("vacinas:registrar") && sessao.vet;
  alvo.innerHTML = `
    ${podeRegistrar ? '<div class="barra" style="margin-bottom:10px"><button class="btn primario" id="nova-vacina">+ Registrar vacina</button></div>' : ""}
    <div class="cartao">${pr.vacinas.length ? `<table><thead><tr><th>Vacina</th><th>Aplicação</th><th>Próxima dose</th><th>Situação</th><th>Lote</th><th>Veterinário</th></tr></thead><tbody>
      ${pr.vacinas.map((v) => `<tr><td><strong>${esc(v.tipo)}</strong></td><td>${dataBR(v.data_aplicacao)}</td><td>${dataBR(v.proxima_dose) || "—"}</td>
        <td>${etiqueta(SITUACAO_VACINA[v.situacao])}</td><td>${esc(v.lote || "—")}</td><td>${esc(v.veterinario_nome)}</td></tr>`).join("")}</tbody></table>`
      : '<div class="vazio">Nenhuma vacina registrada.</div>'}</div>`;
  if (!podeRegistrar) return;
  $("#nova-vacina").onclick = async () => {
    const catalogo = (await api("GET", `/api/vacinas/catalogo?especie=${pr.animal.especie}`)).itens;
    abrirDialogo({
      titulo: `Registrar vacina · ${pr.animal.nome}`, rotuloSalvar: "Registrar",
      corpo: `<div class="campos">
        <label class="inteiro">Vacina *<select name="tipo" required><option value="">Selecione…</option>${catalogo.map((t) => `<option value="${esc(t.nome)}" data-intervalo="${t.intervalo_dias ?? ""}">${esc(t.nome)}</option>`).join("")}</select></label>
        <label class="inteiro" id="campo-descricao" hidden>Qual vacina? *<input name="descricao"></label>
        <label>Data de aplicação *<input type="date" name="data_aplicacao" value="${hojeISO()}" max="${hojeISO()}"></label>
        <label>Lote<input name="lote"></label>
        <label class="inteiro">Próxima dose prevista *<input type="date" name="proxima_dose"><span class="sutil pequeno" id="dica-proxima">Calculada pelo intervalo da vacina; ajuste se necessário.</span></label>
        <label class="inteiro">Observações<input name="observacoes"></label></div>
        <p class="sutil pequeno">O tutor recebe a confirmação agora e um lembrete 7 dias antes da próxima dose.</p>`,
      aoAbrir: (f) => {
        const calcular = () => {
          const op = f.tipo.selectedOptions[0];
          f.querySelector("#campo-descricao").hidden = f.tipo.value !== "Outra";
          const dias = op?.dataset.intervalo;
          if (dias && f.data_aplicacao.value) f.proxima_dose.value = somarDias(f.data_aplicacao.value, +dias);
        };
        f.tipo.onchange = calcular; f.data_aplicacao.onchange = calcular;
      },
      aoSalvar: async (f) => {
        await api("POST", `/api/animais/${pr.animal.id}/vacinas`, Object.fromEntries(["tipo", "descricao", "data_aplicacao", "lote", "proxima_dose", "observacoes"].map((n) => [n, f[n].value])));
        aviso("Vacina registrada."); recarregar();
      },
    });
  };
}

// =================================================================== RECEITA (REQ 13)
async function telaReceita(atendimentoId) {
  const r = await api("GET", `/api/atendimentos/${atendimentoId}/receita`);
  const a = r.animal;
  $("#conteudo").innerHTML = `
    <div class="barra nao-imprimir" style="justify-content:flex-end;margin-bottom:12px">
      <button class="btn" id="voltar">Voltar</button><button class="btn primario" id="imprimir">Imprimir receita</button></div>
    <article class="receita">
      <header><div class="marca"><span class="logo">VC</span> Clínica Veterinária VetCare</div><div class="sutil">Receituário · ${dataBR(r.data)}</div></header>
      <section class="receita-dados">
        <div><span class="sutil">Paciente</span><span><strong>${esc(a.nome)}</strong> · ${esc(ESPECIES[a.especie])}${a.raca ? `, ${esc(a.raca)}` : ""} · ${a.sexo === "M" ? "macho" : "fêmea"} · ${esc(a.idade || "")}</span></div>
        <div><span class="sutil">Tutor</span><span><strong>${esc(a.tutor_nome)}</strong></span></div>
      </section>
      <h2>Prescrição</h2>
      <ol class="lista-rx grande">${r.itens.map((i) => `<li><strong>${esc(i.medicamento)}</strong><br>${esc(i.dosagem)}${i.via ? ` · via ${esc(i.via)}` : ""} · ${esc(i.frequencia)} · por ${esc(i.duracao)}</li>`).join("")}</ol>
      ${r.orientacoes ? `<h2>Orientações</h2><p>${esc(r.orientacoes)}</p>` : ""}
      <footer><div class="assinatura">${esc(r.veterinario?.nome || "")}<br><span class="sutil">${esc(r.veterinario?.crmv || "")}${r.veterinario?.especialidade ? ` · ${esc(r.veterinario.especialidade)}` : ""}</span></div>
        <div class="sutil pequeno">Atendimento #${r.atendimento_id} · versão ${r.versao}</div></footer>
    </article>`;
  $("#imprimir").onclick = () => window.print();
  $("#voltar").onclick = () => history.back();
}

// =================================================================== PAGAMENTOS (REQ 14)
async function telaPagamentos() {
  const [pend, recentes] = await Promise.all([api("GET", "/api/pagamentos/pendentes"), api("GET", "/api/pagamentos?tamanho=15")]);
  $("#conteudo").innerHTML = `
    ${cabecalho("Pagamentos", "Cobrança de consultas e procedimentos. Pagamentos não são editados: correções são feitas por estorno.")}
    <h3 class="dia-titulo">A receber <span class="etiqueta laranja">${pend.itens.length}</span></h3>
    <div class="cartao">${pend.itens.length ? `<table><thead><tr><th>Atendimento</th><th>Animal / tutor</th><th>Veterinário</th><th>Procedimentos</th><th></th></tr></thead><tbody>
      ${pend.itens.map(({ atendimento: a }) => `<tr><td>${dataHoraBR(a.realizado_em)}</td><td><strong>${esc(a.animal_nome)}</strong><br><span class="sutil pequeno">${esc(a.tutor_nome)}</span></td>
        <td>${esc(a.veterinario_nome)}</td><td>${a.procedimentos.map((p) => `<span class="chip">${esc(p)}</span>`).join(" ") || "—"}</td>
        <td class="acoes">${a.tem_prescricao && pode("prescricoes:ler") ? `<a class="btn mini" href="#/receita/${a.id}">Receita</a>` : ""}
          ${pode("pagamentos:registrar") ? `<button class="btn mini primario" data-pagar="${a.id}">Registrar pagamento</button>` : ""}</td></tr>`).join("")}</tbody></table>`
      : '<div class="vazio">Nenhum atendimento aguardando pagamento.</div>'}</div>
    <h3 class="dia-titulo">Pagamentos recentes</h3>
    <div class="cartao">${recentes.itens.length ? `<table><thead><tr><th>Data</th><th>Animal / tutor</th><th>Itens</th><th>Forma</th><th class="num">Total</th><th>Situação</th><th></th></tr></thead><tbody>
      ${recentes.itens.map((p) => `<tr class="${p.status === "ESTORNADO" ? "riscado" : ""}"><td>${dataHoraBR(p.registrado_em)}</td><td><strong>${esc(p.animal_nome)}</strong><br><span class="sutil pequeno">${esc(p.tutor_nome)}</span></td>
        <td class="pequeno">${p.itens.map((i) => `${esc(i.descricao)} (${reais(i.valor_centavos)})`).join("<br>")}</td>
        <td>${FORMAS_PAG[p.forma]}${p.parcelas > 1 ? ` ${p.parcelas}x` : ""}</td><td class="num"><strong>${reais(p.total_centavos)}</strong></td>
        <td>${p.status === "ESTORNADO" ? etiqueta(["Estornado", "cinza"], p.estorno.motivo) : etiqueta(["Confirmado", ""])}</td>
        <td class="acoes">${p.status === "CONFIRMADO" && pode("pagamentos:estornar") ? `<button class="btn mini perigo" data-estornar="${p.id}">Estornar</button>` : ""}</td></tr>`).join("")}</tbody></table>`
      : '<div class="vazio">Nenhum pagamento registrado.</div>'}</div>`;
  document.querySelectorAll("[data-pagar]").forEach((b) => (b.onclick = () => registrarPagamento(pend.itens.find((x) => x.atendimento.id === +b.dataset.pagar))));
  document.querySelectorAll("[data-estornar]").forEach((b) => (b.onclick = () => estornarPagamento(recentes.itens.find((p) => p.id === +b.dataset.estornar))));
}

function registrarPagamento({ atendimento: a, itens_sugeridos }) {
  const chave = novaChave(); // a mesma chave em todas as tentativas deste formulário
  const linha = (i) => `<div class="item-cobranca"><input data-c="descricao" placeholder="Descrição" value="${esc(i.descricao || "")}">
    <input data-c="valor" inputmode="decimal" placeholder="0,00" value="${esc(paraReais(i.valor_centavos))}"><button type="button" class="btn mini perigo" data-remover>×</button></div>`;
  abrirDialogo({
    titulo: `Registrar pagamento · ${a.animal_nome}`, rotuloSalvar: "Confirmar pagamento",
    corpo: `<p class="sutil">${dataHoraBR(a.realizado_em)} · ${esc(a.veterinario_nome)} · tutor: ${esc(a.tutor_nome)}</p>
      <div class="titulo-bloco"><strong>Itens</strong><button type="button" class="btn mini" id="add-cobranca">+ Item</button></div>
      <div id="itens-cobranca">${itens_sugeridos.map(linha).join("")}</div>
      <div class="campos"><label>Forma de pagamento *<select name="forma">${Object.entries(FORMAS_PAG).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></label>
        <label>Parcelas<select name="parcelas" disabled>${[...Array(12)].map((_, n) => `<option>${n + 1}</option>`).join("")}</select></label></div>
      <div class="total-pagamento">Total <strong id="total">R$ 0,00</strong></div>`,
    aoAbrir: (f) => {
      const lista = f.querySelector("#itens-cobranca");
      const atualizar = () => {
        const total = [...lista.querySelectorAll('[data-c="valor"]')].reduce((s, i) => s + (lerCentavos(i.value) || 0), 0);
        f.querySelector("#total").textContent = reais(total);
        lista.querySelectorAll("[data-remover]").forEach((b) => (b.onclick = () => { b.parentElement.remove(); atualizar(); }));
      };
      lista.oninput = atualizar;
      f.querySelector("#add-cobranca").onclick = () => { lista.insertAdjacentHTML("beforeend", linha({})); atualizar(); };
      f.forma.onchange = () => { f.parcelas.disabled = f.forma.value !== "CARTAO_CREDITO"; if (f.parcelas.disabled) f.parcelas.value = "1"; };
      atualizar();
    },
    aoSalvar: async (f) => {
      const itens = [...f.querySelectorAll(".item-cobranca")].map((l) => ({ descricao: l.querySelector('[data-c="descricao"]').value, valor: l.querySelector('[data-c="valor"]').value }))
        .filter((i) => i.descricao || i.valor);
      const r = await api("POST", "/api/pagamentos", { atendimento_id: a.id, itens, forma: f.forma.value, parcelas: f.parcelas.value, chave_idempotencia: chave });
      aviso(`Pagamento de ${reais(r.total_centavos)} registrado.`);
      telaPagamentos();
    },
  });
}

function estornarPagamento(p) {
  abrirDialogo({
    titulo: "Estornar pagamento", rotuloSalvar: "Confirmar estorno",
    corpo: `<p>Pagamento de <strong>${reais(p.total_centavos)}</strong> (${esc(p.animal_nome)}, ${dataHoraBR(p.registrado_em)}).
      O registro original é mantido; o atendimento volta para "A receber".</p>
      <label>Motivo do estorno *<textarea name="motivo" rows="2"></textarea></label>`,
    aoSalvar: async (f) => { await api("POST", `/api/pagamentos/${p.id}/estorno`, { motivo: f.motivo.value }); aviso("Pagamento estornado."); telaPagamentos(); },
  });
}

// =================================================================== DASHBOARD (REQ 15)
function filtroPeriodo(estado, presets = true) {
  const opcoes = { 7: "7 dias", 30: "30 dias", 90: "90 dias", mes: "Este mês" };
  return `${presets ? `<div class="segmentado">${Object.entries(opcoes).map(([k, t]) => `<button data-preset="${k}" class="${estado.preset === k ? "ativo" : ""}">${t}</button>`).join("")}</div>` : ""}
    <input type="date" id="p-inicio" value="${estado.inicio}"> <span class="sutil">a</span> <input type="date" id="p-fim" value="${estado.fim}">`;
}

function ligarFiltroPeriodo(estado, recarregar) {
  document.querySelectorAll("[data-preset]").forEach((b) => (b.onclick = () => {
    const fim = hojeISO(), k = b.dataset.preset;
    const inicio = k === "mes" ? `${fim.slice(0, 8)}01` : somarDias(fim, -(+k - 1));
    recarregar({ inicio, fim, preset: k });
  }));
  $("#p-inicio").onchange = (e) => recarregar({ inicio: e.target.value, preset: null });
  $("#p-fim").onchange = (e) => recarregar({ fim: e.target.value, preset: null });
}

async function telaDashboard(_p, estado) {
  estado = estado || { inicio: somarDias(hojeISO(), -29), fim: hojeISO(), preset: "30" };
  const d = await api("GET", `/api/dashboard?inicio=${estado.inicio}&fim=${estado.fim}`);
  const pct = (x) => `${(x * 100).toFixed(1).replace(".", ",")}%`;
  $("#conteudo").innerHTML = `
    ${cabecalho("Dashboard financeiro", `De ${dataBR(d.periodo.inicio)} a ${dataBR(d.periodo.fim)}`, filtroPeriodo(estado))}
    <div class="kpis">
      <div class="kpi destaque"><span>Valores recebidos</span><strong>${reais(d.recebido_centavos)}</strong><small>${d.pagamentos_qtd} pagamento(s)${d.estornos_qtd ? ` · ${d.estornos_qtd} estorno(s) de ${reais(d.estornado_centavos)}` : ""}</small></div>
      <div class="kpi"><span>Atendimentos realizados</span><strong>${d.atendimentos_qtd}</strong><small>${d.atendimentos_sem_pagamento} aguardando pagamento</small></div>
      <div class="kpi"><span>Ticket médio</span><strong>${reais(d.ticket_medio_centavos)}</strong><small>por pagamento</small></div>
      <div class="kpi"><span>Consultas canceladas</span><strong>${pct(d.taxa_cancelamento)}</strong><small>${d.consultas.CANCELADA} de ${d.consultas.CANCELADA + d.consultas.REALIZADA + d.consultas.AGENDADA}</small></div>
    </div>
    <div class="graficos">
      <div class="cartao pad grafico largo"><h2>Recebido por semana</h2><p class="sutil pequeno">Semanas iniciando na segunda-feira. Passe o mouse para ver os valores.</p>${graficoColunas(d.por_semana.map((s) => ({ rotulo: dataBR(s.inicio).slice(0, 5), valor: s.recebido_centavos, dica: `Semana de ${dataBR(s.inicio)}: ${reais(s.recebido_centavos)} · ${s.atendimentos} atendimento(s)` })), reais)}</div>
      <div class="cartao pad grafico"><h2>Atendimentos por veterinário</h2>${graficoBarras(d.por_veterinario.map((v) => ({ rotulo: v.nome, valor: v.atendimentos })), (v) => String(v))}</div>
      <div class="cartao pad grafico"><h2>Recebido por forma de pagamento</h2>${graficoBarras(d.por_forma.map((f) => ({ rotulo: FORMAS_PAG[f.forma], valor: f.centavos })), reais)}</div>
    </div>`;
  ligarFiltroPeriodo(estado, (mud) => telaDashboard(null, { ...estado, ...mud }));
  ligarDicas();
}

/** Colunas de série única (uma cor), eixo recessivo, rótulo só no maior valor; dica no hover. */
function graficoColunas(dados, fmt) {
  if (!dados.length || dados.every((d) => !d.valor)) return '<div class="vazio">Sem dados no período.</div>';
  const W = 640, H = 220, base = H - 26, topo = 22, max = Math.max(...dados.map((d) => d.valor)) || 1;
  const passo = W / dados.length, larg = Math.min(36, passo * 0.6);
  const imax = dados.findIndex((d) => d.valor === max);
  const grade = [0.5, 1].map((f) => `<line x1="0" x2="${W}" y1="${base - (base - topo) * f}" y2="${base - (base - topo) * f}" class="grade"/>`).join("");
  const barras = dados.map((d, i) => {
    const h = ((base - topo) * d.valor) / max, x = i * passo + (passo - larg) / 2, y = base - h;
    const r = Math.min(4, h / 2);
    const caminho = h > 0 ? `M${x},${base} V${y + r} Q${x},${y} ${x + r},${y} H${x + larg - r} Q${x + larg},${y} ${x + larg},${y + r} V${base} Z` : "";
    return `<g class="marca" data-dica="${esc(d.dica || `${d.rotulo}: ${fmt(d.valor)}`)}"><rect x="${i * passo}" y="${topo - 20}" width="${passo}" height="${base - topo + 20}" fill="transparent"/>
      ${caminho ? `<path d="${caminho}" class="barra"/>` : ""}
      ${i === imax ? `<text x="${x + larg / 2}" y="${y - 6}" text-anchor="middle" class="rotulo-valor">${esc(fmt(d.valor))}</text>` : ""}
      <text x="${x + larg / 2}" y="${H - 8}" text-anchor="middle" class="rotulo-eixo">${esc(d.rotulo)}</text></g>`;
  }).join("");
  return `<svg viewBox="0 0 ${W} ${H}" class="svg-grafico" role="img" aria-label="Gráfico de colunas">${grade}<line x1="0" x2="${W}" y1="${base}" y2="${base}" class="eixo"/>${barras}</svg>`;
}

/** Barras horizontais de série única, com rótulo direto (poucas categorias). */
function graficoBarras(dados, fmt) {
  if (!dados.length) return '<div class="vazio">Sem dados no período.</div>';
  const max = Math.max(...dados.map((d) => d.valor)) || 1;
  return `<div class="barras-h">${dados.map((d) => `<div class="linha-barra" data-dica="${esc(`${d.rotulo}: ${fmt(d.valor)}`)}">
    <span class="rotulo">${esc(d.rotulo)}</span><span class="trilho"><span class="preenchido" style="width:${Math.max(2, (100 * d.valor) / max)}%"></span></span>
    <span class="valor">${esc(fmt(d.valor))}</span></div>`).join("")}</div>`;
}

function ligarDicas() {
  let dica = $("#dica-grafico");
  if (!dica) { dica = document.createElement("div"); dica.id = "dica-grafico"; dica.hidden = true; document.body.appendChild(dica); }
  document.querySelectorAll("[data-dica]").forEach((el) => {
    el.onmousemove = (e) => { dica.textContent = el.dataset.dica; dica.hidden = false; dica.style.left = `${e.clientX + 14}px`; dica.style.top = `${e.clientY + 14}px`; el.classList.add("hover"); };
    el.onmouseleave = () => { dica.hidden = true; el.classList.remove("hover"); };
  });
}

// =================================================================== NOTIFICAÇÕES (REQ 16)
async function telaNotificacoes(_p, estado) {
  estado = estado || { status: "", pagina: 1 };
  const qs = new URLSearchParams({ pagina: estado.pagina, tamanho: 15, ...(estado.status ? { status: estado.status } : {}) });
  const [r, vac] = await Promise.all([api("GET", `/api/notificacoes?${qs}`), pode("vacinas:ler") ? api("GET", "/api/vacinas/previstas") : { itens: [] }]);
  const total = Object.values(r.resumo).reduce((a, b) => a + b, 0);
  const paginas = Math.max(1, Math.ceil(r.total / r.tamanho));
  $("#conteudo").innerHTML = `
    ${cabecalho("Notificações ao tutor", "Confirmações e lembretes de consultas e vacinas. Enviadas automaticamente pela fila (Outbox), com nova tentativa em caso de falha.",
      '<button class="btn" id="processar">Processar fila agora</button>')}
    <div class="segmentado" style="margin-bottom:14px">
      <button data-status="" class="${!estado.status ? "ativo" : ""}">Todas (${total})</button>
      ${Object.entries(STATUS_NOTIF).map(([k, [t]]) => `<button data-status="${k}" class="${estado.status === k ? "ativo" : ""}">${t} (${r.resumo[k] || 0})</button>`).join("")}
    </div>
    <div class="cartao">${r.itens.length ? `<table><thead><tr><th>Envio previsto</th><th>Tipo</th><th>Para</th><th>Assunto</th><th>Situação</th><th></th></tr></thead><tbody>
      ${r.itens.map((n) => `<tr class="clicavel" data-abrir="${n.id}"><td>${dataHoraBR(n.agendada_para)}${n.enviada_em ? `<br><span class="sutil pequeno">enviada ${dataHoraBR(n.enviada_em)}</span>` : ""}</td>
        <td>${esc(TIPOS_NOTIF[n.tipo] || n.tipo)}</td><td>${n.canal === "EMAIL" ? "E-mail" : "SMS"}<br><span class="sutil pequeno">${esc(n.destinatario)}</span></td>
        <td>${esc(n.assunto)}</td><td>${etiqueta(STATUS_NOTIF[n.status], n.ultimo_erro || "")}${n.tentativas > 1 || n.status === "FALHOU" ? `<br><span class="sutil pequeno">${n.tentativas} tentativa(s)</span>` : ""}</td>
        <td class="acoes">${n.status === "FALHOU" ? `<button class="btn mini" data-reenviar="${n.id}">Reenviar</button>` : ""}</td></tr>`).join("")}</tbody></table>
      <div class="paginacao"><span class="sutil">${r.total} notificação(ões)</span><div class="barra"><button class="btn mini" id="ant" ${estado.pagina <= 1 ? "disabled" : ""}>‹ Anterior</button>
        <span>${estado.pagina} / ${paginas}</span><button class="btn mini" id="prox" ${estado.pagina >= paginas ? "disabled" : ""}>Próxima ›</button></div></div>`
      : '<div class="vazio">Nenhuma notificação.</div>'}</div>
    ${pode("vacinas:ler") ? `<h3 class="dia-titulo">Vacinas previstas nos próximos 30 dias</h3>
    <div class="cartao">${vac.itens.length ? `<table><thead><tr><th>Data prevista</th><th>Animal</th><th>Vacina</th><th>Tutor</th><th>Telefone</th></tr></thead><tbody>
      ${vac.itens.map((v) => `<tr><td>${dataBR(v.proxima_dose)}</td><td><strong>${esc(v.animal_nome)}</strong></td><td>${esc(v.tipo)}</td><td>${esc(v.tutor_nome)}</td><td>${fmtTel(v.tutor_telefone)}</td></tr>`).join("")}</tbody></table>`
      : '<div class="vazio">Nenhuma vacina prevista.</div>'}</div>` : ""}`;
  const recarregar = (mud) => telaNotificacoes(null, { ...estado, ...mud });
  document.querySelectorAll("[data-status]").forEach((b) => (b.onclick = () => recarregar({ status: b.dataset.status, pagina: 1 })));
  if ($("#ant")) { $("#ant").onclick = () => recarregar({ pagina: estado.pagina - 1 }); $("#prox").onclick = () => recarregar({ pagina: estado.pagina + 1 }); }
  $("#processar").onclick = async () => { const x = await api("POST", "/api/notificacoes/processar"); aviso(`${x.enviadas} enviada(s), ${x.falhas} falha(s).`); recarregar({}); };
  document.querySelectorAll("[data-reenviar]").forEach((b) => (b.onclick = async (ev) => { ev.stopPropagation(); await api("POST", `/api/notificacoes/${b.dataset.reenviar}/reenviar`); aviso("Notificação recolocada na fila."); recarregar({}); }));
  document.querySelectorAll("[data-abrir]").forEach((tr) => (tr.onclick = () => {
    const n = r.itens.find((x) => x.id === +tr.dataset.abrir);
    abrirDialogo({ titulo: n.assunto, corpo: `<p class="sutil">${n.canal === "EMAIL" ? "E-mail" : "SMS"} para ${esc(n.destinatario)} · ${esc(TIPOS_NOTIF[n.tipo] || n.tipo)}</p>
      <div class="mensagem">${esc(n.corpo)}</div>${n.ultimo_erro ? `<p class="alerta erro">Último erro: ${esc(n.ultimo_erro)}</p>` : ""}` });
  }));
}
