import test from "node:test";
import assert from "node:assert/strict";
import { createRobinOllama } from "./ollama-provider.mjs";

test("native adapter preserves the model and sets a bounded context per request", async () => {
  const saved = globalThis.fetch;
  let request;
  globalThis.fetch = async (_url, init) => {
    request = JSON.parse(init.body);
    return new Response(JSON.stringify({ model: request.model, created_at: new Date().toISOString(),
      message: { role: "assistant", content: "fixture answer" }, done: true, done_reason: "stop",
      eval_count: 2, prompt_eval_count: 3 }), { headers: { "content-type": "application/json" } });
  };
  try {
    const model = createRobinOllama({ baseURL: "http://127.0.0.1:11434/api", contextTokens: 8192 }).languageModel("selected-model");
    await model.doGenerate({ prompt: [{ role: "user", content: [{ type: "text", text: "fixture" }] }], maxOutputTokens: 128 });
    assert.equal(request.model, "selected-model");
    assert.equal(request.options.num_ctx, 8192);
    assert.equal(request.options.num_predict, 128);
  } finally { globalThis.fetch = saved; }
});
