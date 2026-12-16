import { useEffect, useRef, useState } from "react";
import { WORKFLOWS, api, cadastros, execucoes } from "../api";
import { CampoEmPilha, ComLeitura, camposDe, mensagem, useLeitura, type Problema } from "../pecas";

type Props = {
  avisar: (t: string) => void;
  workflow?: number;
  card?: string;
  rotulo?: string;
  classe?: string;
  nome?: string;
};

// O botão que abre o diálogo de disparo. A execução nasce na fila e a tela vai para ela.
export function Disparar({ avisar, workflow, card, rotulo = "Disparar workflow", classe = "b red", nome }: Props) {
  const [aberto, setAberto] = useState(false);
  return (
    <>
      <button type="button" className={classe} aria-label={nome} onClick={() => setAberto(true)}>
        {rotulo}
      </button>
      {aberto && <DialogoDisparo avisar={avisar} workflow={workflow} card={card} fechar={() => setAberto(false)} />}
    </>
  );
}

type Form = { workflow: number | null; card: string; direcionamento: string; texto: string };

function DialogoDisparo({ avisar, workflow, card, fechar }: { avisar: (t: string) => void; workflow?: number; card?: string; fechar: () => void }) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const [workflows] = useLeitura(() => cadastros.listar(WORKFLOWS));
  const [atlassian] = useLeitura(() => api.lerAtlassian());
  const [f, setF] = useState<Form>({ workflow: workflow ?? null, card: card ?? "", direcionamento: "", texto: "" });
  const [problema, setProblema] = useState<Problema | null>(null);
  const [enviando, setEnviando] = useState(false);
  const erro = camposDe(problema);
  useEffect(() => {
    dialogo.current?.showModal();
  }, []);
  // Sem a conexão Atlassian, o card não tem de onde vir: o arquiteto cola o texto dele.
  const colar = atlassian.tipo === "ok" && atlassian.corpo === null;
  return (
    <dialog ref={dialogo} aria-labelledby="titulo-disparo" onClose={fechar} onClick={(e) => e.target === dialogo.current && fechar()}>
      <ComLeitura leitura={workflows}>
        {(ws) => {
          const escolhido = f.workflow ?? ws[0]?.numero ?? null;
          return (
            <form
              className="dlg"
              noValidate
              onSubmit={async (e) => {
                e.preventDefault();
                if (escolhido === null) return;
                setEnviando(true);
                const r = await execucoes.disparar({
                  workflow: escolhido,
                  card: f.card,
                  direcionamento: f.direcionamento,
                  texto_do_card: colar ? f.texto : null,
                });
                setEnviando(false);
                if (r.tipo !== "ok") return setProblema(r);
                avisar(`Execução #${r.corpo.id} disparada sobre ${r.corpo.card.chave}.`);
                location.hash = `#execucao/${r.corpo.id}`;
              }}
            >
              <h2 id="titulo-disparo">Disparar workflow</h2>
              {problema && (
                <div className="erro" role="alert">
                  {mensagem(problema)}
                </div>
              )}
              {ws.length === 0 ? (
                <p className="vazio">
                  Nenhum workflow ainda. Crie o primeiro em <a href="#workflows">Workflows</a>.
                </p>
              ) : (
                <>
                  <CampoEmPilha campo="workflow" rotulo="Workflow" erro={erro.workflow}>
                    {(l) => (
                      <select id="workflow" value={escolhido ?? ""} onChange={(e) => setF({ ...f, workflow: Number(e.target.value) })} {...l}>
                        {ws.map((w) => (
                          <option key={w.numero} value={w.numero}>
                            {w.conteudo.nome}
                          </option>
                        ))}
                      </select>
                    )}
                  </CampoEmPilha>
                  <CampoEmPilha campo="card" rotulo="Card do Jira" dica="A chave do card, como PSR-482." erro={erro.card}>
                    {(l) => <input id="card" type="text" placeholder="PSR-482" autoComplete="off" value={f.card} onChange={(e) => setF({ ...f, card: e.target.value })} {...l} />}
                  </CampoEmPilha>
                  {colar && (
                    <CampoEmPilha
                      campo="texto_do_card"
                      rotulo="Texto do card"
                      dica="A conexão Atlassian não está configurada, então cole aqui o card. A primeira linha vira o título."
                      erro={erro.texto_do_card}
                    >
                      {(l) => <textarea id="texto_do_card" rows={6} value={f.texto} onChange={(e) => setF({ ...f, texto: e.target.value })} {...l} />}
                    </CampoEmPilha>
                  )}
                  <CampoEmPilha campo="direcionamento" rotulo="Direcionamento" dica="O que os agentes devem priorizar ou evitar. Vai a todas as fases." erro={erro.direcionamento}>
                    {(l) => (
                      <textarea
                        id="direcionamento"
                        rows={4}
                        placeholder="Ex.: priorize o RabbitMQ que já temos; o time não opera Kafka em produção."
                        value={f.direcionamento}
                        onChange={(e) => setF({ ...f, direcionamento: e.target.value })}
                        {...l}
                      />
                    )}
                  </CampoEmPilha>
                </>
              )}
              <div className="acoes">
                {ws.length > 0 && (
                  <button type="submit" className="b red" disabled={enviando}>
                    Disparar
                  </button>
                )}
                <button type="button" className="b lin" onClick={fechar}>
                  Cancelar
                </button>
              </div>
            </form>
          );
        }}
      </ComLeitura>
    </dialog>
  );
}
