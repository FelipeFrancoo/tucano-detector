# Leitura Completa do TCC — Perplexidade e Burstiness (Tucano-1b1)

- **Fonte analisada:** `TCC2_Felipe_v10.zip`
- **Data da análise:** 04/12/2026 14:11
- **Instrumento:** exatamente o mesmo `metrics.py` (`TucanoBR/Tucano-1b1`, `float32`, segmentador `spaCy pt_core_news_sm` com correções de abreviação/fragmento e piso `MIN_TOKENS_SENTENCA = 5`) utilizado no corpus do estudo.

## 1. Resumo Executivo (TCC Completo — Capítulos 1 a 7)

- **Perplexidade global do TCC:** **71.49** (mediana das sentenças: **64.11**, IQR: 43.49–98.73)
- **Burstiness global do TCC:** **88.06** (sem a sentença mais alta: 77.43, queda de 12.1%)
- **Extensão avaliada:** **506 sentenças válidas** (0 fragmentos curtos descartados), **14,615 palavras**, **19,365 tokens** (média de 28.9 palavras/sentença).
- **Diagnóstico de outliers (`diagnostico_burstiness`):** razão maior/mediana = **16.10×** (sentença máx.: 1031.90) — **SINALIZADO**.

### Comparação justa por blocos de 13 sentenças (mesma extensão do corpus)

Os 300 textos do corpus têm entre 8 e 19 sentenças (mediana humana: 12,7). Como o *burstiness* sobre 500+ sentenças sofre influência de variação entre capítulos de naturezas diferentes (ex.: equações no Referencial, código/termos técnicos na Implementação), dividiu-se o TCC em **39 blocos consecutivos de 13 sentenças** (~375 palavras cada):

- **Perplexidade dos blocos:** mediana **71.26** (IQR: 59.31–87.92 | média: 73.48 | mín–máx: 31.30–128.12)
- **Burstiness dos blocos:** mediana **47.71** (IQR: 33.27–72.03 | média: 63.11 | mín–máx: 13.46–255.22)

## 2. Resultados por Capítulo

| Seção / Capítulo | Palavras | Sents | Desc. | Pal/Sent | Perplexidade | Mediana Sent. (IQR) | Burstiness | Razão Outlier | Alerta |
|---|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| Resumo | 364 | 11 | 0 | 33.1 | 51.91 | 41.35 (31.1–57.3) | 52.43 | 4.93× | — |
| Cap. 1 — Introdução | 831 | 22 | 0 | 37.8 | 36.04 | 37.74 (26.3–50.6) | 27.83 | 3.63× | — |
| Cap. 2 — Referencial Teórico | 2442 | 86 | 0 | 28.4 | 62.64 | 56.59 (40.9–81.0) | 57.66 | 6.80× | — |
| Cap. 3 — Trabalhos relacionados | 494 | 13 | 0 | 38.0 | 42.58 | 37.53 (31.3–69.4) | 28.39 | 3.51× | — |
| Cap. 4 — Metodologia | 4931 | 165 | 0 | 29.9 | 69.78 | 63.37 (46.9–84.1) | 96.10 | 15.67× | SIM |
| Cap. 5 — Implementação | 1726 | 58 | 0 | 29.8 | 80.03 | 72.00 (47.1–122.5) | 149.31 | 14.33× | SIM |
| Cap. 6 — Resultados e Discussão | 2785 | 112 | 0 | 24.9 | 88.49 | 83.31 (51.1–127.5) | 63.34 | 5.11× | — |
| Cap. 7 — Conclusão e Trabalhos Futuros | 1406 | 50 | 0 | 28.1 | 77.20 | 65.93 (53.3–91.3) | 62.11 | 5.92× | — |
| **TCC Completo (Caps. 1 a 7)** | 14615 | 506 | 0 | 28.9 | **71.49** | 64.11 (43.5–98.7) | **88.06** | 16.10× | SIM |
| **TCC Completo (Resumo + Caps. 1 a 7)** | 14979 | 517 | 0 | 29.0 | **71.03** | 63.88 (43.2–98.4) | **87.53** | 16.15× | SIM |

## 3. Comparação Direta com o Corpus do Estudo (Capítulo 6)

| Grupo | n | PPL Mediana (IQR) | PPL Média (DP) | Burstiness Mediana (IQR) | Burstiness Média (DP) |
|---|---:|---:|---:|---:|---:|
| Humano (SBC) | 150 | 33.69 (26.9–41.2) | 35.47 (11.63) | 20.71 (14.9–31.5) | 25.08 (14.95) |
| Gemini | 50 | 32.70 (29.2–36.2) | 32.89 (5.27) | 17.13 (13.3–20.5) | 17.14 (6.03) |
| Claude | 50 | 45.99 (39.0–52.0) | 46.38 (9.84) | 24.47 (19.1–32.9) | 27.73 (12.21) |
| ChatGPT | 50 | 58.35 (55.3–66.8) | 61.16 (10.39) | 32.42 (26.3–41.6) | 35.09 (11.36) |
| **Este TCC (blocos de 13 sents)** | **39** | **71.26 (59.3–87.9)** | **73.48 (22.43)** | **47.71 (33.3–72.0)** | **63.11 (53.45)** |
| **Este TCC (texto integral)** | **1** | **71.49** | — | **88.06** | — |

### Posição (percentil) do TCC dentro de cada distribuição do corpus

| Grupo de referência | Percentil do TCC completo (PPL) | Percentil do TCC completo (Burst.) | Percentil da mediana dos blocos (PPL) | Percentil da mediana dos blocos (Burst.) |
|---|---:|---:|---:|---:|
| Humano (SBC) | 99.3% | 99.3% | 99.3% | 92.7% |
| Gemini | 100.0% | 100.0% | 100.0% | 100.0% |
| Claude | 98.0% | 100.0% | 96.0% | 92.0% |
| ChatGPT | 84.0% | 100.0% | 84.0% | 86.0% |

## 4. Como os Cortes do Capítulo 6 Classificariam este TCC

| Regra do Capítulo 6 | Direção IA | Corte | TCC Completo | Capítulos classificados como IA | Blocos (13 sents) como IA |
|---|:---:|---:|:---:|---:|---:|
| Gemini × Humano (PPL) | `< 39.18` | 39.18 | **Humano** | 1/8 | 2/39 (5%) |
| Gemini × Humano (Burst.) | `< 22.21` | 22.21 | **Humano** | 0/8 | 7/39 (18%) |
| ChatGPT × Humano (PPL) | `> 47.69` | 47.69 | **IA** | 6/8 | 35/39 (90%) |
| ChatGPT × Humano (Burst.) | `> 23.47` | 23.47 | **IA** | 8/8 | 32/39 (82%) |
| Claude × Humano (PPL) | `> 34.18` | 34.18 | **IA** | 8/8 | 38/39 (97%) |
| Claude × Humano (Burst.) | `> 18.15` | 18.15 | **IA** | 8/8 | 36/39 (92%) |
| Agregado IA × Humano (PPL) | `> 45.87` | 45.87 | **IA** | 6/8 | 35/39 (90%) |
| Agregado IA × Humano (Burst.) | `> 18.15` | 18.15 | **IA** | 8/8 | 36/39 (92%) |

## 5. Sentenças Mais Imprevisíveis do TCC (Maior Perplexidade)

| # | Capítulo | Tokens | Perplexidade | Sentença |
|---:|---|---:|---:|---|
| 1 | Cap. 5 — Implementação | 7 | 1031.90 | O trecho abaixo implementa o item 6. |
| 2 | Cap. 4 — Metodologia | 9 | 993.32 | Essa faixa cobre 148 dos 150 textos humanos. |
| 3 | Cap. 4 — Metodologia | 5 | 680.05 | Os critérios relevantes são. |
| 4 | Cap. 5 — Implementação | 20 | 428.31 | Via biblioteca de programação (transformers, da Hugging Face): É o caminho adotado neste trabalho. |
| 5 | Cap. 6 — Resultados e Discussão | 20 | 425.51 | Com o Claude, a perplexidade detecta 47 dos 50 textos, mas acusa 73 humanos. |
| 6 | Cap. 5 — Implementação | 15 | 408.14 | Corpus humano: Após as correções, resta um único texto humano sinalizado. |
| 7 | Cap. 7 — Conclusão e Trabalhos Futuros | 8 | 390.60 | Como direções de continuidade, destacam-se. |
| 8 | Cap. 2 — Referencial Teórico | 12 | 384.97 | Essa comparação é indicada como trabalho futuro na Seção de conclusão. |
| 9 | Cap. 6 — Resultados e Discussão | 25 | 337.18 | O burstiness invertido detecta mais textos de IA (113 de 150), mas acusa 88 dos 150 humanos. |
| 10 | Cap. 5 — Implementação | 18 | 298.12 | Forward pass de cada sentença pelo modelo, obtendo os logits em cada posição da sequência. |
| 11 | Cap. 4 — Metodologia | 50 | 296.77 | O Tucano é um modelo Transformer decoder-only com arquitetura Llama (normalização RMSNorm, codificação posicional rotativa RoPE e função de ativação SiLU), treinado do zero exclusivamente sobre texto em português. |
| 12 | Cap. 5 — Implementação | 13 | 292.83 | Tokenização de cada sentença com o tokenizador do Tucano. |
| 13 | Cap. 2 — Referencial Teórico | 28 | 292.77 | Os métodos zero-shot mais recentes (Fast-DetectGPT, Binoculars, DivEye) continuam baseados na perplexidade. |
| 14 | Cap. 7 — Conclusão e Trabalhos Futuros | 18 | 247.45 | Apenas o burstiness do Gemini foi na direção prevista, menor que o humano. |
| 15 | Cap. 5 — Implementação | 20 | 244.94 | Corpus sintético: Nenhum dos 150 textos gerados foi sinalizado, e nenhum fragmento precisou ser descartado. |

## 6. Sentenças Mais Previsíveis do TCC (Menor Perplexidade)

| # | Capítulo | Tokens | Perplexidade | Sentença |
|---:|---|---:|---:|---|
| 1 | Cap. 4 — Metodologia | 139 | 7.60 | Os 150 textos humanos são as seções de Introdução de artigos técnicos publicados nos anais de eventos científicos brasileiros de Computação: Encontro Nacional de Inteligência Artificial e Computacional (ENIAC), Simpósio Brasileiro de Banco de Dados (SBBD), Simpósio Brasileiro de Redes de Computadores e Sistemas Distribuídos (SBRC), Simpósio Brasileiro de Qualidade de Software (SBQS), Workshop de Visão Computacional (WVC) e Simpósio Brasileiro de Tecnologia da Informação e da Linguagem Humana (STIL), todos obtidos da SBC OpenLib (SOL), biblioteca digital oficial da Sociedade Brasileira de Computação (SBC), em edições publicadas entre 2016 e 2021. |
| 2 | Cap. 1 — Introdução | 152 | 13.88 | O restante deste trabalho está organizado da seguinte forma: o Capítulo 2 apresenta o referencial teórico, incluindo uma discussão sobre métodos de detecção mais recentes e a justificativa da escolha metodológica adotada; o Capítulo 3 discute trabalhos relacionados, com ênfase na detecção de texto em línguas não inglesas; o Capítulo 4 apresenta a metodologia, isto é, a classificação da pesquisa, a construção do corpus humano e sintético, a escolha do modelo avaliador, a definição operacional das métricas e o plano de análise estatística; o Capítulo 5 descreve a ferramenta computacional desenvolvida, com seu código, o tratamento da segmentação de sentenças e a validação do instrumento de medição; o Capítulo 6 apresenta e discute os resultados obtidos; por fim, o Capítulo 7 traz as considerações finais e propostas de trabalhos futuros. |
| 3 | Cap. 2 — Referencial Teórico | 41 | 14.50 | Grandes modelos de linguagem (Large Language Models, LLMs) são sistemas de aprendizado treinados sobre volumes massivos de texto com o objetivo de modelar a distribuição estatística de sequências de palavras. |
| 4 | Cap. 7 — Conclusão e Trabalhos Futuros | 12 | 15.95 | Essa possibilidade não pode ser descartada com os dados disponíveis. |
| 5 | Cap. 1 — Introdução | 67 | 17.36 | Diferente do plágio tradicional, em que trechos são copiados de fontes existentes, o texto gerado por inteligência artificial (IA) não tem origem rastreável por comparação direta: ele é produzido a partir de padrões estatísticos aprendidos durante o treinamento do modelo, o que torna os detectores convencionais de plágio ineficazes para esse fim. |
| 6 | Cap. 4 — Metodologia | 23 | 17.88 | Unidade de cálculo e unidade de análise: A unidade de cálculo é a sentença; a unidade de análise é o texto. |
| 7 | Cap. 1 — Introdução | 60 | 18.04 | A popularização de ferramentas de geração de texto baseadas em grandes modelos de linguagem, como o ChatGPT, trouxe um problema prático e crescente para o contexto acadêmico: como identificar se um texto submetido para avaliação foi escrito pelo autor que o assina ou gerado, total ou parcialmente, por uma dessas ferramentas? |
| 8 | Cap. 6 — Resultados e Discussão | 61 | 18.04 | O corte de perplexidade do ChatGPT, que detecta 96% dos seus textos, não detecta nenhum texto do Gemini; e o corte de burstiness do Gemini, que detecta 92% dos seus, detecta apenas 6% dos textos do ChatGPT. |
| 9 | Cap. 4 — Metodologia | 37 | 18.21 | Esses resultados são resumidos em um único número, a acurácia balanceada: a média entre a porcentagem de acertos nos textos de IA e a porcentagem de acertos nos textos humanos. |
| 10 | Cap. 1 — Introdução | 12 | 18.29 | Para responder essa questão, formula-se a seguinte hipótese. |

## 7. Figuras e Arquivos Gerados

- `tcc_analise/fig_tcc_vs_corpus.png` / `.pdf` — Posição do TCC, seus capítulos e blocos sobre os 300 textos do corpus
- `tcc_analise/fig_tcc_capitulos.png` / `.pdf` — Perplexidade e burstiness por capítulo com faixas de referência
- `tcc_analise/fig_tcc_perfil_sentencas.png` / `.pdf` — Perfil de perplexidade sentença a sentença ao longo da monografia
- `tcc_analise/tcc_por_capitulo.csv` — Métricas consolidadas por capítulo e TCC completo
- `tcc_analise/tcc_por_bloco.csv` — Métricas por bloco de 13 sentenças
- `tcc_analise/tcc_sentencas.csv` — Leitura completa de todas as sentenças do TCC
