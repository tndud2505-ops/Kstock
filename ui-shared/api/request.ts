export type ApiRequestFn = <T>(path: string, init?: RequestInit) => Promise<T>;
