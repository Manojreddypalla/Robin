// Thin adapter over the pinned upstream Ollama provider. Keep native context
// controls per request instead of changing the user's Ollama server/model.
import { createOllama } from "ollama-ai-provider-v2";
import { appendFileSync } from "node:fs";

export function createRobinOllama(options = {}) {
  const context = Math.max(4096, Math.min(16384, Number(options.contextTokens || 8192)));
  let requests = 0;
  return createOllama({
    baseURL: options.baseURL,
    headers: options.apiKey ? { Authorization: `Bearer ${options.apiKey}` } : undefined,
    fetch: async (url, init) => {
      if (init?.body && typeof init.body === "string") {
        if (++requests > 24) throw new Error("Robin local model request budget exceeded (24 requests). Narrow the task and retry.");
        const body = JSON.parse(init.body);
        body.options = { ...body.options, num_ctx: context,
          num_predict: Math.max(1, Math.min(4096, Number(body.max_output_tokens || 2048))),
          temperature: body.temperature ?? 0.2 };
        delete body.max_output_tokens;
        if (options.metricsPath) appendFileSync(options.metricsPath, JSON.stringify({
          request: requests, messageChars: JSON.stringify(body.messages || []).length,
          toolChars: JSON.stringify(body.tools || []).length,
          tools: (body.tools || []).map((tool) => tool.function?.name),
          context, outputLimit: body.options.num_predict,
        }) + "\n");
        init = { ...init, body: JSON.stringify(body) };
      }
      return fetch(url, init);
    },
  });
}
