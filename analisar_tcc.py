"""
analisar_tcc.py
---------------
Executa a leitura completa do próprio TCC (perplexidade e burstiness)
usando exatamente o modelo e as funções do projeto (`metrics.py`), sem
alterar nenhum arquivo original do repositório.

O que o script faz:
  1. Extrai a prosa limpa em português do TCC (.zip LaTeX, pasta de .tex,
     .tex único, .pdf ou .txt) via `extrair_tcc.py`.
  2. Roda o Tucano (`metrics.py`) sentença por sentença, calculando:
       - leitura completa do TCC (Capítulos 1 a 7 reunidos)
       - leitura capítulo por capítulo (Resumo + Capítulos 1 a 7)
       - leitura por blocos de 13 sentenças (mesma escala de extensão
         do corpus do estudo, permitindo comparar o burstiness de forma
         justa com os 300 textos do Capítulo 6)
       - diagnóstico de outliers (mesmo critério de diagnostico_burstiness.py)
  3. Compara os resultados com os quatro grupos do corpus (Humano, Gemini,
     ChatGPT e Claude) lidos de `diagnostico_*.csv`, aplicando os valores
     de corte do Capítulo 6.
  4. Gera CSVs, gráficos (PNG e PDF) e um relatório completo (`RELATORIO_TCC.md`).

Uso:
    source venv/bin/activate
    python analisar_tcc.py --fonte TCC2_Felipe_v10.zip
    python analisar_tcc.py --so-relatorio   # regera gráficos/relatório do CSV salvo
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from extrair_tcc import extrair_projeto, salvar_extracao

RAIZ = Path(__file__).resolve().parent
SAIDA_PADRAO = RAIZ / "tcc_analise"

# Mesmos limiares do diagnostico_burstiness.py
LIMITE_RAZAO = 10.0
QUEDA_ALERTA = 0.75

# Tamanho do bloco para comparação justa com o corpus (mediana humana: 12,7 sentenças)
TAMANHO_BLOCO = 13

# CSVs originais do corpus do estudo (gerados anteriormente pelo projeto)
CSVS_CORPUS = {
    "humano": RAIZ / "diagnostico_final.csv",
    "gemini": RAIZ / "diagnostico_gemini.csv",
    "chatgpt": RAIZ / "diagnostico_chatgpt.csv",
    "claude": RAIZ / "diagnostico_claude.csv",
}

# Valores de corte exatos reportados no Capítulo 6 (Tabelas 6.4 e 6.5)
CORTES_CAP6 = [
    ("Gemini × Humano (PPL)", "ppl", 39.18, "abaixo"),
    ("Gemini × Humano (Burst.)", "burst", 22.21, "abaixo"),
    ("ChatGPT × Humano (PPL)", "ppl", 47.69, "acima"),
    ("ChatGPT × Humano (Burst.)", "burst", 23.47, "acima"),
    ("Claude × Humano (PPL)", "ppl", 34.18, "acima"),
    ("Claude × Humano (Burst.)", "burst", 18.15, "acima"),
    ("Agregado IA × Humano (PPL)", "ppl", 45.87, "acima"),
    ("Agregado IA × Humano (Burst.)", "burst", 18.15, "acima"),
]


def _ativar_cache_offline_se_disponivel() -> None:
    """Se o Tucano-1b1 já estiver no cache do Hugging Face, evita chamadas de rede."""
    cache = Path.home() / ".cache" / "huggingface" / "hub" / "models--TucanoBR--Tucano-1b1"
    if cache.is_dir():
        os.environ.setdefault("HF_HUB_OFFLINE", "1")


def agregar_metricas(ppls: list[float], tokens: list[int], n_descartadas: int = 0) -> dict:
    """Aplica exatamente a mesma fórmula de agregação do `metrics.py` + diagnóstico."""
    if not ppls:
        raise ValueError("Nenhuma sentença válida encontrada.")
    total_tokens = sum(tokens)
    text_ppl = sum(p * w for p, w in zip(ppls, tokens)) / total_tokens
    burstiness = statistics.pstdev(ppls) if len(ppls) > 1 else 0.0

    ord_ppls = sorted(ppls)
    mediana = statistics.median(ord_ppls)
    q1 = float(np.percentile(ord_ppls, 25))
    q3 = float(np.percentile(ord_ppls, 75))
    maior = ord_ppls[-1]
    menor = ord_ppls[0]
    razao = maior / mediana if mediana else float("inf")
    burst_sem = statistics.pstdev(ord_ppls[:-1]) if len(ord_ppls) > 2 else 0.0
    queda = (burstiness - burst_sem) / burstiness if burstiness else 0.0
    alerta = "SIM" if (razao > LIMITE_RAZAO or queda > QUEDA_ALERTA) else ""

    return {
        "perplexidade": round(text_ppl, 4),
        "burstiness": round(burstiness, 4),
        "n_sentencas": len(ppls),
        "n_tokens": total_tokens,
        "n_descartadas": n_descartadas,
        "ppl_sent_mediana": round(mediana, 4),
        "ppl_sent_q1": round(q1, 4),
        "ppl_sent_q3": round(q3, 4),
        "ppl_sent_min": round(menor, 4),
        "ppl_sent_max": round(maior, 4),
        "razao_outlier": round(razao, 2),
        "burst_sem_maior": round(burst_sem, 4),
        "queda_pct": round(queda * 100, 1),
        "alerta": alerta,
    }


def medir_tcc(partes: list[tuple[str, str, str]], pasta_saida: Path) -> pd.DataFrame:
    """Roda o Tucano (`metrics.py`) sobre todas as sentenças do TCC e salva CSV."""
    _ativar_cache_offline_se_disponivel()
    from metrics import MIN_TOKENS_SENTENCA, TucanoMetrics, split_sentences

    tm = TucanoMetrics()

    # Segmenta todas as partes primeiro para mostrar progresso exato
    segmentadas = []
    total_sents = 0
    for slug, titulo, texto in partes:
        sents = split_sentences(texto)
        segmentadas.append((slug, titulo, texto, sents))
        total_sents += len(sents)

    print(f"\n[analisar_tcc] {len(segmentadas)} seções | {total_sents} sentenças no total.")
    linhas_sent = []
    ordem_global = 0
    processadas = 0
    t0 = time.time()

    for slug, titulo, _texto, sents in segmentadas:
        t_cap = time.time()
        validas_cap = 0
        descartadas_cap = 0
        for idx_cap, sent in enumerate(sents, 1):
            processadas += 1
            ppl, n_tok = tm.sentence_perplexity(sent)
            descartada = (ppl != ppl) or (n_tok < MIN_TOKENS_SENTENCA)
            if descartada:
                descartadas_cap += 1
            else:
                validas_cap += 1
                ordem_global += 1
            linhas_sent.append({
                "ordem_global": ordem_global if not descartada else 0,
                "slug": slug,
                "capitulo": titulo,
                "ordem_cap": idx_cap,
                "descartada": int(descartada),
                "n_tokens": n_tok,
                "n_palavras": len(sent.split()),
                "perplexidade": round(ppl, 4) if not (ppl != ppl) else "",
                "sentenca": sent,
            })
            if processadas % 25 == 0 or processadas == total_sents:
                dt = time.time() - t0
                resta = (dt / processadas) * (total_sents - processadas)
                print(
                    f"  progresso: {processadas:3d}/{total_sents} sentenças "
                    f"({100 * processadas / total_sents:5.1f}%) | "
                    f"decorrido {dt / 60:4.1f} min | restante ~{resta / 60:4.1f} min",
                    flush=True,
                )

        # Resumo rápido do capítulo recém-terminado
        ppls_c = [float(r["perplexidade"]) for r in linhas_sent if r["slug"] == slug and not r["descartada"]]
        toks_c = [int(r["n_tokens"]) for r in linhas_sent if r["slug"] == slug and not r["descartada"]]
        agg = agregar_metricas(ppls_c, toks_c, descartadas_cap)
        print(
            f"  -> {titulo:<42} PPL={agg['perplexidade']:6.2f}  "
            f"Burst={agg['burstiness']:6.2f}  ({validas_cap} sents, {time.time() - t_cap:.1f}s)",
            flush=True,
        )

    df_sent = pd.DataFrame(linhas_sent)
    pasta_saida.mkdir(parents=True, exist_ok=True)
    df_sent.to_csv(pasta_saida / "tcc_sentencas.csv", index=False, encoding="utf-8")
    print(f"\n[analisar_tcc] Medição concluída em {(time.time() - t0) / 60:.1f} min.")
    return df_sent


def carregar_corpus_referencia() -> dict[str, pd.DataFrame]:
    """Lê os CSVs de referência do corpus (Humano, Gemini, ChatGPT, Claude)."""
    ref = {}
    for grupo, caminho in CSVS_CORPUS.items():
        if caminho.exists():
            ref[grupo] = pd.read_csv(caminho)
    return ref


def classificar_por_corte(valor: float, corte: float, direcao: str) -> str:
    eh_ia = (valor < corte) if direcao == "abaixo" else (valor > corte)
    return "IA" if eh_ia else "Humano"


def percentil_em(valor: float, serie: np.ndarray) -> float:
    return float((serie <= valor).mean() * 100.0)


def montar_tabelas(df_sent: pd.DataFrame, pasta_saida: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Gera tabelas consolidadas por capítulo (incluindo TCC completo) e por blocos de 13 sentenças."""
    validas = df_sent[df_sent["descartada"] == 0].copy()
    validas["perplexidade"] = validas["perplexidade"].astype(float)

    # 1) Por capítulo
    linhas_cap = []
    ordem_slugs = list(dict.fromkeys(df_sent["slug"].tolist()))
    titulos = dict(zip(df_sent["slug"], df_sent["capitulo"]))

    for slug in ordem_slugs:
        sub_all = df_sent[df_sent["slug"] == slug]
        sub = validas[validas["slug"] == slug]
        n_desc = int((sub_all["descartada"] == 1).sum())
        agg = agregar_metricas(sub["perplexidade"].tolist(), sub["n_tokens"].tolist(), n_desc)
        palavras = int(sub["n_palavras"].sum())
        linhas_cap.append({
            "slug": slug,
            "secao": titulos[slug],
            "palavras": palavras,
            "palavras_por_sentenca": round(palavras / agg["n_sentencas"], 1),
            **agg,
        })

    # TCC Completo (Capítulos 1 a 7 — sem Resumo)
    sub_textuais = validas[~validas["slug"].str.startswith("00_")]
    desc_textuais = int(df_sent[(~df_sent["slug"].str.startswith("00_")) & (df_sent["descartada"] == 1)].shape[0])
    agg_tcc = agregar_metricas(
        sub_textuais["perplexidade"].tolist(), sub_textuais["n_tokens"].tolist(), desc_textuais
    )
    pal_tcc = int(sub_textuais["n_palavras"].sum())
    linhas_cap.append({
        "slug": "98_tcc_capitulos_1_a_7",
        "secao": "TCC Completo (Caps. 1 a 7)",
        "palavras": pal_tcc,
        "palavras_por_sentenca": round(pal_tcc / agg_tcc["n_sentencas"], 1),
        **agg_tcc,
    })

    # TCC Completo + Resumo
    if any(s.startswith("00_") for s in ordem_slugs):
        desc_all = int((df_sent["descartada"] == 1).sum())
        agg_all = agregar_metricas(
            validas["perplexidade"].tolist(), validas["n_tokens"].tolist(), desc_all
        )
        pal_all = int(validas["n_palavras"].sum())
        linhas_cap.append({
            "slug": "99_tcc_com_resumo",
            "secao": "TCC Completo (Resumo + Caps. 1 a 7)",
            "palavras": pal_all,
            "palavras_por_sentenca": round(pal_all / agg_all["n_sentencas"], 1),
            **agg_all,
        })

    df_cap = pd.DataFrame(linhas_cap)
    df_cap.to_csv(pasta_saida / "tcc_por_capitulo.csv", index=False, encoding="utf-8")

    # 2) Por blocos consecutivos de TAMANHO_BLOCO sentenças (apenas Capítulos 1 a 7)
    linhas_blocos = []
    sub_reset = sub_textuais.reset_index(drop=True)
    n_total = len(sub_reset)
    bloco_id = 0
    for ini in range(0, n_total, TAMANHO_BLOCO):
        fatia = sub_reset.iloc[ini:ini + TAMANHO_BLOCO]
        # Evita bloco residual muito curto no final (< 8 sentenças, piso do corpus)
        if len(fatia) < 8 and linhas_blocos:
            continue
        bloco_id += 1
        agg_b = agregar_metricas(fatia["perplexidade"].tolist(), fatia["n_tokens"].tolist(), 0)
        cap_dom = fatia["capitulo"].mode().iloc[0]
        pal_b = int(fatia["n_palavras"].sum())
        linhas_blocos.append({
            "bloco": bloco_id,
            "capitulo_predominante": cap_dom,
            "sent_inicio": int(ini + 1),
            "sent_fim": int(ini + len(fatia)),
            "palavras": pal_b,
            **agg_b,
        })

    df_blocos = pd.DataFrame(linhas_blocos)
    df_blocos.to_csv(pasta_saida / "tcc_por_bloco.csv", index=False, encoding="utf-8")
    return df_cap, df_blocos


def gerar_figuras(
    df_sent: pd.DataFrame,
    df_cap: pd.DataFrame,
    df_blocos: pd.DataFrame,
    corpus: dict[str, pd.DataFrame],
    pasta_saida: Path,
) -> None:
    """Gera gráficos limpos (PNG + PDF) no mesmo padrão visual do Capítulo 6."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    plt.rcParams.update({
        "font.family": "DejaVu Serif",
        "font.size": 9.5,
        "axes.titlesize": 11,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": "#444444",
        "axes.linewidth": 0.8,
        "pdf.fonttype": 42,
    })

    COR = {"humano": "#2a78d6", "gemini": "#eb6834", "chatgpt": "#1baf7a", "claude": "#4a3aa7"}
    NOME = {"humano": "Humano", "gemini": "Gemini", "chatgpt": "ChatGPT", "claude": "Claude"}

    caps_ind = df_cap[~df_cap["slug"].str.startswith(("98_", "99_"))].copy()
    tcc_row = df_cap[df_cap["slug"] == "98_tcc_capitulos_1_a_7"].iloc[0]

    # ------------------------------------------------------------------
    # Figura 1: TCC plotado sobre o gráfico de dispersão do corpus
    # ------------------------------------------------------------------
    if corpus:
        fig, ax = plt.subplots(figsize=(7.4, 5.0))
        for g in ["humano", "gemini", "claude", "chatgpt"]:
            if g not in corpus:
                continue
            d = corpus[g]
            ax.scatter(
                d["ppl"], d["burstiness"],
                s=16 if g == "humano" else 18,
                color=COR[g], alpha=0.38 if g == "humano" else 0.55,
                linewidths=0.3, edgecolors="white",
                label=f"{NOME[g]} (n = {len(d)})", zorder=2,
            )
            ax.scatter(
                [d["ppl"].median()], [d["burstiness"].median()],
                marker="D", s=42, color=COR[g], edgecolors="black",
                linewidths=0.9, zorder=4,
            )

        # Blocos de 13 sentenças do TCC
        if not df_blocos.empty:
            ax.scatter(
                df_blocos["perplexidade"], df_blocos["burstiness"],
                s=28, color="#111111", alpha=0.55, marker="s",
                edgecolors="white", linewidths=0.4,
                label=f"TCC — blocos de {TAMANHO_BLOCO} sents (n = {len(df_blocos)})",
                zorder=5,
            )

        # Capítulos individuais do TCC
        ax.scatter(
            caps_ind["perplexidade"], caps_ind["burstiness"],
            s=62, color="#d62728", edgecolors="black", linewidths=0.8,
            marker="o", label="TCC — capítulos individuais", zorder=6,
        )
        desloc = {
            "00_resumo": (-12, 8),
            "01_introducao": (6, 5),
            "02_referencial": (6, 5),
            "03_relacionados": (6, -11),
            "04_metodologia": (-38, 7),
            "05_implementacao": (6, 4),
            "06_experimentos": (6, 5),
            "07_conclusao": (-34, -12),
        }
        for _, r in caps_ind.iterrows():
            rot = "Resumo" if r["slug"].startswith("00_") else r["secao"].split("—")[0].strip()
            dx, dy = desloc.get(r["slug"], (5, 4))
            ax.annotate(
                rot, (r["perplexidade"], r["burstiness"]),
                xytext=(dx, dy), textcoords="offset points",
                fontsize=7.8, color="#8b0000", fontweight="bold", zorder=7,
            )

        # Estrela para o TCC completo
        ax.scatter(
            [tcc_row["perplexidade"]], [tcc_row["burstiness"]],
            marker="*", s=240, color="#ffcc00", edgecolors="black",
            linewidths=1.2, label=f"TCC completo (PPL={tcc_row['perplexidade']:.1f}, Burst={tcc_row['burstiness']:.1f})",
            zorder=8,
        )

        ax.set_xlabel("Perplexidade")
        ax.set_ylabel("Burstiness")
        ax.set_title("Posição do TCC em relação aos 300 textos do corpus", loc="left")
        xmax = max(105, float(caps_ind["perplexidade"].max()) + 12, float(df_blocos["perplexidade"].max()) + 6)
        ymax = max(105, float(caps_ind["burstiness"].max()) + 15, float(df_blocos["burstiness"].max()) + 10)
        ax.set_xlim(10, xmax)
        ax.set_ylim(0, ymax)
        ax.grid(True, color="#e3e3e3", linewidth=0.8)
        ax.set_axisbelow(True)

        handles, labels = ax.get_legend_handles_labels()
        handles.append(Line2D([0], [0], marker="D", color="w", markerfacecolor="#bbbbbb",
                              markeredgecolor="black", markersize=6.5))
        labels.append("Mediana dos grupos do corpus")
        ax.legend(handles, labels, loc="upper left", fontsize=7.6, frameon=True,
                  framealpha=0.94, edgecolor="#cccccc")
        fig.tight_layout()
        fig.savefig(pasta_saida / "fig_tcc_vs_corpus.pdf")
        fig.savefig(pasta_saida / "fig_tcc_vs_corpus.png", dpi=160)
        plt.close(fig)

    # ------------------------------------------------------------------
    # Figura 2: Perplexidade e Burstiness por capítulo + faixas do corpus
    # ------------------------------------------------------------------
    fig, axs = plt.subplots(1, 2, figsize=(10.6, 5.0), sharey=True)
    y_pos = np.arange(len(caps_ind) + 1)
    nomes_y = [r["secao"] for _, r in caps_ind.iterrows()] + ["TCC Completo (Caps. 1–7)"]
    vals_ppl = list(caps_ind["perplexidade"]) + [tcc_row["perplexidade"]]
    vals_bst = list(caps_ind["burstiness"]) + [tcc_row["burstiness"]]

    for ax, vals, col_corp, titulo in [
        (axs[0], vals_ppl, "ppl", "Perplexidade"),
        (axs[1], vals_bst, "burstiness", "Burstiness"),
    ]:
        if "humano" in corpus:
            h_q1, h_med, h_q3 = np.percentile(corpus["humano"][col_corp], [25, 50, 75])
            ax.axvspan(h_q1, h_q3, color=COR["humano"], alpha=0.14, label="IQR Humano", zorder=0)
            ax.axvline(h_med, color=COR["humano"], ls="--", lw=1.2, label=f"Med. Humano ({h_med:.1f})", zorder=1)
        for g in ["gemini", "claude", "chatgpt"]:
            if g in corpus:
                med_g = float(corpus[g][col_corp].median())
                ax.axvline(med_g, color=COR[g], ls=":", lw=1.2, label=f"Med. {NOME[g]} ({med_g:.1f})", zorder=1)

        cores_bar = ["#4b6b94"] * len(caps_ind) + ["#d62728"]
        bars = ax.barh(y_pos, vals, height=0.58, color=cores_bar, edgecolor="#222222", linewidth=0.6, zorder=3)
        for b, v in zip(bars, vals):
            ax.text(v + max(vals) * 0.015, b.get_y() + b.get_height() / 2, f"{v:.2f}",
                    va="center", ha="left", fontsize=8.5, fontweight="bold")
        ax.set_title(titulo, loc="left")
        ax.set_xlim(0, max(vals) * 1.18)
        ax.xaxis.grid(True, color="#e3e3e3", linewidth=0.8, zorder=0)
        ax.set_axisbelow(True)
        ax.legend(
            loc="upper center", bbox_to_anchor=(0.5, -0.10), ncol=2,
            fontsize=7.6, frameon=True, framealpha=0.95, edgecolor="#cccccc",
        )

    axs[0].set_yticks(y_pos)
    axs[0].set_yticklabels(nomes_y, fontsize=8.8)
    axs[0].invert_yaxis()
    fig.suptitle("Métricas do TCC por capítulo em comparação com as medianas do corpus", y=0.98, fontsize=11.5)
    fig.tight_layout(rect=[0, 0.04, 1, 0.95])
    fig.savefig(pasta_saida / "fig_tcc_capitulos.pdf")
    fig.savefig(pasta_saida / "fig_tcc_capitulos.png", dpi=160)
    plt.close(fig)

    # ------------------------------------------------------------------
    # Figura 3: Perfil de perplexidade sentença a sentença ao longo do TCC
    # ------------------------------------------------------------------
    sub_t = df_sent[(df_sent["descartada"] == 0) & (~df_sent["slug"].str.startswith("00_"))].reset_index(drop=True)
    ppls = sub_t["perplexidade"].astype(float).values
    xs = np.arange(1, len(ppls) + 1)

    fig, ax = plt.subplots(figsize=(10.6, 4.1))
    ax.plot(xs, ppls, color="#2a78d6", alpha=0.40, lw=0.9, label="Perplexidade por sentença")
    if len(ppls) >= TAMANHO_BLOCO:
        mm = pd.Series(ppls).rolling(TAMANHO_BLOCO, center=True).mean()
        ax.plot(xs, mm, color="#d62728", lw=1.8, label=f"Média móvel ({TAMANHO_BLOCO} sentenças)")
    if "humano" in corpus:
        ax.axhline(corpus["humano"]["ppl"].median(), color="#2a78d6", ls="--", lw=1.1,
                   label=f"Mediana corpus humano ({corpus['humano']['ppl'].median():.1f})")

    ymax_f3 = min(float(ppls.max()) * 1.15, float(np.percentile(ppls, 99.6)) * 1.30)
    ax.set_ylim(0, ymax_f3)

    # Fronteiras e rótulos centralizados no topo de cada capítulo
    blocos_cap = []
    cap_anterior = None
    ini_cap = 0
    for idx, r in sub_t.iterrows():
        if r["slug"] != cap_anterior:
            if cap_anterior is not None:
                blocos_cap.append((ini_cap, idx - 1, cap_anterior_rot))
                ax.axvline(idx + 0.5, color="#888888", ls=":", lw=0.9)
            cap_anterior = r["slug"]
            cap_anterior_rot = r["capitulo"].split("—")[0].strip()
            ini_cap = idx
    if cap_anterior is not None:
        blocos_cap.append((ini_cap, len(sub_t) - 1, cap_anterior_rot))

    for i_c, (a, b, rot) in enumerate(blocos_cap):
        meio = (a + b) / 2 + 1
        rot_curto = rot.replace("Cap. ", "C") if (b - a) < 25 else rot
        y_rot = ymax_f3 * (0.97 if i_c % 2 == 0 else 0.90)
        ax.text(meio, y_rot, rot_curto, fontsize=8.0, color="#333333",
                va="top", ha="center", fontweight="bold")

    ax.set_xlabel("Ordem da sentença ao longo dos Capítulos 1 a 7")
    ax.set_ylabel("Perplexidade")
    ax.set_title("Perfil completo de perplexidade ao longo do TCC", loc="left")
    ax.grid(True, color="#e3e3e3", linewidth=0.7)
    ax.legend(loc="upper right", bbox_to_anchor=(1.0, 0.86), fontsize=8.0, frameon=True, framealpha=0.92)
    fig.tight_layout()
    fig.savefig(pasta_saida / "fig_tcc_perfil_sentencas.pdf")
    fig.savefig(pasta_saida / "fig_tcc_perfil_sentencas.png", dpi=160)
    plt.close(fig)


def gerar_relatorio(
    df_sent: pd.DataFrame,
    df_cap: pd.DataFrame,
    df_blocos: pd.DataFrame,
    corpus: dict[str, pd.DataFrame],
    fonte_nome: str,
    pasta_saida: Path,
) -> dict:
    """Escreve `RELATORIO_TCC.md` e `resumo_tcc.json`."""
    validas = df_sent[df_sent["descartada"] == 0].copy()
    validas["perplexidade"] = validas["perplexidade"].astype(float)
    validas_tcc = validas[~validas["slug"].str.startswith("00_")]

    tcc = df_cap[df_cap["slug"] == "98_tcc_capitulos_1_a_7"].iloc[0]
    caps_ind = df_cap[~df_cap["slug"].str.startswith(("98_", "99_"))]

    linhas = [
        "# Leitura Completa do TCC — Perplexidade e Burstiness (Tucano-1b1)",
        "",
        f"- **Fonte analisada:** `{fonte_nome}`",
        f"- **Data da análise:** {datetime.now().strftime('%d/%m/%Y %H:%M')}",
        "- **Instrumento:** exatamente o mesmo `metrics.py` (`TucanoBR/Tucano-1b1`, `float32`, "
        "segmentador `spaCy pt_core_news_sm` com correções de abreviação/fragmento e piso `MIN_TOKENS_SENTENCA = 5`) "
        "utilizado no corpus do estudo.",
        "",
        "## 1. Resumo Executivo (TCC Completo — Capítulos 1 a 7)",
        "",
        f"- **Perplexidade global do TCC:** **{tcc['perplexidade']:.2f}** "
        f"(mediana das sentenças: **{tcc['ppl_sent_mediana']:.2f}**, IQR: {tcc['ppl_sent_q1']:.2f}–{tcc['ppl_sent_q3']:.2f})",
        f"- **Burstiness global do TCC:** **{tcc['burstiness']:.2f}** "
        f"(sem a sentença mais alta: {tcc['burst_sem_maior']:.2f}, queda de {tcc['queda_pct']:.1f}%)",
        f"- **Extensão avaliada:** **{int(tcc['n_sentencas'])} sentenças válidas** "
        f"({int(tcc['n_descartadas'])} fragmentos curtos descartados), **{int(tcc['palavras']):,} palavras**, "
        f"**{int(tcc['n_tokens']):,} tokens** (média de {tcc['palavras_por_sentenca']:.1f} palavras/sentença).",
        f"- **Diagnóstico de outliers (`diagnostico_burstiness`):** razão maior/mediana = "
        f"**{tcc['razao_outlier']:.2f}×** (sentença máx.: {tcc['ppl_sent_max']:.2f}) — "
        f"**{'SINALIZADO' if tcc['alerta'] else 'Sem alerta'}**.",
        "",
    ]

    if not df_blocos.empty:
        linhas += [
            f"### Comparação justa por blocos de {TAMANHO_BLOCO} sentenças (mesma extensão do corpus)",
            "",
            f"Os 300 textos do corpus têm entre 8 e 19 sentenças (mediana humana: 12,7). "
            f"Como o *burstiness* sobre 500+ sentenças sofre influência de variação entre capítulos de naturezas diferentes "
            f"(ex.: equações no Referencial, código/termos técnicos na Implementação), "
            f"dividiu-se o TCC em **{len(df_blocos)} blocos consecutivos de {TAMANHO_BLOCO} sentenças** (~{df_blocos['palavras'].mean():.0f} palavras cada):",
            "",
            f"- **Perplexidade dos blocos:** mediana **{df_blocos['perplexidade'].median():.2f}** "
            f"(IQR: {df_blocos['perplexidade'].quantile(0.25):.2f}–{df_blocos['perplexidade'].quantile(0.75):.2f} | "
            f"média: {df_blocos['perplexidade'].mean():.2f} | mín–máx: {df_blocos['perplexidade'].min():.2f}–{df_blocos['perplexidade'].max():.2f})",
            f"- **Burstiness dos blocos:** mediana **{df_blocos['burstiness'].median():.2f}** "
            f"(IQR: {df_blocos['burstiness'].quantile(0.25):.2f}–{df_blocos['burstiness'].quantile(0.75):.2f} | "
            f"média: {df_blocos['burstiness'].mean():.2f} | mín–máx: {df_blocos['burstiness'].min():.2f}–{df_blocos['burstiness'].max():.2f})",
            "",
        ]

    # 2) Tabela por capítulo
    linhas += [
        "## 2. Resultados por Capítulo",
        "",
        "| Seção / Capítulo | Palavras | Sents | Desc. | Pal/Sent | Perplexidade | Mediana Sent. (IQR) | Burstiness | Razão Outlier | Alerta |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for _, r in df_cap.iterrows():
        negrito = "**" if str(r["slug"]).startswith(("98_", "99_")) else ""
        linhas.append(
            f"| {negrito}{r['secao']}{negrito} | {int(r['palavras'])} | {int(r['n_sentencas'])} | "
            f"{int(r['n_descartadas'])} | {r['palavras_por_sentenca']:.1f} | "
            f"{negrito}{r['perplexidade']:.2f}{negrito} | "
            f"{r['ppl_sent_mediana']:.2f} ({r['ppl_sent_q1']:.1f}–{r['ppl_sent_q3']:.1f}) | "
            f"{negrito}{r['burstiness']:.2f}{negrito} | {r['razao_outlier']:.2f}× | {r['alerta'] or '—'} |"
        )
    linhas.append("")

    # 3) Comparação com o corpus do estudo
    resumo_comparacao = {}
    if corpus:
        linhas += [
            "## 3. Comparação Direta com o Corpus do Estudo (Capítulo 6)",
            "",
            "| Grupo | n | PPL Mediana (IQR) | PPL Média (DP) | Burstiness Mediana (IQR) | Burstiness Média (DP) |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for g, nome in [("humano", "Humano (SBC)"), ("gemini", "Gemini"), ("claude", "Claude"), ("chatgpt", "ChatGPT")]:
            if g not in corpus:
                continue
            d = corpus[g]
            linhas.append(
                f"| {nome} | {len(d)} | "
                f"{d['ppl'].median():.2f} ({d['ppl'].quantile(0.25):.1f}–{d['ppl'].quantile(0.75):.1f}) | "
                f"{d['ppl'].mean():.2f} ({d['ppl'].std(ddof=1):.2f}) | "
                f"{d['burstiness'].median():.2f} ({d['burstiness'].quantile(0.25):.1f}–{d['burstiness'].quantile(0.75):.1f}) | "
                f"{d['burstiness'].mean():.2f} ({d['burstiness'].std(ddof=1):.2f}) |"
            )
            resumo_comparacao[g] = {
                "percentil_tcc_ppl": round(percentil_em(float(tcc["perplexidade"]), d["ppl"].values), 1),
                "percentil_tcc_burst": round(percentil_em(float(tcc["burstiness"]), d["burstiness"].values), 1),
                "percentil_blocos_med_ppl": round(percentil_em(float(df_blocos["perplexidade"].median()), d["ppl"].values), 1),
                "percentil_blocos_med_burst": round(percentil_em(float(df_blocos["burstiness"].median()), d["burstiness"].values), 1),
            }
        linhas.append(
            f"| **Este TCC (blocos de {TAMANHO_BLOCO} sents)** | **{len(df_blocos)}** | "
            f"**{df_blocos['perplexidade'].median():.2f} ({df_blocos['perplexidade'].quantile(0.25):.1f}–{df_blocos['perplexidade'].quantile(0.75):.1f})** | "
            f"**{df_blocos['perplexidade'].mean():.2f} ({df_blocos['perplexidade'].std(ddof=1):.2f})** | "
            f"**{df_blocos['burstiness'].median():.2f} ({df_blocos['burstiness'].quantile(0.25):.1f}–{df_blocos['burstiness'].quantile(0.75):.1f})** | "
            f"**{df_blocos['burstiness'].mean():.2f} ({df_blocos['burstiness'].std(ddof=1):.2f})** |"
        )
        linhas.append(
            f"| **Este TCC (texto integral)** | **1** | "
            f"**{tcc['perplexidade']:.2f}** | — | **{tcc['burstiness']:.2f}** | — |"
        )
        linhas += [
            "",
            "### Posição (percentil) do TCC dentro de cada distribuição do corpus",
            "",
            "| Grupo de referência | Percentil do TCC completo (PPL) | Percentil do TCC completo (Burst.) | Percentil da mediana dos blocos (PPL) | Percentil da mediana dos blocos (Burst.) |",
            "|---|---:|---:|---:|---:|",
        ]
        for g, nome in [("humano", "Humano (SBC)"), ("gemini", "Gemini"), ("claude", "Claude"), ("chatgpt", "ChatGPT")]:
            if g not in resumo_comparacao:
                continue
            rc = resumo_comparacao[g]
            linhas.append(
                f"| {nome} | {rc['percentil_tcc_ppl']:.1f}% | {rc['percentil_tcc_burst']:.1f}% | "
                f"{rc['percentil_blocos_med_ppl']:.1f}% | {rc['percentil_blocos_med_burst']:.1f}% |"
            )
        linhas.append("")

    # 4) Aplicação das regras de corte do Capítulo 6
    linhas += [
        "## 4. Como os Cortes do Capítulo 6 Classificariam este TCC",
        "",
        "| Regra do Capítulo 6 | Direção IA | Corte | TCC Completo | Capítulos classificados como IA | Blocos (13 sents) como IA |",
        "|---|:---:|---:|:---:|---:|---:|",
    ]
    cortes_resumo = []
    for nome_regra, met, corte, direcao in CORTES_CAP6:
        col_df = "perplexidade" if met == "ppl" else "burstiness"
        res_tcc = classificar_por_corte(float(tcc[col_df]), corte, direcao)
        n_caps_ia = sum(classificar_por_corte(float(v), corte, direcao) == "IA" for v in caps_ind[col_df])
        n_blocos_ia = sum(classificar_por_corte(float(v), corte, direcao) == "IA" for v in df_blocos[col_df])
        sinal = "<" if direcao == "abaixo" else ">"
        linhas.append(
            f"| {nome_regra} | `{sinal} {corte:.2f}` | {corte:.2f} | **{res_tcc}** | "
            f"{n_caps_ia}/{len(caps_ind)} | {n_blocos_ia}/{len(df_blocos)} ({100 * n_blocos_ia / len(df_blocos):.0f}%) |"
        )
        cortes_resumo.append({
            "regra": nome_regra, "metrica": met, "corte": corte, "direcao": direcao,
            "tcc_completo": res_tcc, "caps_como_ia": n_caps_ia, "total_caps": len(caps_ind),
            "blocos_como_ia": n_blocos_ia, "total_blocos": len(df_blocos),
        })
    linhas.append("")

    # 5) Top sentenças mais e menos previsíveis
    top_altas = validas_tcc.sort_values("perplexidade", ascending=False).head(15)
    top_baixas = validas_tcc.sort_values("perplexidade", ascending=True).head(10)

    linhas += [
        "## 5. Sentenças Mais Imprevisíveis do TCC (Maior Perplexidade)",
        "",
        "| # | Capítulo | Tokens | Perplexidade | Sentença |",
        "|---:|---|---:|---:|---|",
    ]
    for i, (_, r) in enumerate(top_altas.iterrows(), 1):
        txt = str(r["sentenca"]).replace("|", "\\|")
        linhas.append(f"| {i} | {r['capitulo']} | {int(r['n_tokens'])} | {r['perplexidade']:.2f} | {txt} |")

    linhas += [
        "",
        "## 6. Sentenças Mais Previsíveis do TCC (Menor Perplexidade)",
        "",
        "| # | Capítulo | Tokens | Perplexidade | Sentença |",
        "|---:|---|---:|---:|---|",
    ]
    for i, (_, r) in enumerate(top_baixas.iterrows(), 1):
        txt = str(r["sentenca"]).replace("|", "\\|")
        linhas.append(f"| {i} | {r['capitulo']} | {int(r['n_tokens'])} | {r['perplexidade']:.2f} | {txt} |")

    linhas += [
        "",
        "## 7. Figuras e Arquivos Gerados",
        "",
        "- `tcc_analise/fig_tcc_vs_corpus.png` / `.pdf` — Posição do TCC, seus capítulos e blocos sobre os 300 textos do corpus",
        "- `tcc_analise/fig_tcc_capitulos.png` / `.pdf` — Perplexidade e burstiness por capítulo com faixas de referência",
        "- `tcc_analise/fig_tcc_perfil_sentencas.png` / `.pdf` — Perfil de perplexidade sentença a sentença ao longo da monografia",
        "- `tcc_analise/tcc_por_capitulo.csv` — Métricas consolidadas por capítulo e TCC completo",
        "- `tcc_analise/tcc_por_bloco.csv` — Métricas por bloco de 13 sentenças",
        "- `tcc_analise/tcc_sentencas.csv` — Leitura completa de todas as sentenças do TCC",
        "",
    ]

    (pasta_saida / "RELATORIO_TCC.md").write_text("\n".join(linhas), encoding="utf-8")

    resumo = {
        "fonte": fonte_nome,
        "data": datetime.now().isoformat(timespec="seconds"),
        "tcc_completo": tcc.to_dict(),
        "blocos": {
            "n_blocos": len(df_blocos),
            "tamanho_bloco_sentencas": TAMANHO_BLOCO,
            "ppl_mediana": round(float(df_blocos["perplexidade"].median()), 4),
            "ppl_q1": round(float(df_blocos["perplexidade"].quantile(0.25)), 4),
            "ppl_q3": round(float(df_blocos["perplexidade"].quantile(0.75)), 4),
            "burst_mediana": round(float(df_blocos["burstiness"].median()), 4),
            "burst_q1": round(float(df_blocos["burstiness"].quantile(0.25)), 4),
            "burst_q3": round(float(df_blocos["burstiness"].quantile(0.75)), 4),
        },
        "capitulos": caps_ind.to_dict(orient="records"),
        "comparacao_corpus": resumo_comparacao,
        "cortes_cap6": cortes_resumo,
    }
    (pasta_saida / "resumo_tcc.json").write_text(
        json.dumps(resumo, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return resumo


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Roda o TCC completo no tucano-detector e gera relatório e gráficos para a banca."
    )
    ap.add_argument(
        "--fonte",
        help="Caminho do TCC (.zip LaTeX, pasta de .tex, .tex, .pdf ou .txt). "
             "Obrigatório salvo se --so-relatorio for usado.",
    )
    ap.add_argument("--saida", default=str(SAIDA_PADRAO), help="Pasta de saída (padrão: tcc_analise)")
    ap.add_argument(
        "--descartar-narrativas",
        action="store_true",
        help="Descarta sentenças com citação narrativa (\\citeonline), replicando o filtro estrito do corpus.",
    )
    ap.add_argument(
        "--nome",
        help="Nome amigável da fonte para aparecer no relatório (ex.: TCC2_Felipe_v10.zip).",
    )
    ap.add_argument(
        "--so-relatorio",
        action="store_true",
        help="Não roda o Tucano novamente; refaz tabelas, gráficos e relatório a partir de tcc_sentencas.csv.",
    )
    args = ap.parse_args()

    pasta_saida = Path(args.saida)
    arq_sent = pasta_saida / "tcc_sentencas.csv"

    if args.so_relatorio:
        if not arq_sent.exists():
            raise SystemExit(f"Arquivo {arq_sent} não encontrado. Rode primeiro com --fonte.")
        df_sent = pd.read_csv(arq_sent)
        fonte_nome = args.nome or args.fonte or str(arq_sent)
    else:
        if not args.fonte:
            raise SystemExit("Informe --fonte (ex.: --fonte TCC2_Felipe_v10.zip).")
        fonte = Path(args.fonte)
        partes = extrair_projeto(fonte, descartar_narrativas=args.descartar_narrativas)
        salvar_extracao(partes, pasta_saida / "textos")
        df_sent = medir_tcc(partes, pasta_saida)
        fonte_nome = args.nome or fonte.name

    df_cap, df_blocos = montar_tabelas(df_sent, pasta_saida)
    corpus = carregar_corpus_referencia()
    gerar_figuras(df_sent, df_cap, df_blocos, corpus, pasta_saida)
    gerar_relatorio(df_sent, df_cap, df_blocos, corpus, fonte_nome, pasta_saida)

    print("\n================ RESUMO FINAL DO TCC ================")
    for _, r in df_cap.iterrows():
        print(
            f"  {r['secao']:<38} | PPL={r['perplexidade']:6.2f} | "
            f"Burst={r['burstiness']:6.2f} | Sents={int(r['n_sentencas']):3d} | "
            f"Razão={r['razao_outlier']:5.2f}x {r['alerta']}"
        )
    print("=====================================================")
    print(f"Relatório completo: {pasta_saida / 'RELATORIO_TCC.md'}")


if __name__ == "__main__":
    main()
