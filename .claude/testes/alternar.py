#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testa o botao de ligar e desligar do relogio com um ar LG e um Hisense de mentira.

Uso: python3 .claude/testes/alternar.py [controle-lg.py]

Troca so a ida a internet das duas contas; nada sai deste computador.
"""
import importlib.util
import os
import sys
import tempfile
import time

sys.dont_write_bytecode = True
RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.update(CONTROLE_PASTA=tempfile.mkdtemp(), CONTROLE_SEM_NAVEGADOR="1")
spec = importlib.util.spec_from_file_location("c", sys.argv[1] if len(sys.argv) > 1 else os.path.join(RAIZ, "controle-lg.py"))
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)
falhas = []


def ok(nome, valor, detalhe=""):
    print(("  ok    " if valor else "  FALHA ") + nome + ("" if valor else "  -> %s" % (detalhe,)))
    if not valor:
        falhas.append(nome)


g = c.Gerente.__new__(c.Gerente)                # sem ligar os trabalhos de fundo
g.cfg = c.Config()
g.cfg.ares[:] = [{"id": "s", "nome": "Ar da sala"}, {"id": "q", "nome": "Ar do quarto", "marca": "hisense", "puid": "p", "tipo": "009", "recurso": "1"}]
g.cfg.lg.update(token="x")
g.lg, g.hs, g.el = c.ContaLG(g.cfg), c.ContaHisense(g.cfg), None
g._alternando, g._alternou = {}, {}
casa = {"s": False, "q": False}                 # como cada ar esta de verdade
nuvem, mandou, cai = {}, [], [False]            # nuvem: o que ela conta, quando esta atrasada


def lg_http(metodo, caminho, corpo=None, *_, **__):
    if cai[0]:
        raise c.Falha("Sem internet.")
    if caminho.endswith("/state"):
        return {"operation": {"airConOperationMode": "POWER_ON" if nuvem.get("s", casa["s"]) else "POWER_OFF"},
                "airConJobMode": {"currentJobMode": "COOL"}}
    if caminho.endswith("/control"):
        casa["s"] = corpo["operation"]["airConOperationMode"] == "POWER_ON"
        mandou.append(("s", casa["s"]))
        return {}
    return {"property": {}}


def hs_http(metodo, caminho, corpo=None, *_, **__):
    if cai[0]:
        raise c.Falha("Sem internet.")
    if caminho.endswith("/set"):
        casa["q"] = corpo["properties"]["t_power"] == "1"
        mandou.append(("q", casa["q"]))
    return {}


def hs_listar():
    hs_http("GET", "")
    g.hs._estados["q"] = {"t_power": "1" if nuvem.get("q", casa["q"]) else "0", "t_temp": "22", "t_work_mode": "2"}


g.lg._http, g.hs._http, g.hs._listar = lg_http, hs_http, hs_listar


def toca(i):
    mandou.clear()
    try:
        return g.alternar("ar:" + i)
    except c.Falha as e:
        return "ERRO " + str(e)


def passa(segundos):
    """Como se o tempo tivesse passado desde o ultimo toque e a ultima leitura."""
    for k, (quando, ficou) in list(g._alternou.items()):
        g._alternou[k] = (quando - segundos, ficou)
    g.lg._lidos = {k: v - segundos for k, v in g.lg._lidos.items()}
    g.hs._lido -= segundos


for i, nome in (("s", "LG"), ("q", "Hisense")):
    print(nome)
    r = toca(i); ok("desligado: liga", r.startswith("Liguei às ") and mandou == [(i, True)], (r, mandou))
    nuvem[i] = False                            # a nuvem ainda nao sabe que ligou
    r = toca(i); ok("toque logo depois, com a nuvem atrasada: desliga", r.startswith("Desliguei às ") and mandou == [(i, False)], (r, mandou))
    nuvem.clear(); passa(120); casa[i] = True
    r = toca(i); ok("ligaram pelo controle dele: desliga", r.startswith("Desliguei") and mandou == [(i, False)], (r, mandou))
    passa(120); cai[0] = True
    r = toca(i); ok("sem internet: avisa e nao mexe", r == "ERRO Sem internet." and not mandou, (r, mandou))
    cai[0] = False; passa(120)
    r = toca(i); ok("volta a funcionar", r.startswith("Liguei") and casa[i], (r, mandou))
ok("um ar nao mexe no outro", casa == {"s": True, "q": True}, casa)
g._alternando["ar:s"].acquire()
ok("um pedido de cada vez no mesmo ar", "anterior" in toca("s") and not mandou)
ok("e o outro continua livre", toca("q").startswith("Desliguei"))
print("\nFALHAS: %s" % falhas if falhas else "\nTUDO CERTO")
sys.exit(1 if falhas else 0)
