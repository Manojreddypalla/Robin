import { z, type ZodType, type infer as Infer } from 'zod';
import { emit, rpc } from '../transport';

// Upstream's model/provider port is implemented by the existing Python registry.
// The Node process has no provider keys and never chooses a different model.
export function getModel(): string { return 'robin-selected-provider'; }

export function trimPrompt(prompt: string, _contextSize?: number): string {
  const limit = Number(process.env.ROBIN_RESEARCH_CONTEXT_CHARS || 12000);
  return prompt.length <= limit ? prompt : prompt.slice(0, limit) + '\n[Context truncated by Robin]';
}

export async function generateObject<T extends ZodType>(options: {
  model: unknown;
  system: string;
  prompt: string;
  schema: T;
  abortSignal?: AbortSignal;
}): Promise<{ object: Infer<T> }> {
  options.abortSignal?.throwIfAborted();
  const object = options.schema.parse(await rpc('model', {
    system: options.system,
    prompt: trimPrompt(options.prompt),
    schema: z.toJSONSchema(options.schema),
  }));
  options.abortSignal?.throwIfAborted();
  if (object && typeof object === 'object' && 'learnings' in object)
    emit({ type: 'learnings', learnings: object.learnings });
  return { object };
}
