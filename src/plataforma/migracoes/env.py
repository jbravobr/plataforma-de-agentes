from alembic import context
from sqlalchemy import create_engine

url = context.config.get_main_option("sqlalchemy.url")
# O erro de um comando não repete os parâmetros: na migração dos segredos, eles levam o segredo.
engine = create_engine(url, hide_parameters=True)
with engine.connect() as conexao:
    context.configure(connection=conexao, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
