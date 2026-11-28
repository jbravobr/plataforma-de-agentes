import { useRoutes, type RouteObject } from "react-router";
import { OIDC_CALLBACK_PATH } from "../auth/oidc";
import { BuilderPage, BuilderRequestPage } from "../pages/BuilderPage";
import { CasePage } from "../pages/CasePage";
import { CatalogPage } from "../pages/CatalogPage";
import { CritiquePage } from "../pages/CritiquePage";
import { DashboardPage } from "../pages/DashboardPage";
import { EvalRunPage } from "../pages/EvalRunPage";
import { JiraPage, JiraReturnPage } from "../pages/JiraPage";
import { LoginPage, OidcCallbackPage } from "../pages/LoginPage";
import {
  MandateContentTab,
  MandateHistoryTab,
  MandateOriginTab,
  MandatePage,
  MandateVersionsTab,
} from "../pages/MandatePage";
import { ImportRovoPage, MandatesPage, NewMandatePage, NotFoundPage } from "../pages/MandatesPage";
import { ProposalPage } from "../pages/ProposalPage";
import { ProposalsPage } from "../pages/ProposalsPage";
import { RunAgentPage } from "../pages/RunAgentPage";
import { RunPage } from "../pages/RunPage";
import { RunWorkflowPage } from "../pages/RunWorkflowPage";
import { RunsPage } from "../pages/RunsPage";
import {
  SuiteAgreementTab,
  SuiteCasesTab,
  SuiteCritiquesTab,
  SuiteEvalRunsTab,
  SuitePage,
} from "../pages/SuitePage";
import { NewSuitePage, SuitesPage } from "../pages/SuitesPage";
import { RequireSession } from "./Shell";

export const routes: RouteObject[] = [
  { path: "/entrar", element: <LoginPage /> },
  { path: OIDC_CALLBACK_PATH, element: <OidcCallbackPage /> },
  {
    element: <RequireSession />,
    children: [
      { index: true, element: <DashboardPage /> },
      { path: "executar", element: <RunAgentPage /> },
      { path: "executar-workflow", element: <RunWorkflowPage /> },
      { path: "catalogo", element: <CatalogPage /> },
      { path: "builder", element: <BuilderPage /> },
      { path: "builder/:requestId", element: <BuilderRequestPage /> },
      { path: "execucoes", element: <RunsPage /> },
      { path: "execucoes/:runId", element: <RunPage /> },
      { path: "propostas", element: <ProposalsPage /> },
      { path: "propostas/:proposalId", element: <ProposalPage /> },
      { path: "jira", element: <JiraPage /> },
      { path: "jira/retorno", element: <JiraReturnPage /> },
      { path: "gabaritos", element: <SuitesPage /> },
      { path: "gabaritos/novo", element: <NewSuitePage /> },
      {
        path: "gabaritos/:suiteId",
        element: <SuitePage />,
        children: [
          { index: true, element: <SuiteCasesTab /> },
          { path: "criticas", element: <SuiteCritiquesTab /> },
          { path: "execucoes", element: <SuiteEvalRunsTab /> },
          { path: "concordancia", element: <SuiteAgreementTab /> },
        ],
      },
      { path: "gabaritos/:suiteId/criticas/:critiqueId", element: <CritiquePage /> },
      { path: "casos/:caseId", element: <CasePage /> },
      { path: "execucoes-gabarito/:evalRunId", element: <EvalRunPage /> },
      { path: "regras", element: <MandatesPage /> },
      { path: "regras/nova", element: <NewMandatePage /> },
      { path: "regras/importar", element: <ImportRovoPage /> },
      {
        path: "regras/:mandateId",
        element: <MandatePage />,
        children: [
          { index: true, element: <MandateContentTab /> },
          { path: "versoes", element: <MandateVersionsTab /> },
          { path: "historico", element: <MandateHistoryTab /> },
          { path: "origem", element: <MandateOriginTab /> },
        ],
      },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];

export function AppRoutes() {
  return useRoutes(routes);
}
