#!/usr/bin/env python3
"""Valida FASTA e metadados de uma remessa de isolados antes da pipeline.

Uso:
    python3 scripts/validar_entrada.py \
        --entrada entrada_real \
        --metadados metadados/isolados.tsv

O script NAO modifica os insumos: apenas verifica e grava um relatorio TSV em
logs/validacao_entrada.tsv. Erros (exit 1) impedem a execucao; avisos
(exit 0) podem ser revisados pelo usuario.
"""

import argparse
import csv
import re
import sys
from pathlib import Path

ID_SEGURO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
PADRAO_EMAIL = re.compile(r"@")
PADRAO_CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
COLUNAS_OBRIGATORIAS = ["ID_Amostra", "Municipio", "UF"]


def ler_fasta(caminho):
    """Devolve (tem_header, tamanho, n_contigs, primeiro_header)."""
    tamanho = 0
    contigs = 0
    header = ""
    with caminho.open("r", encoding="utf-8", errors="replace") as handle:
        for linha in handle:
            linha = linha.strip()
            if not linha:
                continue
            if linha.startswith(">"):
                contigs += 1
                if not header:
                    header = linha[1:].split()[0]
            else:
                tamanho += len(linha)
    return bool(header), tamanho, contigs, header


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entrada", default="entrada_real")
    parser.add_argument("--metadados", default="metadados/isolados.tsv")
    parser.add_argument("--min-tamanho", type=int, default=500_000,
                        help="tamanho minimo aceitavel do assembly (pb)")
    parser.add_argument("--relatorio", default="logs/validacao_entrada.tsv")
    args = parser.parse_args()

    diretorio = Path(args.entrada)
    erros = []
    avisos = []
    linhas = []

    if not diretorio.is_dir():
        print(f"ERRO: diretorio nao encontrado: {diretorio}")
        return 1

    fastas = sorted(diretorio.glob("*.fna"))
    if not fastas:
        print(f"ERRO: nenhum .fna em {diretorio}")
        return 1

    ids = {}
    for caminho in fastas:
        ident = caminho.name.split(".")[0]
        if ident in ids:
            erros.append(f"ID duplicado: {ident} ({ids[ident]} e {caminho.name})")
        ids[ident] = caminho.name
        tem_header, tamanho, contigs, header = ler_fasta(caminho)
        status = "OK"
        if not tem_header:
            erros.append(f"{caminho.name}: sem cabecalho FASTA")
            status = "ERRO"
        if tamanho < args.min_tamanho:
            erros.append(f"{caminho.name}: assembly muito curto ({tamanho} pb)")
            status = "ERRO"
        if contigs > 500:
            avisos.append(f"{caminho.name}: {contigs} contigs (revise o QC)")
            status = "AVISO" if status == "OK" else status
        if not ID_SEGURO.match(ident):
            erros.append(f"{caminho.name}: ID com caracteres nao permitidos")
            status = "ERRO"
        linhas.append([ident, caminho.name, tamanho, contigs, header, status])

    if Path(args.metadados).is_file():
        with Path(args.metadados).open(newline="", encoding="utf-8-sig") as handle:
            leitor = csv.DictReader(handle, delimiter="\t")
            colunas = leitor.fieldnames or []
            faltando = [c for c in COLUNAS_OBRIGATORIAS if c not in colunas]
            if faltando:
                erros.append("metadados: colunas obrigatorias ausentes: " + ", ".join(faltando))
            ids_meta = set()
            for numero, linha in enumerate(leitor, start=2):
                ident = (linha.get("ID_Amostra") or "").strip()
                if not ident:
                    erros.append(f"metadados linha {numero}: ID_Amostra vazio")
                    continue
                ids_meta.add(ident)
                for valor in linha.values():
                    if PADRAO_EMAIL.search(valor or "") or PADRAO_CPF.search(valor or ""):
                        erros.append(f"metadados linha {numero}: possivel dado identificavel")
            sem_meta = sorted(set(ids) - ids_meta)
            sem_fasta = sorted(ids_meta - set(ids))
            for ident in sem_meta:
                avisos.append(f"{ident}: sem linha nos metadados (tabela ficara com NA)")
            for ident in sem_fasta:
                avisos.append(f"metadados: {ident} sem assembly correspondente")
    else:
        avisos.append(f"arquivo de metadados nao encontrado: {args.metadados}")

    relatorio = Path(args.relatorio)
    relatorio.parent.mkdir(parents=True, exist_ok=True)
    with relatorio.open("w", newline="", encoding="utf-8") as handle:
        escritor = csv.writer(handle, delimiter="\t")
        escritor.writerow(["ID_Amostra", "Arquivo", "Tamanho_pb", "Contigs", "Header", "Status"])
        escritor.writerows(linhas)

    print(f"Assemblies validados: {len(fastas)} | relatorio: {relatorio}")
    for aviso in avisos:
        print(f"AVISO: {aviso}")
    for erro in erros:
        print(f"ERRO: {erro}", file=sys.stderr)
    if erros:
        print(f"VALIDACAO FALHOU: {len(erros)} erro(s). Corrija antes de rodar a pipeline.")
        return 1
    print(f"VALIDACAO OK ({len(avisos)} aviso(s)). Pode processar a remessa.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
