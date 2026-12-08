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


# Privacidade: um fornecedor só é indicado se pelo menos esse número de negócios parecidos o usa
MINIMO_DE_NEGOCIOS = 3

# Recomendação (filtragem colaborativa) percorrendo o grafo:
#   minha empresa -> fornecedor em comum <- negócio parecido -> fornecedor que eu não uso
# Parecido = mesmo segmento e pelo menos um fornecedor em comum
RECOMENDAR = """
MATCH (minha:Empresa {id: $empresaId})-[:COMPRA_DE]->(:Fornecedor)<-[:COMPRA_DE]-(parecida:Empresa)
WHERE parecida <> minha AND parecida.segmento = minha.segmento
WITH DISTINCT minha, parecida
MATCH (parecida)-[:COMPRA_DE]->(novo:Fornecedor)
WHERE NOT (minha)-[:COMPRA_DE]->(novo)
WITH minha, novo, count(DISTINCT parecida) AS negocios
WHERE negocios >= $minimo
MATCH (novo)-[:FORNECE]->(categoria:Categoria)
OPTIONAL MATCH (minha)-[:COMPRA_DE]->(atual:Fornecedor)-[:FORNECE]->(categoria)
RETURN novo.nome AS fornecedor,
       categoria.nome AS categoria,
       negocios AS negociosParecidos,
       collect(DISTINCT atual.nome) AS voceHojeCompraDe
ORDER BY negociosParecidos DESC, fornecedor
"""


def recomendar_fornecedores(driver: Driver, banco: str, empresa_id: str) -> list[dict] | None:
    """Fornecedores usados por negócios parecidos. Devolve None se a empresa não está no grafo.

    A resposta traz só quantos negócios usam cada fornecedor, nunca quais.
    """
    with driver.session(database=banco) as sessao:
        if sessao.run("MATCH (e:Empresa {id: $id}) RETURN e.id", id=empresa_id).single() is None:
            return None
        resultado = sessao.run(RECOMENDAR, empresaId=empresa_id, minimo=MINIMO_DE_NEGOCIOS)
        return [linha.data() for linha in resultado]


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
