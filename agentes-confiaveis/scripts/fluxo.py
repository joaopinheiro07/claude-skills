"""Estado, versões e loop de reparo para fluxos com agentes. Só biblioteca padrão.

Seguro para threads em um processo. Não use a mesma pasta em vários processos.
"""
import json
import os
import re
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Defeito:
    codigo: str
    local: str
    acao: str


@dataclass
class Resultado:
    """Veredito do verificador. Sem defeitos e sem bloqueio, passou."""
    defeitos: list = field(default_factory=list)
    bloqueio: str = ""


@dataclass
class Fim:
    status: str  # pronto | bloqueado | esgotado
    motivo: str = ""
    defeitos: list = field(default_factory=list)


class AcaoIncerta(RuntimeError):
    """A ação começou e não se sabe se terminou. Confira antes de repetir."""


class Fluxo:
    def __init__(self, pasta):
        self.pasta = Path(pasta)
        self.pasta.mkdir(parents=True, exist_ok=True)
        self._arquivo = self.pasta / "estado.json"
        self._trava = threading.RLock()
        self._acoes_em_curso = set()
        self.estado = {"artefatos": {}, "loops": {}, "acoes": {}}
        if self._arquivo.exists():
            self.estado = json.loads(self._arquivo.read_text(encoding="utf-8"))

    @staticmethod
    def _gravar(caminho, texto):
        # Troca atômica: uma queda no meio não deixa arquivo pela metade.
        temporario = caminho.with_name(caminho.name + ".tmp")
        with open(temporario, "w", encoding="utf-8", newline="") as arq:
            arq.write(texto)
            arq.flush()
            os.fsync(arq.fileno())
        os.replace(temporario, caminho)

    def _salvar(self):
        self._gravar(self._arquivo, json.dumps(self.estado, ensure_ascii=False, indent=2))

    # --- artefatos -------------------------------------------------------

    def _caminho(self, nome, versao):
        return self.pasta / f"{nome}.v{versao}.txt"

    def _versoes(self, nomes):
        """Versões atuais das entradas. Recusa entrada ausente ou vencida."""
        with self._trava:
            for nome in nomes:
                if not self.atual(nome):
                    raise ValueError(f"entrada ausente ou desatualizada: {nome}")
            return {n: self.estado["artefatos"][n]["versao"] for n in nomes}

    def registrar(self, nome, conteudo, depende_de=()):
        """Grava uma versão nova e devolve o número dela."""
        with self._trava:
            return self._registrar(nome, conteudo, self._versoes(depende_de))

    def _registrar(self, nome, conteudo, entradas):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", nome):
            raise ValueError(f"nome inválido: {nome!r}")
        if nome in entradas:
            raise ValueError("um artefato não pode depender dele mesmo")
        with self._trava:
            antigo = self.estado["artefatos"].get(nome)
            if antigo and antigo["entradas"] == entradas and self.ler(nome) == conteudo:
                return antigo["versao"]
            versao = antigo["versao"] + 1 if antigo else 1
            self._gravar(self._caminho(nome, versao), conteudo)
            self.estado["artefatos"][nome] = {
                "versao": versao, "entradas": entradas, "aprovado": False,
            }
            self._salvar()
            return versao

    def ler(self, nome):
        with self._trava:
            versao = self.estado["artefatos"][nome]["versao"]
            with open(self._caminho(nome, versao), encoding="utf-8", newline="") as arq:
                return arq.read()

    def atual(self, nome):
        """Existe e foi feito com a versão atual de todas as entradas."""
        with self._trava:
            artefato = self.estado["artefatos"].get(nome)
            return artefato is not None and all(
                self.atual(n) and self.estado["artefatos"][n]["versao"] == v
                for n, v in artefato["entradas"].items()
            )

    def aprovado(self, nome):
        """Passou na verificação e nada mudou desde então."""
        with self._trava:
            return self.atual(nome) and self.estado["artefatos"][nome]["aprovado"]

    # --- loop ------------------------------------------------------------

    def reparar(self, nome, gerar, avaliar, depende_de=(), max_tentativas=3):
        """gerar(anterior, defeitos) -> texto; avaliar(texto) -> Resultado.

        Retoma de onde parou. O limite só zera quando uma entrada muda.
        """
        if max_tentativas < 1:
            raise ValueError("max_tentativas deve ser pelo menos 1")
        with self._trava:
            entradas = self._versoes(depende_de)
            loop = self.estado["loops"].get(nome)
            if loop is None or loop["entradas"] != entradas:
                loop = {"entradas": entradas, "tentativas": 0, "defeitos": [], "parado": False}
                self.estado["loops"][nome] = loop
            elif self.aprovado(nome):
                return Fim("pronto")

        while True:
            defeitos = [Defeito(**d) for d in loop["defeitos"]]
            if loop["parado"]:
                return Fim("esgotado", "os mesmos defeitos voltaram", defeitos)
            if loop["tentativas"] >= max_tentativas:
                return Fim("esgotado", "limite de tentativas", defeitos)

            with self._trava:
                # Conta antes de gerar: tentativa interrompida também gastou.
                loop["tentativas"] += 1
                self._salvar()
                anterior = self.ler(nome) if nome in self.estado["artefatos"] else None

            texto = gerar(anterior, defeitos)
            versao = self._registrar(nome, texto, entradas)
            resultado = avaliar(texto)
            passou = not resultado.defeitos and not resultado.bloqueio

            with self._trava:
                artefato = self.estado["artefatos"][nome]
                if artefato["versao"] != versao or not self.atual(nome):
                    raise RuntimeError(f"{nome} ou uma entrada mudou durante a verificação")
                artefato["aprovado"] = passou
                loop["parado"] = bool(resultado.defeitos) and not resultado.bloqueio and (
                    set(resultado.defeitos) == set(defeitos)
                )
                loop["defeitos"] = [asdict(d) for d in resultado.defeitos]
                self._salvar()

            if passou:
                return Fim("pronto")
            if resultado.bloqueio:
                return Fim("bloqueado", resultado.bloqueio, list(resultado.defeitos))

    # --- ação externa ----------------------------------------------------

    def acao_externa(self, id_acao, executar, consultar=None):
        """Executa uma vez por id. Devolve True se executou agora.

        consultar() diz se a ação já aconteceu no destino: True, False ou None
        (não sei). É usada quando uma execução anterior parou no meio.
        """
        with self._trava:
            if id_acao in self._acoes_em_curso:
                raise AcaoIncerta(f"{id_acao}: já está em execução")
            situacao = self.estado["acoes"].get(id_acao)
            if situacao == "concluida":
                return False
            self._acoes_em_curso.add(id_acao)
        try:
            if situacao == "iniciada":
                aconteceu = consultar() if consultar else None
                if aconteceu is None:
                    raise AcaoIncerta(f"{id_acao}: começou antes e não há confirmação")
                if aconteceu:
                    self._marcar(id_acao, "concluida")
                    return False
            self._marcar(id_acao, "iniciada")
            executar()
            self._marcar(id_acao, "concluida")
            return True
        finally:
            with self._trava:
                self._acoes_em_curso.discard(id_acao)

    def _marcar(self, id_acao, situacao):
        with self._trava:
            self.estado["acoes"][id_acao] = situacao
            self._salvar()
