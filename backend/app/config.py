"""Lê a connection string do MongoDB do arquivo .env.

O nome do banco vem dentro da própria connection string (ex.: ...mongodb.net/finbot).
"""
import os
import sys
from pathlib import Path

import certifi
import dns.resolver
from dotenv import load_dotenv

# O .env fica na pasta backend/, ao lado de requirements.txt
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

# No Windows, o Python pode não reconhecer a autoridade que assina o certificado do Neo4j Aura.
# A lista do certifi resolve, sem desligar a verificação de segurança.
os.environ.setdefault("SSL_CERT_FILE", certifi.where())

# Em algumas redes (empresa/VPN) o DNS local recusa a consulta SRV que o endereço
# "mongodb+srv://" do Atlas precisa. Usar DNS públicos primeiro evita esse erro.
_resolver = dns.resolver.Resolver(configure=True)
_resolver.nameservers = ["8.8.8.8", "1.1.1.1", *_resolver.nameservers]
dns.resolver.default_resolver = _resolver


def require_mongo_uri() -> str:
    uri = os.environ.get("MONGODB_URI")
    if not uri:
        sys.exit("MONGODB_URI não configurada no arquivo backend/.env.")
    return uri


def require_redis_url() -> str:
    url = os.environ.get("REDIS_URL")
    if not url:
        sys.exit("REDIS_URL não configurada no arquivo backend/.env.")
    return url


def require_neo4j() -> tuple[str, str, str, str]:
    """Devolve (uri, usuário, senha, banco) do Neo4j."""
    nomes = ("NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD")
    faltando = [nome for nome in nomes if not os.environ.get(nome)]
    if faltando:
        sys.exit(f"{', '.join(faltando)} não configurada(s) no arquivo backend/.env.")
    uri, usuario, senha = (os.environ[nome] for nome in nomes)
    return uri, usuario, senha, os.environ.get("NEO4J_DATABASE", "neo4j")
