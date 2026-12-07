"""Conexão com o Neo4j. Um único driver é criado e reaproveitado."""
from functools import lru_cache

from neo4j import Driver, GraphDatabase

from .config import require_neo4j


@lru_cache(maxsize=1)
def get_driver() -> Driver:
    uri, usuario, senha, _ = require_neo4j()
    return GraphDatabase.driver(uri, auth=(usuario, senha))


def nome_do_banco() -> str:
    return require_neo4j()[3]
