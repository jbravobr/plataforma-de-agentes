import type { ErrorBody } from "./types";

/** Erro da API já convertido na fronteira: status HTTP, código estável, mensagem e request_id. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string;

  constructor(status: number, code: string, message: string, requestId: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }

  static fromResponse(response: Response, body: unknown): ApiError {
    if (isErrorBody(body)) {
      return new ApiError(response.status, body.code, body.message, body.request_id);
    }
    const requestId = response.headers.get("X-Request-ID") ?? "-";
    return new ApiError(response.status, "http_error", `a API respondeu HTTP ${response.status}`, requestId);
  }

  static network(cause: unknown): ApiError {
    const error = new ApiError(0, "network_error", "não foi possível falar com a API", "-");
    error.cause = cause;
    return error;
  }
}

function isErrorBody(body: unknown): body is ErrorBody {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.code === "string" &&
    typeof value.message === "string" &&
    typeof value.request_id === "string"
  );
}

export function isApiError(error: unknown, code?: string): error is ApiError {
  return error instanceof ApiError && (code === undefined || error.code === code);
}

/** O problema de um campo num 422 do corpo do pedido. A API junta os problemas com "; " e
 * escreve cada um como `body.input.issue_key: <mensagem>`. */
export function fieldProblem(error: unknown, field: string): string | null {
  if (!isApiError(error, "validation_error")) return null;
  for (const problem of error.message.split("; ")) {
    const cut = problem.indexOf(": ");
    if (cut > 0 && problem.slice(0, cut).split(".").includes(field)) return problem.slice(cut + 2);
  }
  return null;
}
