"""Grafo de fornecedores no Neo4j, montado a partir do MongoDB.

    (Usuario)-[:ACESSA]->(Empresa)-[:COMPRA_DE]->(Fornecedor)-[:FORNECE]->(Categoria)

O MongoDB continua sendo a fonte da verdade. O Neo4j guarda só as ligações.
Só entram no grafo as empresas que aceitaram participar (participaRecomendacoes).
"""
from neo4j import Driver, ManagedTransaction
from pymongo.database import Database

ROTULOS = ("Usuario", "Empresa", "Fornecedor", "Categoria")

# Impedem nós repetidos e criam o índice que o MERGE usa
RESTRICOES = (
    "CREATE CONSTRAINT usuario_id IF NOT EXISTS FOR (n:Usuario) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT empresa_id IF NOT EXISTS FOR (n:Empresa) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT fornecedor_nome IF NOT EXISTS FOR (n:Fornecedor) REQUIRE n.nome IS UNIQUE",
    "CREATE CONSTRAINT categoria_nome IF NOT EXISTS FOR (n:Categoria) REQUIRE n.nome IS UNIQUE",
)

# MERGE = "cria se não existir, senão reaproveita". É ele que faz duas empresas que compram
# do mesmo fornecedor apontarem para o MESMO nó, e é essa ligação que o grafo explora.
CRIAR_EMPRESAS = """
UNWIND $empresas AS e
MERGE (empresa:Empresa {id: e.id})
// "name" repete o nome só para o visualizador do Neo4j usá-lo como legenda do vértice
SET empresa.nome = e.nome, empresa.name = e.nome, empresa.segmento = e.segmento
WITH empresa, e
UNWIND e.fornecedores AS f
MERGE (fornecedor:Fornecedor {nome: f.nome})
MERGE (categoria:Categoria {nome: f.categoria})
MERGE (empresa)-[:COMPRA_DE]->(fornecedor)
MERGE (fornecedor)-[:FORNECE]->(categoria)
"""

# Usuários de empresas que não participam não são encontrados pelo MATCH e ficam de fora
CRIAR_USUARIOS = """
UNWIND $usuarios AS u
MATCH (empresa:Empresa {id: u.empresaId})
MERGE (usuario:Usuario {id: u.id})
SET usuario.nome = u.nome, usuario.name = u.nome
MERGE (usuario)-[:ACESSA]->(empresa)
"""


def ler_do_mongodb(db: Database) -> tuple[list[dict], list[dict]]:
    """Lê só o necessário: nada de e-mail, senha ou valores vai para o grafo."""
    empresas = [
        {
            "id": str(e["_id"]),
            "nome": e["nome"],
            "segmento": e["segmento"],
            "fornecedores": e.get("fornecedores", []),
        }
        for e in db.empresas.find({"participaRecomendacoes": True})
    ]
    usuarios = [
        {"id": str(u["_id"]), "nome": u["nome"], "empresaId": str(u["empresaId"])}
        for u in db.usuarios.find({}, {"nome": 1, "empresaId": 1})
    ]
    return empresas, usuarios


def _recriar(tx: ManagedTransaction, empresas: list[dict], usuarios: list[dict]) -> None:
    # Apaga só os nós deste projeto (DETACH apaga também os relacionamentos deles)
    tx.run("MATCH (n) WHERE any(r IN labels(n) WHERE r IN $rotulos) DETACH DELETE n", rotulos=list(ROTULOS))
    tx.run(CRIAR_EMPRESAS, empresas=empresas)
    tx.run(CRIAR_USUARIOS, usuarios=usuarios)


def carregar(driver: Driver, banco: str, empresas: list[dict], usuarios: list[dict]) -> None:
    """Recria o grafo em uma única transação: ou muda tudo, ou nada muda."""
    with driver.session(database=banco) as sessao:
        for restricao in RESTRICOES:
            sessao.run(restricao).consume()
        sessao.execute_write(_recriar, empresas, usuarios)


def resumo(driver: Driver, banco: str) -> dict[str, dict[str, int]]:
    """Quantos vértices e relacionamentos existem, por tipo."""
    with driver.session(database=banco) as sessao:
        vertices = {
            linha["tipo"]: linha["total"]
            for linha in sessao.run("MATCH (n) RETURN labels(n)[0] AS tipo, count(*) AS total ORDER BY tipo")
        }
        relacionamentos = {
            linha["tipo"]: linha["total"]
            for linha in sessao.run("MATCH ()-[r]->() RETURN type(r) AS tipo, count(*) AS total ORDER BY tipo")
        }
    return {"vertices": vertices, "relacionamentos": relacionamentos}
