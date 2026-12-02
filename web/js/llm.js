// Chat completions against OpenRouter or any OpenAI-compatible endpoint, straight from the browser.
// The key goes only to the endpoint the user chose.

const REQUEST_TIMEOUT_MS = 240_000;

export class LLM {
  constructor({ baseUrl, apiKey }) {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    this.apiKey = apiKey;
    this.openrouter = /openrouter\.ai/.test(this.baseUrl);
  }

  // effort: "off" | "minimal" | "low" | "medium" | "high"
  reasoning(effort) {
    if (this.openrouter) return { reasoning: effort === "off" ? { enabled: false } : { effort } };
    return effort === "off" ? {} : { reasoning_effort: effort };
  }

  async chat({ model, messages, tools, effort = "minimal", responseFormat, sessionId, signal, extra }) {
    const body = { model, messages, ...this.reasoning(effort), ...(extra || {}) };
    if (tools) body.tools = tools;
    if (responseFormat) body.response_format = responseFormat;
    if (this.openrouter) {
      // cheapest endpoint that supports every parameter sent (tools, structured output)
      body.provider = { sort: "price", require_parameters: true };
      body.usage = { include: true };
      if (sessionId) body.session_id = sessionId;
    }
    let lastError;
    for (let attempt = 0; attempt < 2; attempt++) {
      if (signal?.aborted) throw new Error("stopped");  // never start a request, or a retry, after Stop
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), REQUEST_TIMEOUT_MS);
      const onAbort = () => ctrl.abort();
      signal?.addEventListener("abort", onAbort);
      const started = performance.now();
      try {
        const res = await fetch(`${this.baseUrl}/chat/completions`, {
          method: "POST", signal: ctrl.signal,
          headers: {
            "Content-Type": "application/json", Authorization: `Bearer ${this.apiKey}`,
            ...(this.openrouter ? { "X-Title": "gaslight-lab",
                                    ...(typeof location !== "undefined" ? { "HTTP-Referer": location.origin } : {}) } : {}),
          },
          body: JSON.stringify(body),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.choices) {
          const msg = data.error?.message || `HTTP ${res.status}`;
          if (res.status === 401 || res.status === 402 || res.status === 400) throw Object.assign(new Error(msg), { fatal: true });
          throw new Error(msg);
        }
        const usage = { ...(data.usage || {}), provider: data.provider || null,
                        seconds: Math.round((performance.now() - started) / 100) / 10 };
        return { message: data.choices[0].message, usage };
      } catch (e) {
        if (signal?.aborted) throw new Error("stopped");
        if (e.fatal) throw e;
        lastError = e.name === "AbortError" ? new Error("the model did not answer in time") : e;
      } finally {
        clearTimeout(timer);
        signal?.removeEventListener("abort", onAbort);
      }
    }
    throw lastError;
  }

  // One structured answer: returns [parsed JSON, usage].
  async json({ model, system, user, schema, effort, sessionId, signal }) {
    const { message, usage } = await this.chat({
      model, effort, sessionId, signal,
      messages: [{ role: "system", content: system }, { role: "user", content: user }],
      responseFormat: { type: "json_schema", json_schema: { name: "answer", strict: true, schema } },
    });
    let content = (message.content || "").trim();
    if (content.startsWith("```")) content = content.replace(/^`+(json)?/, "").replace(/`+$/, "").trim();
    return [JSON.parse(content), usage];
  }
}

// Models OpenRouter offers that support tool calls (public list, no key needed).
export async function listModels() {
  const res = await fetch("https://openrouter.ai/api/v1/models");
  const data = await res.json();
  return data.data.filter(m => (m.supported_parameters || []).includes("tools")).map(m => m.id).sort();
}
