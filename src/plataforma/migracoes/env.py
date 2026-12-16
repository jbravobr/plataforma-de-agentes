from alembic import context
from sqlalchemy import create_engine, event

url = context.config.get_main_option("sqlalchemy.url")
# O erro de um comando não repete os parâmetros: na migração dos segredos, eles levam o segredo.
engine = create_engine(url, hide_parameters=True)
# O que um UPDATE apaga vira zeros no arquivo, e não espaço livre com o valor antigo. O pragma vai
# na conexão crua, ao abrir: um comando antes do configure abriria uma transação que o alembic
# usaria sem fazer commit.
event.listen(engine, "connect", lambda crua, _: crua.execute("PRAGMA secure_delete=ON"))
with engine.connect() as conexao:
    context.configure(connection=conexao, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
if context.config.attributes.get("compactar"):
    # Depois do commit e fora da transação: o VACUUM reescreve o arquivo sem as páginas livres,
    # e o checkpoint esvazia o -wal, onde o texto claro trocado ainda poderia estar.
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as livre:
        livre.exec_driver_sql("VACUUM")
        livre.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
engine.dispose()
