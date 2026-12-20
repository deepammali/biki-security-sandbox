import { ApiError, NetworkError } from "../api/client";

export function describe(error: unknown): string {
  if (error instanceof ApiError) return `${error.status}: ${error.detail}`;
  if (error instanceof NetworkError) return "No answer from the server";
  return "Something went wrong";
}

export function Problem({ error }: { error: unknown }) {
  if (!error) return null;
  return <p className="problem" role="alert">{describe(error)}</p>;
}
