"""
Local storage using SQLite (embedded, zero setup) + ChromaDB (local vector store).
Nothing runs externally. All data lives in .devmemory/ inside the repo.
"""
import logging
from contextlib import contextmanager
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session, DeclarativeBase

logger = logging.getLogger(__name__)

# One engine per repo path — cached so we don't recreate on every request
_engines: dict[str, any] = {}
_session_factories: dict[str, any] = {}
_chroma_clients: dict[str, any] = {}


class Base(DeclarativeBase):
    pass


def get_engine(db_path: str):
    if db_path not in _engines:
        _engines[db_path] = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False},
            echo=False,
        )
        Base.metadata.create_all(_engines[db_path])
        logger.info(f"SQLite initialized: {db_path}")
    return _engines[db_path]


def get_session_factory(db_path: str):
    if db_path not in _session_factories:
        engine = get_engine(db_path)
        _session_factories[db_path] = sessionmaker(engine, expire_on_commit=False)
    return _session_factories[db_path]


@contextmanager
def get_db(db_path: str):
    factory = get_session_factory(db_path)
    session: Session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_chroma_client(vector_dir: str):
    if vector_dir not in _chroma_clients:
        import chromadb
        _chroma_clients[vector_dir] = chromadb.PersistentClient(path=vector_dir)
        logger.info(f"ChromaDB initialized: {vector_dir}")
    return _chroma_clients[vector_dir]


def get_collection(vector_dir: str, name: str = "commits"):
    client = get_chroma_client(vector_dir)
    return client.get_or_create_collection(
        name=name,
        metadata={"hnsw:space": "cosine"},
    )
