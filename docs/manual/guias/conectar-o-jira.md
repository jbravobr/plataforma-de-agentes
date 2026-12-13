# Conectar o Jira

A plataforma lê as issues e as páginas do Confluence com a sua permissão na Atlassian. Cada pessoa conecta a própria conta uma vez. Sem conexão, os agentes não leem a issue e a execução é recusada.

## Conectar pela primeira vez

1. Clique em **Jira** no menu, na área **Configurações**.
2. Confira que a **Situação** diz **Não conectado**.
3. Clique em **Conectar o Jira**.

   ![Página Conectar Jira com a Situação Não conectado e o botão Conectar o Jira destacado.](../imagens/jira-01-nao-conectado.png)

4. Na página da Atlassian, entre com a sua conta, se ela pedir.
5. Leia as permissões que a Atlassian lista e aceite. As permissões incluem ler e editar issues e ler e publicar páginas do Confluence.
6. Espere a volta para a página **Conectar Jira**.

A página mostra o aviso **Jira conectado. As próximas execuções leem as issues com a sua permissão.** A **Situação** passa a **Conectado**.

![Página Conectar Jira com o aviso verde Jira conectado e o quadro com Situação Conectado, Conta Atlassian, Site (cloud id), Escrita no Jira Permitida, Publicar no Confluence Permitido, Atualizada em e o botão Desconectar.](../imagens/jira-02-conectado.png)

Na imagem, a conta e o site são de exemplo. A tela da Atlassian não aparece neste manual, porque as imagens vêm de um ambiente sem Atlassian.

O quadro diz o que a conexão permite:

- **Escrita no Jira**: **Permitida** deixa você aprovar uma correção de campo.
- **Publicar no Confluence**: **Permitido** deixa você aprovar uma publicação de página.

## Reconectar para aprovar propostas

Se a sua conexão só permite leitura, a página mostra um aviso amarelo e o botão **Reconectar o Jira**.

![Quadro da conexão com Situação Conectado, dois avisos amarelos sobre leitura apenas e sobre publicar no Confluence, Escrita no Jira Não permitida, Publicar no Confluence Não permitido e o botão Reconectar o Jira destacado.](../imagens/jira-03-somente-leitura.png)

1. Clique em **Reconectar o Jira**.
2. Na página da Atlassian, aceite as permissões que ela pedir.
3. Na volta, confira que **Escrita no Jira** diz **Permitida** e **Publicar no Confluence** diz **Permitido**.

Reconecte também quando a **Situação** for **Precisa reconectar**. Essa situação aparece quando o Jira recusa renovar o seu acesso.

## Desconectar

Clique em **Desconectar**. A plataforma apaga a sua conexão. As execuções seguintes são recusadas até você conectar de novo.

## Se a conexão não for concluída

A página **Conectar Jira** mostra um aviso com o motivo. Siga a linha que corresponde ao aviso:

| Aviso | O que fazer |
| --- | --- |
| O pedido de conexão venceu ou já foi usado. | Clique em **Conectar o Jira** de novo. O pedido vale 10 minutos. |
| Você recusou o acesso na Atlassian. Nada foi gravado. | Clique em **Conectar o Jira** e aceite as permissões. |
| A sua conta Atlassian não tem acesso ao site do Jira da organização. | Peça acesso ao site do Jira para quem administra a Atlassian. |
| A Atlassian recusou a troca do código ou não respondeu. | Tente conectar de novo. |
| Este servidor não tem o app OAuth da Atlassian configurado. | Avise quem opera a plataforma. Você não resolve pela web. |

![Aviso amarelo: Você recusou o acesso na Atlassian. Nada foi gravado. Abaixo, Código access_denied.](../imagens/referencia-jira-acesso-recusado.png)

O aviso do servidor sem app OAuth aparece logo depois do clique em **Conectar o Jira**, sem passar pela Atlassian:

![Aviso amarelo no quadro da conexão: Este servidor não tem o app OAuth da Atlassian configurado, então ainda não dá para conectar o Jira. Avise quem opera a plataforma (código jira_oauth_not_configured).](../imagens/referencia-oauth-nao-configurado.png)
