import csv
import json
import sys
from pathlib import Path

import pytest
from docx import Document

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from descobrir import descobrir  # noqa: E402
from filtros import data_extenso, extenso, moeda, pct, pct_fracao  # noqa: E402
from gerar_exemplo import REGRAS, VARIAVEIS, gerar  # noqa: E402
from medir import medir  # noqa: E402


@pytest.fixture(scope="module")
def caso(tmp_path_factory):
    d = tmp_path_factory.mktemp("ex")
    return d, gerar(d, 20, 1), descobrir(d / "documentos", d / "dados.json", d / "saida")


def docs(pasta, textos):
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, ps in textos.items():
        d = Document()
        for p in ps:
            d.add_paragraph(p)
        d.save(str(pasta / nome))


def test_filtros():
    assert pct(2) == "2,00%" and pct_fracao(0.015) == "1,50%"
    assert moeda(1234567.5) == "R$ 1.234.567,50"
    assert data_extenso("2026-03-01") == "1º de março de 2026"
    assert [extenso(n) for n in (0, 21, 100, 180, 1000, 1250, 2300, 30005)] == [
        "zero", "vinte e um", "cem", "cento e oitenta", "mil", "mil duzentos e cinquenta",
        "dois mil e trezentos", "trinta mil e cinco"]


def test_acha_variaveis_e_regras(caso):
    _, _, rel = caso
    assert VARIAVEIS <= {v["variavel"] for v in rel["variaveis"]}
    assert REGRAS <= {c["regra"] for c in rel["condicionais"]}
    assert not rel["desconhecidas"]


def test_aponta_divergencia_e_edicao_manual(caso):
    _, sujo, rel = caso
    assert [(x["documento"], x["variavel"]) for x in rel["divergencias"]] == [(sujo["divergencia"], "taxa_adm")]
    assert [x["documento"] for x in rel["edicoes_manuais"]] == [sujo["edicao"]]


@pytest.mark.parametrize("semente", [2, 3])
def test_generaliza_para_fundos_novos(semente):
    assert medir(20, semente)[1] == 1.0


def test_variavel_fora_do_cadastro_vira_pergunta(caso, tmp_path):
    d = caso[0]
    dados = {k: {a: b for a, b in v.items() if a != "gestor"}
             for k, v in json.loads((d / "dados.json").read_text()).items()}
    (tmp_path / "d.json").write_text(json.dumps(dados))
    rel = descobrir(d / "documentos", tmp_path / "d.json", tmp_path / "s")
    assert len(rel["desconhecidas"]) == 1
    assert "por" in rel["desconhecidas"][0]["contexto"]


def test_csv_e_decisoes(caso, tmp_path):
    d = caso[0]
    dados = json.loads((d / "dados.json").read_text())
    with open(tmp_path / "d.csv", "w", newline="") as f:
        w = csv.DictWriter(f, ["arquivo", *next(iter(dados.values()))], delimiter=";")
        w.writeheader()
        for k, v in dados.items():
            w.writerow({"arquivo": k, **{a: "" if b is None else b for a, b in v.items()}})
    rel = descobrir(d / "documentos", tmp_path / "d.csv", tmp_path / "s",
                    {"condicoes": {"C1": 'condominio in ["aberto"]'}})
    assert rel["condicionais"][0]["confianca"] == "confirmada"
    assert 'condominio in ["aberto"]' in "\n".join(
        p.text for p in Document(str(tmp_path / "s" / "template.docx")).paragraphs)
    assert {v["variavel"] for v in rel["variaveis"]} >= VARIAVEIS


def test_valor_fixo_que_bate_com_cadastro(tmp_path):
    nomes = ["Alfa", "Beta", "Gama", "Delta"]
    docs(tmp_path / "d", {f"{n}.docx": [f"Fundo {n} de Investimento.", "O índice adotado é o IBrX-100."]
                          for n in nomes})
    (tmp_path / "d.json").write_text(json.dumps(
        {f"{n}.docx": {"nome": n, "indice": "IBrX-100"} for n in nomes}))
    rel = descobrir(tmp_path / "d", tmp_path / "d.json", tmp_path / "s")
    assert [v["variavel"] for v in rel["valores_fixos"]] == ["indice"]
    rel = descobrir(tmp_path / "d", tmp_path / "d.json", tmp_path / "s", {"confirmar_variaveis": ["indice"]})
    assert "indice" in {v["variavel"] for v in rel["variaveis"]}


def test_caracteres_xml_e_dados_aninhados(tmp_path):
    g = ["P&D Capital", "A<B Asset", "Lume & Filhos", "Orla"]
    docs(tmp_path / "d", {f"{i}.docx": [f"A gestão cabe a {x}, na forma da lei."] for i, x in enumerate(g)})
    (tmp_path / "d.json").write_text(json.dumps({f"{i}.docx": {"gestor": {"nome": x}} for i, x in enumerate(g)}))
    rel = descobrir(tmp_path / "d", tmp_path / "d.json", tmp_path / "s")
    assert rel["variaveis"][0]["tag"] == "{{ gestor.nome }}"
    assert all(r["iguais"] == r["total"] for r in rel["reconstrucao"].values())


def test_sem_cadastro(caso, tmp_path):
    rel = descobrir(caso[0] / "documentos", None, tmp_path / "s")
    assert rel["desconhecidas"] and not rel["variaveis"]


def test_poucos_documentos(tmp_path):
    docs(tmp_path / "d", {"a.docx": ["x"]})
    with pytest.raises(SystemExit):
        descobrir(tmp_path / "d", None, tmp_path / "s")
