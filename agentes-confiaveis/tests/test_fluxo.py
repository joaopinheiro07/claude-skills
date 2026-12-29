import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from fluxo import AcaoIncerta, Defeito, Fluxo, Resultado  # noqa: E402

A = Defeito("FONTE_INEXISTENTE", "par. 1", "trocar a fonte")
B = Defeito("SEM_FONTE", "par. 2", "citar ou remover")


def roteiro(*resultados):
    fila = list(resultados)
    return lambda texto: fila.pop(0)


def gerador(chamadas):
    def gerar(anterior, defeitos):
        chamadas.append((anterior, defeitos))
        return f"rascunho {len(chamadas)}"
    return gerar


def test_repara_com_rascunho_e_defeitos_anteriores(tmp_path):
    f, chamadas = Fluxo(tmp_path), []
    fim = f.reparar("r", gerador(chamadas), roteiro(Resultado([A]), Resultado()))
    assert fim.status == "pronto" and f.aprovado("r")
    assert chamadas == [(None, []), ("rascunho 1", [A])]


def test_limite_nao_aprova_o_ultimo_rascunho(tmp_path):
    f = Fluxo(tmp_path)
    fim = f.reparar("r", gerador([]), roteiro(Resultado([A]), Resultado([B])), max_tentativas=2)
    assert (fim.status, fim.defeitos) == ("esgotado", [B])
    assert not f.aprovado("r")


def test_para_quando_os_defeitos_se_repetem(tmp_path):
    f, chamadas = Fluxo(tmp_path), []
    fim = f.reparar("r", gerador(chamadas), lambda t: Resultado([A]), max_tentativas=9)
    assert fim.status == "esgotado" and len(chamadas) == 2
    # Chamar de novo, mesmo após reiniciar, não gasta outra tentativa.
    assert Fluxo(tmp_path).reparar("r", gerador(chamadas), None, max_tentativas=9).status == "esgotado"
    assert len(chamadas) == 2


def test_bloqueio_para_e_depois_retoma(tmp_path):
    f, chamadas = Fluxo(tmp_path), []
    fim = f.reparar("r", gerador(chamadas), roteiro(Resultado(bloqueio="sem acesso")))
    assert (fim.status, fim.motivo) == ("bloqueado", "sem acesso")
    assert not f.aprovado("r")
    assert f.reparar("r", gerador(chamadas), roteiro(Resultado())).status == "pronto"


def test_queda_conserva_o_limite(tmp_path):
    def cai(anterior, defeitos):
        raise OSError("caiu")

    with pytest.raises(OSError):
        Fluxo(tmp_path).reparar("r", cai, None, max_tentativas=1)
    assert Fluxo(tmp_path).reparar("r", cai, None, max_tentativas=1).status == "esgotado"


def test_mudanca_invalida_so_quem_depende(tmp_path):
    f = Fluxo(tmp_path)
    f.registrar("favor", "x")
    f.registrar("contra", "y")
    f.reparar("sintese", gerador([]), roteiro(Resultado()), depende_de=["favor", "contra"])
    f.registrar("final", "z", depende_de=["sintese"])
    f.registrar("favor", "x novo")
    assert f.atual("contra")
    assert not f.aprovado("sintese") and not f.atual("final")
    with pytest.raises(ValueError):
        f.registrar("outro", "w", depende_de=["sintese"])
    chamadas = []
    fim = f.reparar("sintese", gerador(chamadas), roteiro(Resultado()), depende_de=["favor", "contra"])
    assert fim.status == "pronto" and len(chamadas) == 1


def test_entrada_que_muda_durante_a_verificacao_nao_aprova(tmp_path):
    f = Fluxo(tmp_path)
    f.registrar("base", "1")

    def avaliar(texto):
        f.registrar("base", "2")
        return Resultado()

    with pytest.raises(RuntimeError):
        f.reparar("r", gerador([]), avaliar, depende_de=["base"])
    assert not f.aprovado("r")


def test_conteudo_igual_nao_cria_versao(tmp_path):
    f = Fluxo(tmp_path)
    assert f.registrar("a", "x\r\ny") == f.registrar("a", "x\r\ny") == 1


def test_acao_externa_nao_se_repete(tmp_path):
    envios = []
    assert Fluxo(tmp_path).acao_externa("envio-1", lambda: envios.append(1))
    assert not Fluxo(tmp_path).acao_externa("envio-1", lambda: envios.append(1))
    assert envios == [1]


def test_acao_interrompida_exige_consulta(tmp_path):
    envios = []

    def envia_e_cai():
        envios.append(1)
        raise TimeoutError

    with pytest.raises(TimeoutError):
        Fluxo(tmp_path).acao_externa("e", envia_e_cai)
    with pytest.raises(AcaoIncerta):
        Fluxo(tmp_path).acao_externa("e", envia_e_cai)
    assert not Fluxo(tmp_path).acao_externa("e", envia_e_cai, consultar=lambda: True)
    assert envios == [1]


def test_nome_nao_sai_da_pasta(tmp_path):
    with pytest.raises(ValueError):
        Fluxo(tmp_path).registrar("../fora", "x")
