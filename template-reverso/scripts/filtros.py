"""Formatos brasileiros usados nas tags do template. Registre no seu motor:

    from filtros import registrar
    registrar(jinja_env)
"""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

MESES = ("janeiro fevereiro março abril maio junho julho agosto setembro "
         "outubro novembro dezembro").split()
_UN = ("zero um dois três quatro cinco seis sete oito nove dez onze doze treze quatorze "
       "quinze dezesseis dezessete dezoito dezenove").split()
_DZ = "_ _ vinte trinta quarenta cinquenta sessenta setenta oitenta noventa".split()
_CT = ("_ cento duzentos trezentos quatrocentos quinhentos seiscentos setecentos "
       "oitocentos novecentos").split()


def _data(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def num(v, casas=2):
    q = Decimal(str(v)).quantize(Decimal(1).scaleb(-int(casas)), rounding=ROUND_HALF_UP)
    return f"{q:,.{int(casas)}f}".translate(str.maketrans(",.", ".,"))


def pct(v, casas=2):
    """2.0 -> 2,00%"""
    return num(v, casas) + "%"


def pct_fracao(v, casas=2):
    """0.02 -> 2,00%"""
    return num(Decimal(str(v)) * 100, casas) + "%"


def moeda(v):
    return "R$ " + num(v, 2)


def data_br(v):
    return _data(v).strftime("%d/%m/%Y")


def data_extenso(v):
    d = _data(v)
    return f"{'1º' if d.day == 1 else d.day} de {MESES[d.month - 1]} de {d.year}"


def cnpj(v):
    s = re.sub(r"\W", "", str(v)).upper()
    return f"{s[:2]}.{s[2:5]}.{s[5:8]}/{s[8:12]}-{s[12:]}" if len(s) == 14 else str(v)


def _ate999(n):
    if n == 100:
        return "cem"
    p = []
    if n >= 100:
        p.append(_CT[n // 100])
        n %= 100
    if n >= 20:
        p.append(_DZ[n // 10])
        n %= 10
    if n:
        p.append(_UN[n])
    return " e ".join(p)


def extenso(v):
    """Inteiros de 0 a 999.999."""
    n = int(v)
    if n == 0:
        return "zero"
    mil, resto = divmod(n, 1000)
    if not mil:
        return _ate999(resto)
    m = "mil" if mil == 1 else _ate999(mil) + " mil"
    if not resto:
        return m
    return m + (" e " if resto < 100 or resto % 100 == 0 else " ") + _ate999(resto)


FILTROS = {f.__name__: f for f in
           (num, pct, pct_fracao, moeda, data_br, data_extenso, cnpj, extenso)}


def registrar(env):
    env.filters.update(FILTROS)
    return env


def formatos(v):
    """Todas as formas plausíveis de um valor aparecer no texto: [(sufixo Jinja, texto)]."""
    if v is None or isinstance(v, (bool, list, dict)):
        return []
    out = []
    if isinstance(v, (int, float, Decimal)):
        if float(v) == int(v):
            out.append(("|int", str(int(v))))
            if 0 <= v < 1_000_000:
                out.append(("|extenso", extenso(v)))
        for c in (2, 0, 1, 3, 4):
            if round(float(v), c) != float(v):
                continue
            out.append((f"|pct({c})", pct(v, c)))
            out.append((f"|num({c})", num(v, c)))
            if 0 < abs(v) < 1:
                out.append((f"|pct_fracao({c})", pct_fracao(v, c)))
        out.append(("|moeda", moeda(v)))
    else:
        s = str(v).strip()
        if not s:
            return []
        if re.fullmatch(r"\d{4}-\d\d-\d\d([T ].*)?", s):
            try:
                out += [("|data_br", data_br(s)), ("|data_extenso", data_extenso(s))]
            except ValueError:
                pass
        if re.fullmatch(r"[0-9A-Za-z]{12}\d{2}", s):
            out.append(("|cnpj", cnpj(s)))
        out += [("", s), ("|upper", s.upper())]
    vistos, uniq = set(), []
    for suf, t in out:
        if t not in vistos:
            vistos.add(t)
            uniq.append((suf, t))
    return uniq
