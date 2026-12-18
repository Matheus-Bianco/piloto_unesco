# -*- coding: utf-8 -*-
"""
ETL Escolas com Tempo Integral - conta ESCOLAS (nao matriculas) com oferta de
tempo integral, por rede, ano, etapa e municipio.

Gera dados/4_1_escolas_integral.json, usado pela Visao por Redes:
  - por_rede       -> incorporado ao 4_1_redes.json pelo etl_redes.py (visao estadual)
  - por_municipio  -> lido pelo frontend quando ha filtro de CRE ou municipio

Criterios (por escola ativa, no ano):
  esc_int    = escola com ao menos 1 matricula em tempo integral
               (QT_MAT_INF_INT + QT_MAT_FUND_INT + QT_MAT_MED_INT > 0)
  esc_int25  = escola em que 25% ou mais das matriculas de Infantil, Fundamental
               e Medio estao em tempo integral
  Por etapa (infantil, fund_ai, fund_af, medio):
  esc_of_X    = escolas que ofertam a etapa (matricula > 0)
  esc_int_X   = escolas com ao menos 1 matricula integral na etapa
  esc_int25_X = escolas com 25% ou mais das matriculas da etapa em tempo integral

Mesmo universo do etl_censo_escolar.py: RS, escolas em atividade, todas as redes.
Fonte: Microdados do Censo Escolar (INEP) 2010-2024 + Tabelas 2025.

Rodar ANTES do etl_redes.py.
"""
import sys, io

# --- caminhos portateis (repo Git + bases locais) ---
from paths import BASE, OUT_DIR, PAINEL_DIR, BASES_DIR, BASES_BASICAS  # noqa: E402

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

import pandas as pd
import json, os, glob, time, datetime

MICRO_DIR = os.path.join(BASE, "00. Bases de Dados", "01. Acesso e Matrículas (Censo Escolar_2010_2025)", "01. extrações_2010_2025")

CO_UF_RS = 43
DEP_MAP = {1: "Federal", 2: "Estadual", 3: "Municipal", 4: "Privada"}
LIMIAR = 0.25

COLS_ID = ["CO_UF", "CO_MUNICIPIO", "CO_ENTIDADE", "TP_DEPENDENCIA", "TP_SITUACAO_FUNCIONAMENTO"]
COLS_MAT = ["QT_MAT_INF", "QT_MAT_FUND", "QT_MAT_FUND_AI", "QT_MAT_FUND_AF", "QT_MAT_MED"]
COLS_INT = ["QT_MAT_INF_INT", "QT_MAT_FUND_INT", "QT_MAT_FUND_AI_INT", "QT_MAT_FUND_AF_INT", "QT_MAT_MED_INT"]

# sufixo da etapa -> (coluna de matricula, coluna de matricula integral)
ETAPAS = {
    "infantil": ("QT_MAT_INF", "QT_MAT_INF_INT"),
    "fund_ai": ("QT_MAT_FUND_AI", "QT_MAT_FUND_AI_INT"),
    "fund_af": ("QT_MAT_FUND_AF", "QT_MAT_FUND_AF_INT"),
    "medio": ("QT_MAT_MED", "QT_MAT_MED_INT"),
}

# Ordem dos valores nos vetores de por_municipio
CAMPOS = ["esc_int", "esc_int25"]
for _suf in ETAPAS:
    CAMPOS += [f"esc_of_{_suf}", f"esc_int_{_suf}", f"esc_int25_{_suf}"]


def ler_ano(ano: int) -> pd.DataFrame:
    """Le um ano (RS, escolas ativas, todas as redes) so com as colunas necessarias."""
    t0 = time.time()
    if ano == 2025:
        f_escola = os.path.join(MICRO_DIR, "Tabela_Escola_2025.csv")
        f_mat = os.path.join(MICRO_DIR, "Tabela_Matricula_2025.csv")
        if not (os.path.exists(f_escola) and os.path.exists(f_mat)):
            print("  [AVISO] Tabelas 2025 ausentes")
            return pd.DataFrame()
        df_e = pd.read_csv(f_escola, sep=";", encoding="latin-1", usecols=COLS_ID)
        df_e = df_e[(df_e["CO_UF"] == CO_UF_RS) & (df_e["TP_SITUACAO_FUNCIONAMENTO"] == 1)]
        h = pd.read_csv(f_mat, sep=";", encoding="latin-1", nrows=0)
        use = ["CO_ENTIDADE"] + [c for c in COLS_MAT + COLS_INT if c in h.columns]
        df_m = pd.read_csv(f_mat, sep=";", encoding="latin-1", usecols=use)
        df = df_e.merge(df_m, on="CO_ENTIDADE", how="inner")
    else:
        matches = glob.glob(os.path.join(MICRO_DIR, f"microdados_ed_basica_{ano}.*"))
        if not matches:
            print(f"  [AVISO] Microdados {ano} ausentes")
            return pd.DataFrame()
        h = pd.read_csv(matches[0], sep=";", encoding="latin-1", nrows=0)
        use = [c for c in COLS_ID + COLS_MAT + COLS_INT if c in h.columns]
        df = pd.read_csv(matches[0], sep=";", encoding="latin-1", usecols=use)
        df = df[(df["CO_UF"] == CO_UF_RS) & (df["TP_SITUACAO_FUNCIONAMENTO"] == 1)]

    faltam = [c for c in COLS_INT if c not in df.columns]
    if faltam:
        print(f"  [AVISO] {ano}: sem colunas de tempo integral {faltam} - ano ignorado")
        return pd.DataFrame()
    for c in COLS_MAT + COLS_INT:
        df[c] = df[c].fillna(0).astype(int)
    print(f"  {ano}: {len(df)} escolas ({time.time() - t0:.1f}s)")
    return df


def marcar(df: pd.DataFrame) -> pd.DataFrame:
    """Cria uma coluna 0/1 por campo de CAMPOS."""
    out = df[["CO_MUNICIPIO", "TP_DEPENDENCIA"]].copy()
    int_tot = df["QT_MAT_INF_INT"] + df["QT_MAT_FUND_INT"] + df["QT_MAT_MED_INT"]
    reg_tot = df["QT_MAT_INF"] + df["QT_MAT_FUND"] + df["QT_MAT_MED"]
    out["esc_int"] = (int_tot > 0).astype(int)
    out["esc_int25"] = ((int_tot > 0) & (int_tot >= LIMIAR * reg_tot)).astype(int)
    for suf, (c_mat, c_int) in ETAPAS.items():
        out[f"esc_of_{suf}"] = (df[c_mat] > 0).astype(int)
        out[f"esc_int_{suf}"] = (df[c_int] > 0).astype(int)
        out[f"esc_int25_{suf}"] = ((df[c_int] > 0) & (df[c_int] >= LIMIAR * df[c_mat])).astype(int)
    out["_mat_int"] = int_tot
    return out


def conferir_com_acesso(mat_int_rede: dict) -> None:
    """Confere a soma de matriculas integrais com os JSONs de acesso ja publicados."""
    nomes = {"Federal": "federal", "Estadual": "estadual", "Municipal": "municipal", "Privada": "privada"}
    divergencias = 0
    for label, key in nomes.items():
        path = os.path.join(OUT_DIR, f"4_1_acesso_{key}.json")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            integ = json.load(f).get("integral") or {}
        for ano, v in integ.items():
            esperado = sum(v.get(k) or 0 for k in ("fund_total", "medio", "infantil"))
            obtido = mat_int_rede.get(ano, {}).get(label)
            if obtido is not None and obtido != esperado:
                divergencias += 1
                print(f"  [DIVERGENCIA] {label} {ano}: microdados={obtido} x acesso={esperado}")
    print("  Conferencia com 4_1_acesso_*.json: " + ("OK" if not divergencias else f"{divergencias} divergencia(s)"))


def main():
    print("=== ETL Escolas com Tempo Integral ===")
    por_rede, por_municipio, mat_int_rede = {}, {}, {}
    anos = []
    for ano in range(2010, 2026):
        df = ler_ano(ano)
        if df.empty:
            continue
        ano_key = str(ano)
        anos.append(ano_key)
        m = marcar(df)
        por_rede[ano_key], por_municipio[ano_key], mat_int_rede[ano_key] = {}, {}, {}
        for dep, label in DEP_MAP.items():
            md = m[m["TP_DEPENDENCIA"] == dep]
            por_rede[ano_key][label] = {c: int(md[c].sum()) for c in CAMPOS}
            mat_int_rede[ano_key][label] = int(md["_mat_int"].sum())
            g = md.groupby("CO_MUNICIPIO")[CAMPOS].sum()
            g = g[g.sum(axis=1) > 0]
            por_municipio[ano_key][label] = {
                str(int(cod)): [int(x) for x in vals] for cod, vals in zip(g.index, g.values)
            }

    conferir_com_acesso(mat_int_rede)

    out = {
        "metadata": {
            "titulo": "Escolas com matricula em tempo integral por rede - RS",
            "fonte": "INEP - Censo Escolar da Educacao Basica (microdados)",
            "abrangencia": "Rio Grande do Sul - escolas em atividade, todas as dependencias administrativas",
            "anos": anos,
            "redes": list(DEP_MAP.values()),
            "campos": CAMPOS,
            "criterios": {
                "esc_int": "Escolas com ao menos 1 matricula em tempo integral (Infantil, Fundamental ou Medio)",
                "esc_int25": "Escolas com 25% ou mais das matriculas de Infantil, Fundamental e Medio em tempo integral",
                "esc_of_<etapa>": "Escolas que ofertam a etapa (matricula > 0)",
                "esc_int_<etapa>": "Escolas com ao menos 1 matricula em tempo integral na etapa",
                "esc_int25_<etapa>": "Escolas com 25% ou mais das matriculas da etapa em tempo integral",
            },
            "nota": "por_municipio: vetor de inteiros na ordem de metadata.campos; municipios sem escola na rede sao omitidos.",
            "gerado_em": datetime.datetime.now().strftime("%Y-%m-%d"),
        },
        "por_rede": por_rede,
        "por_municipio": por_municipio,
    }

    out_path = os.path.join(OUT_DIR, "4_1_escolas_integral.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"OK -> {out_path} ({os.path.getsize(out_path) / 1024:.1f} KB)")
    ult = anos[-1]
    for label, v in por_rede[ult].items():
        print(f"  {ult} {label}: com integral={v['esc_int']} | 25%+={v['esc_int25']} | "
              f"inf={v['esc_int_infantil']} ai={v['esc_int_fund_ai']} af={v['esc_int_fund_af']} med={v['esc_int_medio']}")


if __name__ == "__main__":
    main()
