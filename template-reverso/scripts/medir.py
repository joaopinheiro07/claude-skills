#!/usr/bin/env python3
"""Mede a skill onde importa: aprende com N documentos e gera documentos de fundos nunca vistos."""
import argparse
import random
import statistics as st
import tempfile
from pathlib import Path

from descobrir import _achatar, conferir, descobrir
from gerar_exemplo import escrever, gerar, registros


def medir(n, semente, novos=30):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        gerar(tmp, n, semente)
        rel = descobrir(tmp / "documentos", tmp / "dados.json", tmp / "saida")
        teste = tmp / "teste"
        teste.mkdir()
        dados = {}
        for i, r in enumerate(registros(novos, random.Random(10_000 + semente))):
            escrever(r, teste / f"{i}.docx")
            dados[f"{i}.docx"] = _achatar(r)
        arqs = sorted(teste.glob("*.docx"))
        rec = conferir(tmp / "saida" / "template.docx", None, dados, arqs)
        erros = {x["erro"] for x in rec.values() if x.get("erro")}
        return (sum(x["iguais"] for x in rec.values()) / sum(x["total"] for x in rec.values()),
                sum(x["iguais"] == x["total"] for x in rec.values()) / novos,
                len(rel["desconhecidas"]), erros, rel, rec)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tamanhos", type=int, nargs="+", default=[5, 10, 20, 40])
    ap.add_argument("--sementes", type=int, default=8)
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    print("| Documentos usados | Blocos certos em fundos novos | Documentos 100% iguais | Pior caso |")
    print("|---|---|---|---|")
    for n in a.tamanhos:
        rs = [medir(n, s) for s in range(1, a.sementes + 1)]
        print(f"| {n} | {st.mean(r[0] for r in rs):.1%} | {st.mean(r[1] for r in rs):.0%} "
              f"| {min(r[1] for r in rs):.0%} |", flush=True)
        for s, r in enumerate(rs, 1):
            if a.v and r[1] < 1 or r[3]:
                print("  semente", s, f"{r[1]:.0%}", r[3], "desc", r[2],
                      [(c["regra"], c["confianca"], c["alternativas"]) for c in r[4]["condicionais"]],
                      [d for x in r[5].values() for d in x["diferencas"]][:1])
