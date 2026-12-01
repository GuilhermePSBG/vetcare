"""Adaptadores de mensageria (MensageriaAdapter da Etapa 1). Ver ADR-016.

- ProvedorSimulado: grava cada mensagem em arquivo na pasta `caixa_de_saida/` e
  mostra um resumo na janela do servidor. É o padrão, para o sistema funcionar sem
  contratar serviço de e-mail ou SMS.
- ProvedorSMTP: envia e-mail de verdade quando VETCARE_SMTP_HOST está configurado.
- ProvedorPorCanal: escolhe o adaptador conforme o canal (EMAIL ou SMS).
Trocar de provedor (ex.: um serviço de WhatsApp) é escrever outro adaptador.
"""
from __future__ import annotations

import logging
import re
import smtplib
from email.message import EmailMessage
from pathlib import Path

from ..dominio.notificacao import Canal, Notificacao

log = logging.getLogger("vetcare.comunicacao")


class ProvedorSimulado:
    def __init__(self, pasta: str) -> None:
        self._pasta = Path(pasta)

    def enviar(self, n: Notificacao) -> None:
        self._pasta.mkdir(parents=True, exist_ok=True)
        destino = re.sub(r"[^A-Za-z0-9@._-]", "_", n.destinatario)
        arquivo = self._pasta / f"{n.id:05d}-{n.canal.value.lower()}-{destino}.txt"
        arquivo.write_text(
            f"Canal: {n.canal.value}\nPara: {n.destinatario}\nAssunto: {n.assunto}\n\n{n.corpo}\n", encoding="utf-8"
        )
        log.warning("[%s SIMULADO] para %s: %s", n.canal.value, n.destinatario, n.assunto)
        if n.sensivel:  # em desenvolvimento, o link de senha aparece só na janela do servidor
            log.warning("    %s", n.corpo.splitlines()[0])


class ProvedorSMTP:
    def __init__(self, host: str, porta: int, usuario: str, senha: str, remetente: str) -> None:
        self._host, self._porta, self._usuario, self._senha, self._remetente = host, porta, usuario, senha, remetente

    def enviar(self, n: Notificacao) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self._remetente, n.destinatario, n.assunto
        msg.set_content(n.corpo)
        with smtplib.SMTP(self._host, self._porta, timeout=15) as smtp:
            smtp.starttls()
            if self._usuario:
                smtp.login(self._usuario, self._senha)
            smtp.send_message(msg)


class ProvedorPorCanal:
    def __init__(self, email, sms) -> None:
        self._por_canal = {Canal.EMAIL: email, Canal.SMS: sms}

    def enviar(self, n: Notificacao) -> None:
        self._por_canal[n.canal].enviar(n)
