export type ApiEnvelope<T> = {
  ok: boolean;
  data: T;
  total?: number;
  error?: string;
  message?: string;
};
