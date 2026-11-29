import { createInterface } from 'node:readline';

type Pending = { resolve: (value: unknown) => void; reject: (error: Error) => void };
const pending = new Map<number, Pending>();
let sequence = 0;
let start: (value: any) => void;
let initialized = false;
export const input = new Promise<any>(resolve => { start = resolve; });

export function emit(message: object): void {
  process.stdout.write(JSON.stringify(message) + '\n');
}

const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
lines.on('line', line => {
  try {
    const message = JSON.parse(line);
    if (!initialized) {
      initialized = true;
      start(message);
      return;
    }
    const request = pending.get(message.id);
    if (!request) return;
    pending.delete(message.id);
    if (message.error) request.reject(new Error(String(message.error)));
    else request.resolve(message.result);
  } catch {
    emit({ type: 'error', error: 'Invalid local research transport message.' });
    process.exit(1);
  }
});
lines.on('close', () => {
  for (const request of pending.values()) request.reject(new Error('Research host disconnected.'));
  pending.clear();
});

export function rpc(method: 'model' | 'search', params: object): Promise<any> {
  const id = ++sequence;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    emit({ type: 'request', id, method, params });
  });
}
