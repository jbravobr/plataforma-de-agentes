from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from sqlalchemy import make_url

from plataforma.evaluation.graph import graph_serde
from plataforma.generation.graph import GENERATION_STATE_TYPES
from plataforma.proposals.graph import PROPOSAL_STATE_TYPES
from plataforma.workflows.run import WORKFLOW_STATE_TYPES


def conninfo(database_url: str) -> str:
    """URL do SQLAlchemy (postgresql+psycopg://) para a do psycopg (postgresql://)."""
    url = make_url(database_url).set(drivername="postgresql")
    return url.render_as_string(hide_password=False)


@contextmanager
def checkpointer(database_url: str) -> Iterator[PostgresSaver]:
    with psycopg.Connection.connect(
        conninfo(database_url), autocommit=True, prepare_threshold=0, row_factory=dict_row
    ) as connection:
        serde = graph_serde(*PROPOSAL_STATE_TYPES, *GENERATION_STATE_TYPES, *WORKFLOW_STATE_TYPES)
        yield PostgresSaver(connection, serde=serde)


def setup_checkpointer(database_url: str) -> None:
    """Tabelas do checkpointer; a biblioteca versiona as próprias migrações."""
    with checkpointer(database_url) as saver:
        saver.setup()
