#!/usr/bin/env python3
"""Cria regulamentos fictícios com gabarito conhecido, para testar e demonstrar a skill.

    python gerar_exemplo.py exemplo/ --n 20 --semente 1
"""
import argparse
import json
import random
from pathlib import Path

from docx import Document
from docx.shared import Pt

from filtros import cnpj, data_br, data_extenso, extenso, moeda, pct

# (condição em Python sobre o registro, regra equivalente em Jinja, texto)
CLAUSULAS = [
    (None, None, "h1:REGULAMENTO DO {nome_up}"),
    (None, None, "h2:CAPÍTULO I - DO FUNDO"),
    (None, None, "art:O **{nome}**, inscrito no CNPJ sob o nº {cnpj}, é um fundo de investimento regido por este Regulamento e pela legislação aplicável."),
    (lambda r: r["condominio"] == "aberto", 'condominio == "aberto"', "art:O FUNDO é constituído sob a forma de condomínio aberto, sendo admitido o resgate de cotas a qualquer tempo."),
    (lambda r: r["condominio"] == "fechado", 'condominio == "fechado"', "art:O FUNDO é constituído sob a forma de condomínio fechado, não sendo admitido o resgate de cotas antes do encerramento."),
    (None, None, "h2:CAPÍTULO II - DOS PRESTADORES DE SERVIÇO"),
    (None, None, "art:A administração do FUNDO é exercida por {administrador}, doravante denominada ADMINISTRADORA."),
    (None, None, "art:A gestão da carteira do FUNDO é exercida por {gestor}, doravante denominada GESTORA."),
    (None, None, "h2:CAPÍTULO III - DA REMUNERAÇÃO"),
    (None, None, "art:Pela prestação dos serviços, o FUNDO pagará taxa de administração de {taxa_adm} ao ano sobre o patrimônio líquido."),
    (lambda r: r["tem_performance"], "tem_performance", "art:O FUNDO pagará à GESTORA taxa de performance de {taxa_perf} sobre a rentabilidade que exceder a variação do {benchmark}."),
    (lambda r: r["tem_performance"], "tem_performance", "p:Parágrafo único. A taxa de performance será apurada semestralmente e paga até o quinto dia útil do período subsequente."),
    (None, None, "h2:CAPÍTULO IV - DAS COTAS"),
    (None, None, "art:O valor mínimo de aplicação inicial é de {minimo}."),
    (None, None, "art:O pagamento do resgate ocorrerá em até {prazo} ({prazo_ext}) dias contados da solicitação."),
    (lambda r: r["investidor_exterior"], "investidor_exterior", "art:É admitida a participação de investidores não residentes, observada a regulamentação aplicável às aplicações de investidor do exterior."),
    (lambda r: r["publico"] == "profissional", 'publico == "profissional"', "art:O FUNDO destina-se exclusivamente a investidores profissionais, ficando dispensada a elaboração de lâmina de informações essenciais."),
    (None, None, "tab:"),
    (None, None, "h2:CAPÍTULO V - DISPOSIÇÕES GERAIS"),
    (None, None, "art:As demonstrações contábeis serão auditadas anualmente por auditor independente, no prazo de 90 dias do encerramento do exercício."),
    (lambda r: r["taxa_saida"] > 0, "taxa_saida > 0", "art:Será cobrada taxa de saída de {taxa_saida} sobre o valor resgatado antes do prazo de carência."),
    (None, None, "art:Fica eleito o foro da Comarca de São Paulo para dirimir questões oriundas deste Regulamento."),
    (None, None, "p:São Paulo, {data_ext}."),
]
VARIAVEIS = {"nome", "cnpj", "administrador", "gestor", "taxa_adm", "taxa_performance",
             "benchmark", "aplicacao_minima", "prazo_resgate", "taxa_saida", "data_inicio"}
REGRAS = {j for _, j, _ in CLAUSULAS if j}


def registros(n, rnd):
    a = "Aurora Ipê Jacarandá Mirante Cedro Horizonte Farol Atlântico Serra Pampa Orion Vega".split()
    b = "Multimercado|Renda Fixa|Ações|Crédito Privado".split("|")
    adm = ["Alvorada DTVM S.A.", "Corcovado Serviços Fiduciários Ltda.", "Meridiano DTVM Ltda."]
    ges = ["Tucano Gestão de Recursos Ltda.", "Araucária Asset", "Quartzo Capital S.A.", "Lume Investimentos"]
    out = []
    for i in range(n):
        perf = rnd.random() < .5
        out.append({
            "nome": f"{a[i % 12]} {b[(i // 12 + i) % 4]} Fundo de Investimento {'' if i < 48 else i}".strip(),
            "cnpj": "".join(str(rnd.randint(0, 9)) for _ in range(14)),
            "administrador": rnd.choice(adm), "gestor": rnd.choice(ges),
            "taxa_adm": rnd.choice([.5, .75, 1.0, 1.5, 1.8, 2.0]),
            "tem_performance": perf, "taxa_performance": rnd.choice([10.0, 15.0, 20.0]) if perf else None,
            "benchmark": rnd.choice(["CDI", "Ibovespa", "IPCA"]),
            "aplicacao_minima": rnd.choice([100.0, 1000.0, 5000.0, 25000.0, 1000000.0]),
            "prazo_resgate": rnd.choice([1, 5, 30, 60, 90]),
            "condominio": rnd.choice(["aberto", "fechado"]),
            "investidor_exterior": rnd.random() < .4,
            "publico": rnd.choice(["geral", "qualificado", "profissional"]),
            "taxa_saida": rnd.choice([0.0, 0.0, 5.0, 10.0]),
            "data_inicio": f"2026-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}"})
    return out


def escrever(r, caminho):
    v = {"nome": r["nome"], "nome_up": r["nome"].upper(), "cnpj": cnpj(r["cnpj"]),
         "administrador": r["administrador"], "gestor": r["gestor"], "taxa_adm": pct(r["taxa_adm"]),
         "taxa_perf": pct(r["taxa_performance"] or 0, 0), "benchmark": r["benchmark"],
         "minimo": moeda(r["aplicacao_minima"]), "prazo": r["prazo_resgate"],
         "prazo_ext": extenso(r["prazo_resgate"]), "taxa_saida": pct(r["taxa_saida"]),
         "data_ext": data_extenso(r["data_inicio"])}
    d = Document()
    d.styles["Normal"].font.name = "Calibri"
    d.styles["Normal"].font.size = Pt(11)
    d.sections[0].header.paragraphs[0].text = r["nome"]
    d.sections[0].footer.paragraphs[0].text = f"Vigente a partir de {data_br(r['data_inicio'])}"
    art = 0
    for cond, _, txt in CLAUSULAS:
        if cond and not cond(r):
            continue
        tipo, _, txt = txt.partition(":")
        if tipo in ("h1", "h2"):
            d.add_heading(txt.format(**v), int(tipo[1]))
        elif tipo == "tab":
            t = d.add_table(rows=0, cols=2, style="Table Grid")
            for k, x in (("Taxa de administração", v["taxa_adm"]), ("Aplicação mínima", v["minimo"])):
                c = t.add_row().cells
                c[0].text, c[1].text = k, x
        else:
            p = d.add_paragraph()
            if tipo == "art":
                art += 1
                p.add_run(f"Art. {art}{'º' if art < 10 else ''} ").bold = True
            for i, s in enumerate(txt.format(**v).split("**")):
                p.add_run(s).bold = i % 2 == 1
    d.save(str(caminho))


def gerar(destino, n=20, semente=1, sujeira=True):
    """Com `sujeira`, um documento sai com taxa diferente do cadastro e outro editado à mão."""
    rnd = random.Random(semente)
    destino = Path(destino)
    (destino / "documentos").mkdir(parents=True, exist_ok=True)
    regs, dados = registros(n, rnd), {}
    sujo = {}
    for i, r in enumerate(regs):
        nome = f"regulamento_{i + 1:02d}.docx"
        dados[nome] = dict(r)
        usado = dict(r)
        if sujeira and i == 2:
            usado["taxa_adm"] = 3.25
            sujo["divergencia"] = nome
        escrever(usado, destino / "documentos" / nome)
        if sujeira and i == 4:
            c = destino / "documentos" / nome
            d = Document(str(c))
            for p in d.paragraphs:
                for run in p.runs:
                    run.text = run.text.replace("auditadas anualmente", "auditadas semestralmente")
            d.save(str(c))
            sujo["edicao"] = nome
    (destino / "dados.json").write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    return sujo


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("destino")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--semente", type=int, default=1)
    a = ap.parse_args()
    gerar(a.destino, a.n, a.semente)
    print("Exemplo criado em", a.destino)
