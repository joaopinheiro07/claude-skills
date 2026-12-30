import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PACOTE = Path(__file__).parents[1]
MAPPING = "opensearch/m.json"


class Projeto:
    def __init__(self, raiz):
        self.raiz = raiz
        for pasta in (".claude", "opensearch"):
            shutil.copytree(PACOTE / pasta, raiz / pasta)
        self.git("init", "-q")
        self.mapping({"legado": {"type": "keyword"}})
        self.commit()

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t",
                        "-c", "commit.gpgsign=false", *args], cwd=self.raiz, check=True)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "x")

    def mapping(self, campos):
        (self.raiz / MAPPING).write_text(json.dumps({"mappings": {"properties": campos}}))

    def config(self, **valores):
        caminho = self.raiz / ".claude/hooks/validar_campos.json"
        caminho.write_text(json.dumps({**json.loads(caminho.read_text()), **valores}))

    def rodar(self, *args, entrada=None):
        return subprocess.run(
            [sys.executable, str(self.raiz / ".claude/hooks/validar_campos.py"), *args],
            cwd=self.raiz, input=entrada, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8")

    def hook(self, sessao="s", ativo=False):
        r = self.rodar("--hook", entrada=json.dumps(
            {"session_id": sessao, "cwd": str(self.raiz), "stop_hook_active": ativo}))
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout) if r.stdout else {}


@pytest.fixture
def p(tmp_path):
    raiz = tmp_path / "repo"
    raiz.mkdir()
    return Projeto(raiz)


def test_consulta_sugere_parecidos(p):
    r = p.rodar("customerId", "pedido.criadoEm")
    assert r.returncode == 1
    assert "cliente_id" in r.stdout and "pedido.criado_em" in r.stdout
    assert p.rodar("status", "metadados.qualquer").returncode == 0


def test_hook_fica_quieto_sem_campo_novo(p):
    assert p.hook() == {}


def test_hook_barra_uma_vez_por_sessao(p):
    p.mapping({"legado": {"type": "keyword"}, "cor": {"type": "keyword"}})
    primeira = p.hook("a")
    assert primeira["decision"] == "block"
    assert "'cor'" in primeira["reason"] and "legado" not in primeira["reason"]
    assert "systemMessage" in p.hook("a", ativo=True)
    assert p.hook("b")["decision"] == "block"


def test_conta_objetos_e_subcampos(p):
    p.mapping({"a": {"type": "text", "fields": {"keyword": {"type": "keyword"}}},
               "b": {"properties": {"c": {"type": "long"}}}})
    assert "Uso: 6 de 1000, iria para cerca de 10." in p.rodar().stdout


def test_passa_do_limite(p):
    p.config(limite=7)
    assert "Passa do limite" in p.rodar("campo_novo").stdout


def test_base_enxerga_o_que_ja_foi_commitado(p):
    p.git("branch", "antes")
    p.mapping({"cor": {"type": "keyword"}})
    p.commit()
    assert p.rodar().returncode == 0
    assert p.rodar("--base", "antes").returncode == 1


def test_nome_no_codigo_em_arquivo_nao_versionado(p):
    p.config(codigo=[{"arquivos": "src/**/*.cs", "regex": r'JsonPropertyName\("([^"]+)"\)'}])
    (p.raiz / "src").mkdir()
    (p.raiz / "src/Ação.cs").write_text('[JsonPropertyName("cor")]', encoding="utf-8")
    assert "'cor' (src/Ação.cs)" in p.rodar().stdout


def test_catalogo_ausente_nao_passa_em_silencio(p):
    (p.raiz / "opensearch/campos.csv").unlink()
    assert p.rodar().returncode == 2
    assert "não rodou" in p.hook()["reason"]


def test_catalogo_no_formato_do_get_mapping(p):
    (p.raiz / "cat.json").write_text(json.dumps(
        {"pedidos-1": {"mappings": {"properties": {"b": {"properties": {"c": {"type": "long"}}}}}}}))
    p.config(catalogo="cat.json")
    r = p.rodar("b.c")
    assert r.returncode == 0 and "pedidos-1: 2 de 1000" in r.stdout
