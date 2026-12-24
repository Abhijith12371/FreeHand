// Lets Freehand (or any app that knows the key) use a model on Cloudflare Workers AI.
// Needs a Workers AI binding named AI and a secret named API_KEY.
const VERSION = 2; // Freehand checks this, to notice when old code is still deployed
const MODEL = "@cf/google/gemma-4-26b-a4b-it"; // others: https://developers.cloudflare.com/workers-ai/models/

export default {
    async fetch(request, env) {
        // Check the API key (also refuses everyone if the secret is missing)
        if (!env.API_KEY || request.headers.get("Authorization") !== `Bearer ${env.API_KEY}`) {
            return json({ error: "Unauthorized" }, 401);
        }
        if (request.method !== "POST" || new URL(request.url).pathname !== "/") {
            return json({ error: "Not allowed" }, 405);
        }

        let body;
        try {
            body = await request.json();
        } catch {
            return json({ error: "The request body must be valid JSON" }, 400);
        }
        const { prompt, systemPrompt } = body ?? {};
        const history = Array.isArray(body?.history) ? body.history : [];
        if (!prompt) return json({ error: "Prompt is required" }, 400);

        const model = String(body.model || MODEL);
        if (!model.startsWith("@cf/")) return json({ error: "Unknown model" }, 400);

        const messages = [
            ...(systemPrompt ? [{ role: "system", content: systemPrompt }] : []),
            ...history,
            { role: "user", content: prompt },
        ];

        try {
            // "options" are extra model settings, such as temperature or response_format
            const result = await env.AI.run(model, { max_completion_tokens: 2000, ...body.options, messages });
            const text = result.response ?? result.choices?.[0]?.message?.content;
            if (!text) return json({ error: "The model sent no text", version: VERSION }, 502);
            return json({ response: text, version: VERSION, usage: result.usage });
        } catch (err) {
            const usedUp = /neurons|4006/i.test(err.message);
            return json({ error: "Failed to generate text", details: err.message, version: VERSION }, usedUp ? 429 : 500);
        }
    },
};

function json(data, status = 200) {
    return new Response(JSON.stringify(data), {
        status,
        headers: { "Content-Type": "application/json" },
    });
}
