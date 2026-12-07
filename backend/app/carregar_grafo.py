"""Monta o grafo no Neo4j a partir dos dados do MongoDB.

    python -m app.carregar_grafo

Pode rodar quantas vezes quiser: o grafo é apagado e recriado.
"""
import sys

from . import grafo
from .db import get_db
from .neo4j_client import get_driver, nome_do_banco


def main() -> None:
    empresas, usuarios = grafo.ler_do_mongodb(get_db())
    if not any(e["fornecedores"] for e in empresas):
        sys.exit("O MongoDB não tem fornecedores. Rode antes: python -m app.setup_db --reset")

    driver, banco = get_driver(), nome_do_banco()
    grafo.carregar(driver, banco, empresas, usuarios)
    for grupo, totais in grafo.resumo(driver, banco).items():
        print(f"{grupo}:")
        for tipo, total in totais.items():
            print(f"  {tipo}: {total}")
    driver.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001
        sys.exit(f"Falhou: {error}")
