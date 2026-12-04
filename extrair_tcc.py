"""
extrair_tcc.py
--------------
Extrai o texto corrido (em português) da monografia do TCC a partir do
projeto LaTeX (.zip ou pasta com os arquivos .tex), para que ele possa
ser analisado pelo `metrics.py`, `batch_analyze.py`, `diagnostico_burstiness.py`,
`analisar_tcc.py` ou `app.py`.

O que entra na extração:
  - Resumo em português (sem a linha de palavras-chave e sem o Abstract em inglês)
  - Capítulos textuais listados em `monografia.tex` (Introdução até Conclusão)

O que é removido por não ser prosa em português:
  - Elementos pré-textuais (capa, folha de rosto, ficha, siglas, sumário)
  - Referências bibliográficas e apêndices (ex.: o prompt usado para gerar IA)
  - Ambientes de tabela, figura, código-fonte (`lstlisting`), equações e TikZ
  - Comandos de marcação LaTeX, comentários (`%`) e citações parentéticas (`\\cite{...}`)

O que é preservado de forma gramatical:
  - Referências cruzadas (`\\ref{...}`) são resolvidas para os números reais
    (ex.: "Capítulo 4", "Seção 4.2", "Tabela 3")
  - Citações narrativas (`\\citeonline{...}`) são resolvidas a partir do `bib.bib`
    (ex.: "Liang et al. (2023)") — ou descartadas com `--descartar-narrativas`
    para replicar exatamente o protocolo de limpeza do corpus humano

Uso:
    python extrair_tcc.py --fonte TCC2_Felipe_v10.zip --saida tcc_analise/textos
"""

from __future__ import annotations

import argparse
import re
import tempfile
import unicodedata
import zipfile
from pathlib import Path

# Ambientes cujo conteúdo inteiro deve ser removido (não são prosa corrida)
AMBIENTES_REMOVER = [
    "table", "table*", "tabular", "figure", "figure*", "lstlisting",
    "equation", "equation*", "align", "align*", "tikzpicture",
    "otherlanguage*", "otherlanguage", "siglas", "fichacatalografica",
]

# Ordem padrão caso monografia.tex não seja encontrado
CAPITULOS_PADRAO = [
    ("01_introducao", "Cap. 1 — Introdução", "introducao.tex"),
    ("02_referencial", "Cap. 2 — Referencial Teórico", "referencial.tex"),
    ("03_relacionados", "Cap. 3 — Trabalhos Relacionados", "relacionados.tex"),
    ("04_metodologia", "Cap. 4 — Metodologia", "metodologia.tex"),
    ("05_implementacao", "Cap. 5 — Implementação", "implementacao.tex"),
    ("06_experimentos", "Cap. 6 — Resultados e Discussão", "experimentos.tex"),
    ("07_conclusao", "Cap. 7 — Conclusão", "conclusao.tex"),
]

# Mapa simples de acentos LaTeX usados em bib.bib (ex.: {\^e}, {\~a}, {\'a})
_ACENTOS_TEX = {
    ("'a", "á"), ("'e", "é"), ("'i", "í"), ("'o", "ó"), ("'u", "ú"),
    ("'A", "Á"), ("'E", "É"), ("'I", "Í"), ("'O", "Ó"), ("'U", "Ú"),
    ("^a", "â"), ("^e", "ê"), ("^o", "ô"), ("^A", "Â"), ("^E", "Ê"), ("^O", "Ô"),
    ("~a", "ã"), ("~o", "õ"), ("~A", "Ã"), ("~O", "Õ"),
    ("`a", "à"), ("`A", "À"), ("cc", "ç"), ("cC", "Ç"),
    ('"u', "ü"), ('"o', "ö"), ('"a', "ä"),
}


def _decodificar_tex(s: str) -> str:
    """Converte sequências de acentuação LaTeX comuns (do bib.bib) em Unicode."""
    s = re.sub(r"\\k\{([a-zA-Z])\}", r"\1", s)
    for pat, ch in _ACENTOS_TEX:
        a, b = pat[0], pat[1]
        if a == "c":
            s = s.replace(f"\\c{{{b}}}", ch).replace(f"{{\\c{{{b}}}}}", ch)
        else:
            s = s.replace(f"\\{a}{{{b}}}", ch).replace(f"{{\\{a}{b}}}", ch).replace(f"\\{a}{b}", ch)
    s = s.replace("{", "").replace("}", "")
    return unicodedata.normalize("NFC", s).strip()


def _ler_campo_bib(bloco: str, campo: str) -> str:
    """Extrai o valor de um campo BibTeX respeitando chaves aninhadas."""
    m = re.search(rf"\b{campo}\s*=\s*", bloco, re.I)
    if not m:
        return ""
    i = m.end()
    if i >= len(bloco):
        return ""
    if bloco[i] == "{":
        prof = 1
        j = i + 1
        while j < len(bloco) and prof > 0:
            if bloco[j] == "{":
                prof += 1
            elif bloco[j] == "}":
                prof -= 1
            j += 1
        return bloco[i + 1:j - 1]
    if bloco[i] == '"':
        j = bloco.find('"', i + 1)
        return bloco[i + 1:j] if j != -1 else ""
    m_bare = re.match(r"[^,\s\}]+", bloco[i:])
    return m_bare.group(0) if m_bare else ""


def carregar_bib(pasta: Path) -> dict[str, str]:
    """Lê bib.bib e mapeia chave -> citação narrativa (ex.: 'Liang et al. (2023)')."""
    bib_path = pasta / "bib.bib"
    if not bib_path.exists():
        return {}
    texto = bib_path.read_text(encoding="utf-8", errors="ignore")
    entradas: dict[str, str] = {}
    blocos = re.split(r"(?=@\w+\s*\{)", texto)
    for bloco in blocos:
        m_key = re.match(r"@\w+\s*\{\s*([^,\s]+)\s*,", bloco)
        if not m_key:
            continue
        chave = m_key.group(1).strip()
        raw_aut = re.sub(r"\s+", " ", _ler_campo_bib(bloco, "author")).strip()
        ano = re.sub(r"[^\d]", "", _ler_campo_bib(bloco, "year"))[:4]
        if not raw_aut:
            continue
        autores = [a.strip() for a in re.split(r"\s+and\s+", raw_aut) if a.strip()]
        sobrenomes = []
        for a in autores:
            limpo = _decodificar_tex(a)
            if "," in limpo:
                sobrenomes.append(limpo.split(",")[0].strip())
            else:
                sobrenomes.append(limpo.split()[-1].strip())
        if len(sobrenomes) == 1:
            nome = sobrenomes[0]
        elif len(sobrenomes) == 2:
            nome = f"{sobrenomes[0]} e {sobrenomes[1]}"
        else:
            nome = f"{sobrenomes[0]} et al."
        entradas[chave] = f"{nome} ({ano})" if ano else nome
    return entradas


def _strip_comentarios(tex: str) -> str:
    """Remove comentários LaTeX (%) preservando \\%."""
    linhas = []
    for linha in tex.splitlines():
        out = []
        i = 0
        while i < len(linha):
            if linha[i] == "%" and (i == 0 or linha[i - 1] != "\\"):
                break
            out.append(linha[i])
            i += 1
        linhas.append("".join(out))
    return "\n".join(linhas)


def descobrir_capitulos(pasta: Path) -> list[tuple[str, str, str]]:
    """Lê monografia.tex para obter a ordem e títulos reais dos capítulos textuais."""
    mono = pasta / "monografia.tex"
    if not mono.exists():
        return [(s, t, f) for s, t, f in CAPITULOS_PADRAO if (pasta / f).exists()]
    tex = _strip_comentarios(mono.read_text(encoding="utf-8", errors="ignore"))
    # Corta entre \textual e \postextual (ignora pré-textuais, referências e apêndices)
    m_ini = re.search(r"\\textual\b", tex)
    m_fim = re.search(r"\\postextual\b|\\apendices\b|\\bibliography\b", tex)
    trecho = tex[m_ini.end():m_fim.start() if m_fim else len(tex)] if m_ini else tex

    capitulos = []
    padrao = re.compile(
        r"\\chapter(?:\[[^\]]*\])?\{([^}]+)\}(?:\s*\\label\{([^}]+)\})?\s*\\(?:input|include)\{([^}]+)\}",
        re.S,
    )
    for idx, m in enumerate(padrao.finditer(trecho), 1):
        titulo = re.sub(r"\s+", " ", m.group(1)).strip()
        arq = m.group(3).strip()
        if not arq.endswith(".tex"):
            arq += ".tex"
        if (pasta / arq).exists():
            slug = f"{idx:02d}_{Path(arq).stem}"
            capitulos.append((slug, f"Cap. {idx} — {titulo}", arq))
    return capitulos or [(s, t, f) for s, t, f in CAPITULOS_PADRAO if (pasta / f).exists()]


def mapear_labels(pasta: Path, capitulos: list[tuple[str, str, str]]) -> dict[str, str]:
    """Constrói mapa label -> número real (capítulo, seção, tabela, figura, equação)."""
    labels: dict[str, str] = {}
    mono = pasta / "monografia.tex"
    if mono.exists():
        tex_m = _strip_comentarios(mono.read_text(encoding="utf-8", errors="ignore"))
        m_ini = re.search(r"\\textual\b", tex_m)
        m_fim = re.search(r"\\postextual\b|\\apendices\b", tex_m)
        trecho = tex_m[m_ini.end():m_fim.start() if m_fim else len(tex_m)] if m_ini else tex_m
        for idx, m in enumerate(
            re.finditer(r"\\chapter(?:\[[^\]]*\])?\{[^}]+\}(?:\s*\\label\{([^}]+)\})?", trecho), 1
        ):
            if m.group(1):
                labels[m.group(1).strip()] = str(idx)

    n_tab = n_fig = n_eq = n_lst = 0
    for cap_idx, (_, _, arq) in enumerate(capitulos, 1):
        tex = _strip_comentarios((pasta / arq).read_text(encoding="utf-8", errors="ignore"))
        n_sec = n_sub = 0
        # Varre tokens estruturais na ordem
        token_re = re.compile(
            r"\\(section|subsection|label)\*?\{([^}]+)\}"
            r"|\\begin\{(table\*?|figure\*?|equation\*?|lstlisting)\}(?:\[([^\]]*)\])?",
            re.S,
        )
        contexto = ("cap", str(cap_idx))
        for m in token_re.finditer(tex):
            cmd, arg, env, opt = m.group(1), m.group(2), m.group(3), m.group(4)
            if cmd == "section":
                n_sec += 1
                n_sub = 0
                contexto = ("sec", f"{cap_idx}.{n_sec}")
            elif cmd == "subsection":
                n_sub += 1
                contexto = ("sub", f"{cap_idx}.{n_sec}.{n_sub}")
            elif env:
                if env.startswith("table"):
                    n_tab += 1
                    contexto = ("tab", str(n_tab))
                elif env.startswith("figure"):
                    n_fig += 1
                    contexto = ("fig", str(n_fig))
                elif env.startswith("equation"):
                    n_eq += 1
                    contexto = ("eq", str(n_eq))
                elif env == "lstlisting":
                    n_lst += 1
                    contexto = ("lst", str(n_lst))
                    if opt:
                        ml = re.search(r"label\s*=\s*([^,\]]+)", opt)
                        if ml:
                            labels[ml.group(1).strip()] = str(n_lst)
            elif cmd == "label":
                labels[arg.strip()] = contexto[1]
    return labels


def _remover_comandos_com_arg(tex: str, comandos: list[str]) -> str:
    """Remove \\cmd*[opt]{conteudo} respeitando chaves aninhadas."""
    for cmd in comandos:
        padrao = re.compile(rf"\\{cmd}\*?(?:\[[^\]]*\])?\s*\{{")
        while True:
            m = padrao.search(tex)
            if not m:
                break
            ini = m.end()
            prof = 1
            j = ini
            while j < len(tex) and prof > 0:
                if tex[j] == "{" and (j == 0 or tex[j - 1] != "\\"):
                    prof += 1
                elif tex[j] == "}" and (j == 0 or tex[j - 1] != "\\"):
                    prof -= 1
                j += 1
            tex = tex[:m.start()] + "\n\n" + tex[j:]
    return tex


def _desembrulhar_comandos(tex: str, comandos: list[str]) -> str:
    """Substitui \\cmd{conteudo} por conteudo, respeitando chaves aninhadas."""
    for cmd in comandos:
        padrao = re.compile(rf"\\{cmd}\*?\s*\{{")
        while True:
            m = padrao.search(tex)
            if not m:
                break
            ini = m.end()
            prof = 1
            j = ini
            while j < len(tex) and prof > 0:
                if tex[j] == "{" and (j == 0 or tex[j - 1] != "\\"):
                    prof += 1
                elif tex[j] == "}" and (j == 0 or tex[j - 1] != "\\"):
                    prof -= 1
                j += 1
            interno = tex[ini:j - 1]
            tex = tex[:m.start()] + interno + tex[j:]
    return tex


def _limpar_matematica_inline(m: re.Match) -> str:
    """Converte trechos curtos $...$ em texto legível."""
    expr = m.group(1).strip()
    expr = expr.replace(r"\approx", "≈")
    expr = expr.replace(r"\times", "×")
    expr = expr.replace(r"\rightarrow", "para")
    expr = expr.replace(r"\ldots", "...")
    expr = expr.replace(r"\mid", "|")
    expr = expr.replace(r"\log", "log")
    expr = expr.replace("{,}", ",")
    expr = re.sub(r"\\[a-zA-Z]+", "", expr)
    expr = expr.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", expr).strip()


def limpar_latex(
    tex: str,
    labels: dict[str, str],
    bib: dict[str, str],
    descartar_narrativas: bool = False,
) -> str:
    """Converte código LaTeX de um capítulo em prosa limpa em português."""
    tex = _strip_comentarios(tex)

    # Se houver texto terminado em ":" imediatamente antes de um listing ou equation,
    # fecha com ponto final antes de remover o ambiente, evitando juntar períodos.
    tex = re.sub(r":\s*\n\s*\\begin\{lstlisting\}", ".\n\\begin{lstlisting}", tex)

    # Remove ambientes não-prosa
    for env in AMBIENTES_REMOVER:
        esc = re.escape(env)
        tex = re.sub(rf"\\begin\{{{esc}\}}.*?\\end\{{{esc}\}}", "\n\n", tex, flags=re.S)

    # Remove títulos de seção/subseção (mesmo com \textit{} aninhado dentro)
    tex = _remover_comandos_com_arg(tex, ["chapter", "section", "subsection", "subsubsection"])
    tex = re.sub(r"\\label\{[^}]*\}", "", tex)

    # Listas: rótulos de item em negrito terminados em ponto (ex.: "\item \textbf{Corpus humano.} Texto..."
    # ou "\textbf{\textit{Burstiness} do texto.}") viram "Título: Texto..." para não gerar micro-sentenças nominais.
    tex = re.sub(
        r"(\\item(?:\[[^\]]*\])?\s*|\n\s*\n\s*)\\textbf\{((?:[^{}]|\{[^{}]*\})+?)\.\}",
        r"\1\2:",
        tex,
    )

    # Listas: cada \item vira um parágrafo/sentença separado
    tex = re.sub(r"\\begin\{(?:itemize|enumerate|quote)\}(?:\[[^\]]*\])?", "\n\n", tex)
    tex = re.sub(r"\\end\{(?:itemize|enumerate|quote)\}", "\n\n", tex)
    tex = re.sub(r"\\item(?:\[[^\]]*\])?\s*", "\n\n", tex)

    # Citações parentéticas \cite{...} -> removidas (como no protocolo do corpus)
    tex = re.sub(r"\s*\\cite(?:\[[^\]]*\])?\{[^}]*\}", "", tex)

    # Citações narrativas \citeonline{chave}
    def _sub_citeonline(m: re.Match) -> str:
        chave = m.group(1).strip()
        if descartar_narrativas:
            return " __CITACAO_NARRATIVA__ "
        return bib.get(chave, chave)

    tex = re.sub(r"\\citeonline\{([^}]*)\}", _sub_citeonline, tex)

    # Referências cruzadas \ref{...} -> número real
    def _sub_ref(m: re.Match) -> str:
        chave = m.group(1).strip()
        return labels.get(chave, "")

    tex = re.sub(r"\\ref\{([^}]*)\}", _sub_ref, tex)

    # URLs e quebras opcionais
    tex = re.sub(r"\\url\{([^}]*)\}", r"\1", tex)
    tex = tex.replace(r"\allowbreak", "")
    tex = tex.replace(r"\-", "")
    tex = re.sub(r"\\vspace\{[^}]*\}", "\n", tex)
    tex = re.sub(r"\\setlength\{[^}]*\}\{[^}]*\}", "", tex)
    tex = re.sub(r"\\absparsep", "", tex)

    # Escapes literais antes de tratar matemática inline
    tex = tex.replace(r"\%", "%")
    tex = tex.replace(r"\_", "_")
    tex = tex.replace(r"\&", "&")
    tex = tex.replace(r"\$", "__DOLAR__")
    tex = tex.replace(r"\ldots", "…")
    tex = tex.replace("...", "…")
    tex = tex.replace("~", " ")

    # Desembrulha formatação inline
    tex = _desembrulhar_comandos(
        tex, ["textit", "textbf", "emph", "texttt", "textsubscript", "textsuperscript", "text"]
    )

    # Matemática inline $...$
    tex = re.sub(r"\$([^$]+)\$", _limpar_matematica_inline, tex)
    tex = tex.replace("__DOLAR__", "$")

    # Aspas e travessões LaTeX
    tex = tex.replace("``", '"').replace("''", '"')
    tex = tex.replace("---", "—").replace("--", "–")

    # Remove eventuais comandos residuais simples (ex.: \small, \centering)
    tex = re.sub(r"\\[a-zA-Z]+\*?", "", tex)
    tex = tex.replace("{", "").replace("}", "")

    # Normaliza cada parágrafo separadamente e garante pontuação final em itens
    paragrafos = []
    for bloco in re.split(r"\n\s*\n+", tex):
        p = re.sub(r"\s+", " ", bloco).strip()
        p = re.sub(r"\s+([,.;:?!])", r"\1", p)
        p = re.sub(r"\(\s*\)", "", p)
        p = re.sub(r"\s{2,}", " ", p).strip()
        if not p:
            continue
        if descartar_narrativas and "__CITACAO_NARRATIVA__" in p:
            # Descarta apenas as sentenças que contêm citação narrativa
            sents = re.split(r"(?<=[.!?])\s+", p)
            sents = [s for s in sents if "__CITACAO_NARRATIVA__" not in s]
            p = " ".join(sents).strip()
            if not p:
                continue
        # Se era um item/frase antes de equação que ficou sem ponto final, fecha o período
        if p and p[-1] not in ".!?:":
            p += "."
        elif p.endswith(":"):
            p = p[:-1] + "."
        paragrafos.append(unicodedata.normalize("NFC", p))

    return "\n\n".join(paragrafos)


def extrair_resumo_pt(pasta: Path, labels: dict[str, str], bib: dict[str, str], descartar_narrativas: bool) -> str | None:
    """Extrai apenas o Resumo em português (sem palavras-chave e sem Abstract)."""
    arq = pasta / "resumos.tex"
    if not arq.exists():
        return None
    tex = _strip_comentarios(arq.read_text(encoding="utf-8", errors="ignore"))
    # Pega o primeiro \begin{resumo}...\end{resumo} sem argumento opcional [Abstract]
    m = re.search(r"\\begin\{resumo\}(?!\[)(.*?)\\end\{resumo\}", tex, re.S)
    if not m:
        return None
    corpo = m.group(1)
    # Remove a linha de Palavras-chave(s)
    corpo = re.sub(r"\\textbf\{Palavras-chaves?\}.*", "", corpo, flags=re.S | re.I)
    return limpar_latex(corpo, labels, bib, descartar_narrativas=descartar_narrativas)


def extrair_pdf(caminho_pdf: Path) -> list[tuple[str, str, str]]:
    """Fallback simples para extração de PDF (requer pypdf ou pdftotext)."""
    texto = ""
    try:
        from pypdf import PdfReader  # type: ignore
        reader = PdfReader(str(caminho_pdf))
        texto = "\n\n".join(page.extract_text() or "" for page in reader.pages)
    except ImportError:
        import shutil, subprocess
        if shutil.which("pdftotext"):
            texto = subprocess.check_output(
                ["pdftotext", str(caminho_pdf), "-"], text=True, errors="ignore"
            )
        else:
            raise RuntimeError(
                "Para ler PDF diretamente, instale `pypdf` (`pip install pypdf`) ou "
                "`pdftotext`, ou forneça o `.zip`/pasta LaTeX do TCC."
            )
    texto = re.sub(r"-\n(\w)", r"\1", texto)
    texto = re.sub(r"\s+", " ", texto).strip()
    return [("00_documento", caminho_pdf.stem, texto)]


def extrair_projeto(
    fonte: Path,
    descartar_narrativas: bool = False,
) -> list[tuple[str, str, str]]:
    """Extrai as seções/capítulos do TCC a partir de .zip, pasta LaTeX, .tex, .txt ou .pdf.

    Retorna lista de tuplas (slug, titulo, texto_limpo).
    """
    if fonte.is_file() and fonte.suffix.lower() == ".zip":
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(fonte) as zf:
                zf.extractall(tmp)
            raiz = Path(tmp)
            # Se o zip contiver uma única subpasta raiz, desce nela
            itens = [p for p in raiz.iterdir() if not p.name.startswith("__MACOSX")]
            if len(itens) == 1 and itens[0].is_dir():
                raiz = itens[0]
            return extrair_projeto(raiz, descartar_narrativas=descartar_narrativas)

    if fonte.is_file():
        suf = fonte.suffix.lower()
        if suf == ".txt":
            return [(fonte.stem, fonte.stem, fonte.read_text(encoding="utf-8", errors="ignore").strip())]
        if suf == ".tex":
            bib = carregar_bib(fonte.parent)
            limpo = limpar_latex(fonte.read_text(encoding="utf-8", errors="ignore"), {}, bib, descartar_narrativas)
            return [(fonte.stem, fonte.stem, limpo)]
        if suf == ".pdf":
            return extrair_pdf(fonte)
        raise ValueError(f"Formato não suportado: {fonte.suffix}")

    # Diretório LaTeX
    capitulos = descobrir_capitulos(fonte)
    labels = mapear_labels(fonte, capitulos)
    bib = carregar_bib(fonte)

    resultado: list[tuple[str, str, str]] = []
    resumo = extrair_resumo_pt(fonte, labels, bib, descartar_narrativas=descartar_narrativas)
    if resumo:
        resultado.append(("00_resumo", "Resumo", resumo))

    for slug, titulo, arq in capitulos:
        bruto = (fonte / arq).read_text(encoding="utf-8", errors="ignore")
        limpo = limpar_latex(bruto, labels, bib, descartar_narrativas=descartar_narrativas)
        if limpo.strip():
            resultado.append((slug, titulo, limpo))
    return resultado


def salvar_extracao(partes: list[tuple[str, str, str]], pasta_saida: Path) -> Path:
    """Grava um .txt por capítulo e um `tcc_completo.txt` (capítulos textuais)."""
    pasta_saida.mkdir(parents=True, exist_ok=True)
    textos_caps = []
    for slug, _titulo, texto in partes:
        (pasta_saida / f"tcc_{slug}.txt").write_text(texto + "\n", encoding="utf-8")
        if not slug.startswith("00_"):
            textos_caps.append(texto)

    completo = pasta_saida / "tcc_completo.txt"
    completo.write_text("\n\n".join(textos_caps) + "\n", encoding="utf-8")
    return completo


def main() -> None:
    ap = argparse.ArgumentParser(description="Extrai prosa limpa do TCC (LaTeX/.zip/.tex/.pdf).")
    ap.add_argument("--fonte", required=True, help="Caminho para .zip, pasta LaTeX, .tex, .pdf ou .txt")
    ap.add_argument("--saida", default="tcc_analise/textos", help="Pasta onde salvar os .txt extraídos")
    ap.add_argument(
        "--descartar-narrativas",
        action="store_true",
        help="Descarta sentenças com \\citeonline{...} (como no protocolo de limpeza do corpus humano).",
    )
    args = ap.parse_args()

    partes = extrair_projeto(Path(args.fonte), descartar_narrativas=args.descartar_narrativas)
    completo = salvar_extracao(partes, Path(args.saida))

    print(f"[extrair_tcc] {len(partes)} seções extraídas para '{args.saida}':")
    total_pal = 0
    for slug, titulo, texto in partes:
        n_pal = len(texto.split())
        if not slug.startswith("00_"):
            total_pal += n_pal
        print(f"  tcc_{slug}.txt  ({n_pal:5d} palavras)  — {titulo}")
    print(f"  tcc_completo.txt ({total_pal:5d} palavras)  — Capítulos 1 a 7 reunidos -> {completo}")


if __name__ == "__main__":
    main()
