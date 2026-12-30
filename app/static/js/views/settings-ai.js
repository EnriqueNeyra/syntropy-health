// Settings → AI: the AIs connected for Ask (models on this computer, providers with your own key, AI apps you're signed
// in to here), which one is the default, connecting more, and access for other AI apps (MCP). Any number can be
// connected; Ask's model menu switches between all of them.
import { del, get, post, put } from "../api.js";
import { $, confirmDialog, fmtDate, fmtSince, html, icon, modal, mount, onAction, plural, toast, withInfo, copyText, atOnce, busy, hold, onReturn } from "../ui.js";
import { askAiProvider, sentTo, saveAi, vendorKey, whoGets } from "../consent.js";
import { logo, logoId } from "../ai-logos.js";
import { openModelPicker } from "../model-picker.js";
import { PHONE_ASKS, askPassword } from "../phone-password.js";

const TOKEN_PLACEHOLDER = "YOUR_TOKEN";
const HOSTED = ["anthropic", "openai", "gemini", "openrouter", "xai", "mistral", "groq", "deepseek", "together", "fireworks", "cerebras"];
const NAME = { anthropic: "Anthropic", openai: "OpenAI", gemini: "Google Gemini", openrouter: "OpenRouter", xai: "xAI",
  mistral: "Mistral", groq: "Groq", deepseek: "DeepSeek", together: "Together AI", fireworks: "Fireworks AI", cerebras: "Cerebras",
  custom: "Other service" };
const BLURB = { anthropic: "Claude", openai: "GPT and o-series", gemini: "Gemini", openrouter: "Hundreds of models, one key",
  xai: "Grok", mistral: "Mistral and Codestral", groq: "Fast open models", deepseek: "DeepSeek's own models", together: "Open models",
  fireworks: "Open models", cerebras: "Fast open models", custom: "Any OpenAI-compatible API" };
const KEY_URL = { anthropic: "https://platform.claude.com/settings/keys", openai: "https://platform.openai.com/api-keys",
  gemini: "https://aistudio.google.com/apikey", openrouter: "https://openrouter.ai/keys", xai: "https://console.x.ai",
  mistral: "https://console.mistral.ai/api-keys", groq: "https://console.groq.com/keys", deepseek: "https://platform.deepseek.com/api_keys",
  together: "https://api.together.ai/settings/api-keys", fireworks: "https://fireworks.ai/account/api-keys", cerebras: "https://cloud.cerebras.ai" };

const SMALL_WINDOW = 12000;    // tokens; below this Ask offers the model fewer lookups
const gb = (bytes) => (bytes ? `${(bytes / 1e9).toFixed(bytes >= 1e10 ? 0 : 1)} GB` : "");

/** Where an AI sends what Ask gives it, in a sentence. `scans` when it may be shown scans. */
function whereText(c, scans) {
  if (c.kind === "local" && c.address?.private) return "Nothing leaves your network.";    // only when the server has said so
  return `Questions and ${c.tools === false ? "a summary of the record" : "the records it looks up"} go to ${sentTo(c)}${scans ? ", and so does the picture on screen when you ask from a scan" : ""}.`;
}

/** Whether a model looks up what it needs or answers from a summary, where that's known. */
function toolsText(c) {
  if (c.kind === "agent" || c.tools == null) return "";
  return c.tools ? "It can't change anything." : "It can't use tools, so it answers from a short summary of your data.";
}

/** Rows that belong together, under one heading (as in settings.js). */
const section = (title, rows, { action = "", foot = "", tip = "" } = {}) => html`<section class="set-group"><header><h3>${tip ? withInfo(title, tip) : title}</h3>${action}</header>
  <div class="set-list">${rows}</div>${foot ? html`<p class="set-foot">${foot}</p>` : ""}</section>`;

// What Claude Desktop reaches a server on another computer through. An exact version, since npx runs it with the person's
// token. Nothing updates it by itself: https://github.com/punkpeye/mcp-remote/releases
const MCP_REMOTE = "mcp-remote@0.19.0";

// Setup for the MCP apps we've tested. The first runs Syntropy Health's MCP server directly on this computer; the rest
// connect over HTTP with a token, from this computer or any other that can reach it. [name, how, code, needs token]
function snippets(url, token, local) {
  const t = token || TOKEN_PLACEHOLDER;
  const insecure = url.startsWith("http://") && !/^http:\/\/(localhost|127\.0\.0\.1)/.test(url);
  const remoteArgs = ["-y", MCP_REMOTE, url, "--header", "Authorization:${SYNTROPY_AUTH}", ...(insecure ? ["--allow-http"] : [])];
  const desktopHow = "In Claude: Settings → Developer → Edit Config. Add this to claude_desktop_config.json, then restart Claude.";
  const json = (v) => JSON.stringify(v, null, 2);
  const httpServer = { url, headers: { Authorization: `Bearer ${t}` } };
  return [
    ...(local ? [["Claude Desktop", `${desktopHow} It needs no token, so to stop it, remove it from that file.`, json({ mcpServers: { "syntropy-health": local } }), false]] : []),
    ["Claude Code", "Run in a terminal. To remove it: claude mcp remove syntropy-health",
      `claude mcp add --scope user --transport http syntropy-health ${url} --header "Authorization: Bearer ${t}"`, true],
    ["Codex CLI", "Run in a terminal, then start codex.",
      `export SYNTROPY_TOKEN="${t}"\ncodex mcp add syntropy-health --url ${url} --bearer-token-env-var SYNTROPY_TOKEN`, true],
    ["Antigravity CLI", "Run in a terminal. To remove it: agy mcp remove syntropy-health",
      `agy mcp add --header "Authorization: Bearer ${t}" syntropy-health ${url}`, true],
    ["Cursor", "Add to ~/.cursor/mcp.json:",
      json({ mcpServers: { "syntropy-health": httpServer } }), true],
    ["VS Code", "Add to .vscode/mcp.json, or run MCP: Open User Configuration:",
      json({ servers: { "syntropy-health": { type: "http", ...httpServer } } }), true],
    ["Windsurf", "Add to ~/.codeium/windsurf/mcp_config.json, then refresh MCP servers in Cascade:",
      json({ mcpServers: { "syntropy-health": { serverUrl: url, headers: httpServer.headers } } }), true],
    ["LM Studio", "In LM Studio: Program → Install → Edit mcp.json.", json({ mcpServers: { "syntropy-health": httpServer } }), true],
    ["Goose", "Add under extensions: in ~/.config/goose/config.yaml:",
      `extensions:\n  syntropy-health:\n    type: streamable_http\n    name: syntropy-health\n    uri: ${url}\n    headers:\n      Authorization: Bearer ${t}\n    enabled: true\n    timeout: 300`, true],
    ["Claude Desktop, another computer", `${desktopHow} Needs Node.js on that computer.`,
      json({ mcpServers: { "syntropy-health": { command: "npx", args: remoteArgs, env: { SYNTROPY_AUTH: `Bearer ${t}` } } } }), true],
    ["ChatGPT", "ChatGPT only connects to public HTTPS apps that sign in with OAuth, which isn't supported yet. To use your ChatGPT plan, add Codex CLI as an AI for Ask.", "", false],
  ];
}

export async function renderAiTab(body, { state, redraw }) {
  const everyones = Promise.all([get("/api/agents/tokens"), get("/api/profiles")]);
  everyones.catch(() => {});      // said where it's waited for
  const owners = state.status?.account?.owner === false ? [] : [get("/api/agents/local-command"), get("/api/ai/agents", { last: true }, { fresh: true })].map((asked) => asked.catch(() => null));
  const cfg = await get("/api/ai/config", { chat: true }, { fresh: true });
  // Connecting an AI is the owner's (it serves everyone); anyone switches between them and agrees for themselves.
  const owner = cfg.can_configure !== false;
  const [[{ tokens }, { profiles }], local = null, last = null] = await Promise.all([everyones, ...(owner ? owners : [])]);
  const url = `${location.origin}/mcp`;
  const providers = Object.fromEntries(cfg.providers.map((p) => [p.id, p]));
  // Finding AI apps means asking each one's own program, which can take seconds: the page starts with what was found last
  // time, and is corrected once they've answered.
  let agents = { agents: [], available: false, ...last, looking: Boolean(last?.available), failed: owner && !last };
  let detected = null;          // local AI servers found on this computer, once the scan finishes
  let scanning = true;

  /** Resolves to what to send with the AI's settings, which saves the agreement along with them, or to null if they don't agree. */
  const consent = async (name, vendor) => {
    if (cfg.cloud_acks.some((a) => a.vendor === vendor)) return {};
    await scansKnown;
    return (await askAiProvider(name, vendor, scansOn() || scansFailed ? "later" : "")) ? { acknowledged: true, vendor } : null;
  };
  let scanChoices = [];
  let scansFailed = false;      // they couldn't be had: then nobody is told that scans aren't seen
  let scansKnown = null;        // resolves once they're here
  const scansOn = () => scanChoices.some((c) => c.on);
  const isDefault = (id, agent) => cfg.configured && (agent ? cfg.provider === "agent" && cfg.agent_id === agent : cfg.provider === id);

  // A local model with little room at once: what that does to answers, and how to give it more.
  let context = null;
  const windowNote = () => {
    if (!context?.measured || context.tokens >= SMALL_WINDOW) return "";
    return html`<span id="ai-window">${cfg.model} has room for about ${context.tokens.toLocaleString()} tokens, so answers can miss things.
      ${context.server === "ollama" ? "For more, raise the context length in Ollama's settings." : "For more, load it with a larger context length."}</span>`;
  };
  // ------------------------------------------------------------------ what Ask answers with
  const whereHint = () => html`${whereText(cfg, scansOn())} ${toolsText(cfg)} ${windowNote()}`;
  const defaultRow = () => {
    if (!cfg.configured) {
      // Either nothing is connected, or an AI app already signed in here was found and hasn't been chosen yet.
      const found = connectedRows().length > 0;
      return html`<div class="set-row ai-default off"><div class="set-label"><div class="set-title">${found ? "Choose an AI for Ask" : "Ask needs an AI"}</div>
          <div class="set-hint">${!owner ? "The server's owner hasn't connected one yet." : found ? "Make one below the default." : "Nothing is sent anywhere until you add one."}</div></div>
        ${owner && !found ? html`<div class="set-control"><button class="btn btn-sm btn-primary" data-action="add-ai">Add an AI</button></div>` : ""}</div>`;
    }
    const id = logoId({ provider: cfg.provider, agent: cfg.agent_id, label: cfg.label });
    return html`<div class="set-row ai-default"><div class="set-label"><div class="set-title">${owner ? "Default model" : "Your model"}</div>
        <div class="set-hint">${whereHint()}</div></div>
      <div class="set-control"><button class="btn ai-default-pick" id="default-pick" aria-haspopup="dialog" aria-expanded="false" title="${cfg.label}">
          ${logo(id, cfg.label, "", cfg.kind === "local" ? "monitor" : "globe")}<span class="truncate">${cfg.model_name || cfg.model}</span>${icon("chevronDown")}</button>
        ${owner ? html`<button class="btn btn-ghost" data-action="test-ai">Test</button>` : ""}</div></div>`;
  };

  // ------------------------------------------------------------------ connected
  const connectedRows = () => {
    const rows = [];
    for (const p of cfg.providers) {
      if (!p.connected) continue;
      const address = p.base_url?.replace(/^https?:\/\//, "").replace(/\/v1$/, "");
      const facts = p.id === "local" ? [p.saved_model, address] : ["Your API key", p.models ? plural(p.models, "model") : "", p.id === "custom" ? address : ""];
      rows.push({ id: p.id, logo: logoId({ provider: p.id, label: p.label }), label: p.id === "custom" || p.id === "local" ? p.label : NAME[p.id] || p.label,
        facts, kind: p.id === "local" ? "local" : "key", private: p.private === true, isDefault: isDefault(p.id) });
    }
    for (const a of agents.agents || []) {
      if (!a.installed || a.signed_in === false) continue;
      rows.push({ id: `agent:${a.id}`, agent: a.id, logo: logoId({ provider: "agent", agent: a.id }), label: a.label, kind: "agent",
        facts: [`Your ${a.plan} plan`, `${a.signed_in ? "Signed in" : "Installed"} on this computer`], isDefault: isDefault(null, a.id) });
    }
    return rows;
  };

  const connectedList = () => {
    const rows = connectedRows();
    if (!rows.length && !agents.failed) return agents.looking ? html`<p class="set-foot set-looking">Looking for AI apps on this computer…</p>` : "";
    const failed = agents.failed ? html`<p class="set-none" role="alert">The AI apps on this computer couldn't be checked. <button class="btn btn-sm" data-action="agents-again">Try again</button></p>` : "";
    return section("Connected", [...rows.map((r) => html`<div class="set-row ai-conn">${logo(r.logo, r.label, "", r.kind === "local" ? "monitor" : "globe")}
        <div class="set-label"><div class="set-title"><span>${r.label}</span>${r.isDefault ? html`<span class="tag">Default</span>` : ""}${r.private ? html`<span class="tag">Private</span>` : ""}</div>
          <div class="set-hint facts">${r.facts.filter(Boolean).map((f) => html`<span>${f}</span>`)}</div></div>
        <div class="set-control">${r.isDefault ? "" : html`<button class="btn btn-sm btn-ghost hide-narrow" data-action="make-default" data-id="${r.id}">Make default</button>`}
          <button class="btn btn-sm" data-action="manage" data-id="${r.id}" aria-label="Manage ${r.label}">Manage</button></div></div>`), failed],
      { action: html`<button class="btn btn-sm" data-action="add-ai">Add an AI</button>`,
        tip: "Switch between these from Ask's model menu. A new chat starts with the default." });
  };

  // ------------------------------------------------------------------ adding one: three kinds, and what each means
  const tile = (action, id, logoKey, title, sub, state = "") => html`<button class="ai-tile" data-action="${action}" data-id="${id}">
    ${logo(logoKey, title, "", action === "connect-local" ? "monitor" : "globe")}
    <span class="grow"><span class="ai-tile-title truncate">${title}</span><span class="ai-tile-sub truncate">${sub}</span></span>
    ${state}</button>`;
  const done = html`<span class="ai-tile-state">${icon("check")}<span class="sr-only">Connected</span></span>`;
  const kind = (title, text, tiles, again = "", cls = "") => html`<section class="ai-kind"><header><div><h3>${title}</h3><p>${text}</p></div>${again}</header>
    ${tiles.length ? html`<div class="ai-tiles ${cls}">${tiles}</div>` : html`<p class="small muted">Looking for them on this computer…</p>`}</section>`;
  const again = (action, looking) => html`<button class="btn btn-sm btn-ghost" data-action="${action}" ${looking ? "disabled" : ""}>${looking ? "Looking…" : "Look again"}</button>`;

  const kinds = () => {
    const servers = detected?.servers || [];
    const localTiles = [
      ...servers.map((s) => tile("connect-local", s.base_url, logoId({ provider: "local", label: s.name }), s.name,
        s.models.length ? `${plural(s.models.length, "model")} on this computer` : "Running, no models yet",
        s.base_url === providers.local.base_url && providers.local.connected ? done : html`<span class="ai-tile-state">Found</span>`)),
      tile("connect-local", "", servers.length ? "" : "ollama", servers.length ? "Another server" : "Ollama, LM Studio…",
        servers.length ? "On your network, or needs a key" : scanning ? "Looking on this computer…" : "None running here yet"),
    ];
    const agentTiles = (agents.agents || []).map((a) => tile("connect-agent", a.id, logoId({ provider: "agent", agent: a.id }), a.label,
      `${a.plan} plan`,
      !a.installed ? html`<span class="ai-tile-state">Not installed</span>` : a.signed_in === false ? html`<span class="ai-tile-state">Needs sign-in</span>` : done));
    const keyTiles = [...HOSTED, "custom"].map((id) => tile("connect-key", id, id === "custom" ? logoId({ provider: "custom", label: providers.custom.label }) : id,
      id === "custom" && providers.custom.connected ? providers.custom.label : NAME[id], BLURB[id], providers[id].connected ? done : ""));
    return html`
      ${kind("A model on your own computer", "Questions stay on your network when the model runs there. Needs Ollama or LM Studio.", localTiles, again("scan", scanning))}
      ${agents.available ? kind("An AI plan you already have", "No extra cost. Questions and the records it looks up go to its maker.",
        agents.looking && !agents.agents.length ? [] : agentTiles, again("agents-refresh", agents.looking)) : ""}
      ${kind("Your own API key", "Pay for what you use. Questions and the records it looks up go to the provider.", keyTiles, "", "compact")}`;
  };

  let chooser = null;           // the "Add an AI" dialog while it's open
  const addAi = () => {
    chooser = modal({ title: "Add an AI for Ask", wide: true, body: html`<div class="ai-kinds">${kinds()}</div>`, onClose: () => { stop(); chooser = null; } });
    // Choosing one closes this and opens that AI's own dialog.
    const pick = (open) => ({ id }) => { chooser?.close(); open(id); };
    const stop = onAction(chooser.el, { scan, "agents-refresh": lookAgain, "connect-key": pick(opened.key), "connect-local": pick(opened.local),
      "connect-agent": pick(opened.agent) });
  };

  // ------------------------------------------------------------------ other AI apps (MCP)
  const appsList = () => section("Other AI apps", tokens.length ? tokens.map((t) => {
    const expired = t.expires_at && t.expires_at * 1000 < Date.now();
    const facts = [t.profile_name ? `Only ${t.profile_name}` : "Everyone you can see, and people added later",
      t.last_call ? `Looked up ${t.last_call.replaceAll("_", " ")} ${fmtSince(t.last_call_at)}` : t.last_used_at ? `Connected ${fmtSince(t.last_used_at)}` : "Not connected yet",
      t.expires_at ? `${expired ? "Expired" : "Works until"} ${fmtDate(t.expires_at)}` : ""];
    return html`<div class="set-row"><div class="set-label"><div class="set-title">${t.name}</div>
        <div class="set-hint facts">${facts.filter(Boolean).map((f) => html`<span>${f}</span>`)}</div></div>
      <div class="set-control"><button class="btn btn-sm btn-ghost" data-action="revoke" data-id="${t.id}" data-name="${t.name}">Revoke</button></div></div>`;
  }) : html`<p class="set-none">None connected. Claude Desktop, Cursor and other MCP apps can read your records, each with its own access.</p>`,
  { action: html`<button class="btn btn-sm" data-action="connect-app">Connect an app</button>`, tip: "Each app gets read-only access of its own, which you can revoke." });

  // Each person's own agreements to AIs outside their network, and taking one back.
  const agreements = () => (cfg.cloud_acks.length ? section("AIs you've agreed to", cfg.cloud_acks.map((a) => html`<div class="set-row">
      <div class="set-label"><div class="set-title">${a.name}</div>${a.at ? html`<div class="set-hint">Agreed ${fmtDate(a.at)}${a.summary ? ", including a summary of the record" : ""}</div>` : ""}</div>
      <div class="set-control"><button class="btn btn-sm btn-ghost" data-action="withdraw-ai" data-id="${a.vendor}" data-name="${a.name}">Take back</button></div></div>`),
    { tip: "These see your questions and the records Ask looks up, and people you share with can ask about you with them too. What one has already received stays under its own terms." }) : "");

  // Whether AI may see each person's scans (`scanChoices`): off until someone who manages them turns it on. Only people with scans.
  const scansList = () => {
    if (scansFailed) return section("Scans", html`<p class="set-none" role="alert">Whether AI can see scan images couldn't be loaded. <button class="btn btn-sm" data-action="scans-again">Try again</button></p>`);
    const shown = scanChoices.filter((c) => c.scans || c.on);
    if (!shown.length) return "";
    const whose = (c) => (profiles.length === 1 ? "" : `${c.name}'s `);
    return section("Scans", shown.map((c) => html`<label class="set-row"><div class="set-label"><div class="set-title">Let AI see ${whose(c)}scan images</div></div>
      <div class="set-control"><span class="switch"><input type="checkbox" data-scan-ai="${c.id}" aria-label="Let AI see ${c.name}'s scan images" ${c.on ? "checked" : ""}><span></span></span></div></label>`),
    { tip: "Ask sends the picture on screen with a question about it, and AI apps that read the records can see a few key images. Never the original files." });
  };
  const loadScanChoices = () => Promise.all(profiles.filter((p) => p.access === "manage").map((p) => get("/api/scans/ai", { profile: p.id }, { fresh: true })
    .then((r) => ({ id: p.id, name: p.name, ...r }))))
    .then((found) => { scanChoices = found; scansFailed = false; }, () => { scansFailed = true; })
    .then(() => { if (scansFailed || scanChoices.some((c) => c.scans || c.on)) draw(); });
  scansKnown = loadScanChoices();
  body.addEventListener("change", async (e) => {
    const box = e.target.closest("[data-scan-ai]");
    if (!box) return;
    const choice = scanChoices.find((c) => c.id === box.dataset.scanAi);
    if (!choice) return;
    // What's chosen is kept at once, and shown by the switch that's there afterwards: the page may be drawn again meanwhile.
    choice.on = box.checked;
    try { await put("/api/scans/ai", { profile_id: choice.id, on: choice.on }); }
    catch (err) { choice.on = !choice.on; toast(err.message, "bad"); }
    const now = [...body.querySelectorAll("[data-scan-ai]")].find((b) => b.dataset.scanAi === choice.id);
    if (now) now.checked = choice.on;
    const hint = $(".ai-default .set-hint", body);
    if (hint && cfg.configured) mount(hint, whereHint());
  });

  // Two things live here, and they go opposite ways: the AI that answers in Ask, and other AI apps reading the records.
  const draw = () => {
    mount(body, html`
      ${section("Ask", defaultRow(), { foot: cfg.cloud_acks.length ? "" : "Ask checks with you before sending anything to an AI outside your network." })}
      ${owner ? connectedList() : ""}
      ${agreements()}
      ${scansList()}
      ${appsList()}`);
    if (chooser) mount(chooser.el.querySelector(".ai-kinds"), kinds());
  };
  await atOnce(scansKnown);
  draw();

  const scan = async () => {
    scanning = true;
    draw();
    try { detected = await get("/api/ai/local/detect", null, { fresh: true }); } catch { detected = { servers: [] }; }
    scanning = false;
    draw();
  };
  const look = async (refresh) => {
    agents = { ...agents, looking: true };
    draw();
    // Not being able to look leaves what was there.
    try { agents = await get("/api/ai/agents", { refresh }, { fresh: true }); } catch { agents = { ...agents, looking: false, failed: !agents.agents.length }; }
    if (body.isConnected) draw();
  };
  const lookAgain = () => look(true);
  if (owner) {
    scan();
    if (agents.looking) look(false);
  }
  if (cfg.provider === "local" && cfg.configured) get("/api/ai/local/context", null, { fresh: true }).then((r) => { context = r; draw(); }, () => {});

  /** Makes a connected AI the default for Ask. */
  const choose = async (choice, label) => {
    const { provider, agent, model } = choice;
    // A local model on the home network needs no agreement; one on the internet is confirmed when Ask first uses it.
    const agreed = provider === "local" ? {}
      : await consent(choice.vendor_name || label, choice.vendor_key || vendorKey(provider, agent, providers[provider]?.base_url || ""));
    if (!agreed) return;
    try {
      const saved = await saveAi({ provider, ...(provider === "agent" ? { agent, model: model ?? undefined } : { model }), ...agreed });
      if (saved) toast(owner ? `${label} is now the default` : `Ask now uses ${label} for your questions`, "good");
    } catch (err) { toast(err.message, "bad"); return; }
    redraw();
  };

  const opened = { key: (id) => connectKey({ id, cfg, providers, consent, done: redraw }),
    local: (address) => connectLocal({ address, cfg, detected, consent, done: redraw }),
    agent: (id, manage) => connectAgent({ manage, agent: agents.agents.find((a) => a.id === id), cfg, consent, done: redraw,
      refresh: async () => { await lookAgain(); return agents.agents.find((a) => a.id === id); } }) };

  body.addEventListener("click", (e) => {
    const pickBtn = e.target.closest("#default-pick");
    if (!pickBtn) return;
    openModelPicker(pickBtn, { onPick: (o, g) => choose({ ...o, vendor_key: g.vendor_key, vendor_name: g.vendor_name }, g.label) });
  });

  // Back from the app that was just asked something: what it looked up shows here.
  const seeLookups = async () => {
    if (!tokens.length) return;
    try { tokens.splice(0, tokens.length, ...(await get("/api/agents/tokens", null, { fresh: true })).tokens); } catch { return; }
    if (body.isConnected) draw();
  };
  const stopLooking = onReturn(seeLookups);

  const off = onAction(body, {
    "add-ai": addAi,
    manage: ({ id }) => (id.startsWith("agent:") ? opened.agent(id.slice(6), true) : id === "local" ? opened.local(providers.local.base_url) : opened.key(id)),
    "make-default": ({ id }) => {
      if (id.startsWith("agent:")) return choose({ provider: "agent", agent: id.slice(6), model: null }, agents.agents.find((a) => a.id === id.slice(6))?.label);
      const p = providers[id];
      return choose({ provider: id, model: p.saved_model || p.default_model }, id === "local" || id === "custom" ? p.label : NAME[id]);
    },
    "agents-again": (_, btn) => busy(btn, () => look(false)),
    "scans-again": (_, btn) => busy(btn, loadScanChoices),
    "test-ai": (_, btn) => busy(btn, async () => {
      try {
        const r = await post("/api/ai/test");
        toast(cfg.kind === "agent" ? `Working: ${r.model} replied in ${r.seconds}s.`
          : r.tools ? `Working: ${r.model} can look things up (${r.seconds}s).`
            : r.tools === false ? `Working: ${r.model} answers from a summary of your data (${r.seconds}s).`
              : `Working: ${r.model} replied in ${r.seconds}s. This test couldn't tell whether it can look things up.`, "good");
        if (cfg.kind !== "agent" && r.tools !== cfg.tools) return redraw();
      } catch (err) { toast(err.message, "bad"); }
    }, "Testing…"),
    "withdraw-ai": async ({ id, name }) => {
      if (!(await confirmDialog(`Take back your agreement with ${name}?`, "Nothing more is sent to it for you. What it has already received stays under its own terms.", { confirmLabel: "Take back", danger: true }))) return;
      try { await del("/api/ai/acknowledge", { vendor: id }); redraw(); } catch (err) { toast(err.message, "bad"); }
    },
    "connect-app": () => connectApp({ url, local, profiles, state, onToken: (t) => { tokens.unshift(t); draw(); } }),
    revoke: async ({ id, name }) => {
      if (!(await confirmDialog("Revoke access", `${name} will lose access immediately.`, { confirmLabel: "Revoke", danger: true }))) return;
      await del(`/api/agents/tokens/${id}`);
      tokens.splice(tokens.findIndex((t) => t.id === id), 1);
      draw();
    },
  });
  return () => {
    off();
    stopLooking();
  };
}

// ------------------------------------------------------------------ connect dialogs
/** The dialog's frame: the provider's logo and name, a line on where data goes, the form, and its buttons. */
function connectModal({ logoKey, title, lead, connected, onDisconnect, fallback = "globe" }) {
  const m = modal({
    title: "",
    dirty: true,
    body: html`<div class="ai-connect-head">${logo(logoKey, title, "", fallback)}
        <div><h2>${title}</h2>${lead ? html`<p class="small muted">${lead}</p>` : ""}</div></div>
      <div class="ai-connect-form"></div>`,
    footer: html`${connected && onDisconnect ? html`<button class="btn btn-ghost btn-danger" data-disconnect style="margin-right:auto">Disconnect</button>` : ""}
      <button class="btn" data-cancel type="button">Cancel</button>
      <button class="btn btn-primary" data-connect disabled>${connected ? "Save" : "Connect"}</button>`,
  });
  m.el.classList.add("ai-connect-modal");
  m.el.querySelector("[data-cancel]").addEventListener("click", () => m.close());
  m.el.querySelector("[data-disconnect]")?.addEventListener("click", async (e) => {
    const button = e.currentTarget;
    if (!(await confirmDialog(`Disconnect ${title}?`, "Its key or address is removed. Your chats stay.",
      { confirmLabel: "Disconnect", danger: true }))) return;
    try { await busy(button, onDisconnect); } catch (err) { toast(err.message, "bad"); return; }
    m.close();
  });
  const form = m.el.querySelector(".ai-connect-form");
  const connectBtn = m.el.querySelector("[data-connect]");
  return { m, form, connectBtn };
}

/** A model dropdown with readable names, the suggested (or saved) one chosen. */
function modelSelect(id, models, selected) {
  return html`<select class="input" id="${id}">${models.map((x) => html`<option value="${x.id}" ${x.id === selected ? "selected" : ""}>${x.name}${x.name !== x.id ? ` (${x.id})` : ""}${x.cloud ? ", runs in Ollama Cloud" : x.size ? `, ${gb(x.size)}` : ""}</option>`)}</select>`;
}

function defaultToggle(cfg, isDefault) {
  if (!cfg.configured || isDefault) return "";
  return html`<label class="row small ai-default-toggle"><input type="checkbox" id="make-default"> Make it the default for Ask</label>`;
}

/** Your own key: paste it, pick a model from the provider's list, connect. */
function connectKey({ id, cfg, providers, consent, done }) {
  const p = providers[id];
  const custom = id === "custom";
  const isDefault = cfg.configured && cfg.provider === id;
  const name = custom ? (p.connected ? p.label : "Another service") : NAME[id];
  const { m, form, connectBtn } = connectModal({
    logoKey: custom ? logoId({ provider: "custom", label: p.label }) : id, title: p.connected ? name : `Connect ${name}`,
    lead: "Billed by the provider, which receives your questions and the records Ask looks up.",
    connected: p.connected, onDisconnect: async () => { await del(`/api/ai/providers/${id}`); toast(`${name} disconnected`); done(); },
  });
  let models = null;      // null until listed
  let passedOn = null;    // where a server at an address someone typed says each one runs
  let suggested = "";
  let allowHttp = false;
  const draw = () => {
    const keep = { key: $("#ai-key", form)?.value || "", url: $("#custom-url", form)?.value, label: $("#custom-label", form)?.value,
      model: $("#ai-model", form)?.value, def: $("#make-default", form)?.checked };
    mount(form, html`
      ${custom ? html`<div class="grid grid-2">
          <div class="field"><label class="label" for="custom-label">Name</label>
            <input class="input" id="custom-label" value="${keep.label ?? (p.label === "Other OpenAI-compatible" ? "" : p.label)}" placeholder="e.g. Azure OpenAI" maxlength="60"></div>
          <div class="field"><label class="label" for="custom-url">Address</label>
            <input class="input" id="custom-url" value="${keep.url ?? (p.base_url || "")}" placeholder="https://api.example.com/v1"></div></div>
        <p class="hint" style="margin:-6px 0 12px">The base URL, such as https://YOUR-RESOURCE.openai.azure.com/openai/v1.</p>` : ""}
      <div class="field"><label class="label" for="ai-key">API key</label>
        <div class="row"><input class="input grow" id="ai-key" type="password" autocomplete="off" value="${keep.key}"
            placeholder="${p.has_key ? (custom ? "Saved, for this address only. Paste a new one to replace it" : "Saved. Paste a new one to replace it") : custom ? "If the service needs one" : "Paste your key"}">
          <button class="btn" type="button" data-list>${models ? "Check again" : "Continue"}</button></div>
        <div class="hint">${KEY_URL[id] ? html`Get one at <a href="${KEY_URL[id]}" target="_blank" rel="noopener">${KEY_URL[id].replace(/^https:\/\//, "").split("/")[0]}</a>. ` : ""}Stored encrypted on this computer.</div></div>
      ${models ? models.length ? html`<div class="field"><label class="label" for="ai-model">Model</label>
          ${modelSelect("ai-model", models, keep.model || p.saved_model || suggested)}
          </div>
          ${allowHttp ? html`<label class="row small ai-confirm"><input type="checkbox" id="custom-http">
            This address is on the internet and uses plain HTTP. Send my questions and health data to it unencrypted anyway.</label>` : ""}
          ${defaultToggle(cfg, isDefault)}`
        : html`<div class="ai-empty">The key works, but ${name} listed no chat models.</div>` : ""}
      <p class="small muted ai-status-line" id="key-status"></p>`);
    if (keep.def) { const d = $("#make-default", form); if (d) d.checked = true; }
    connectBtn.disabled = !models?.length;
  };
  const status = (t) => { const el = $("#key-status", form); if (el) el.textContent = t; };
  const list = async () => {
    status("Checking…");
    try {
      const r = await post("/api/ai/models", { provider: id, api_key: $("#ai-key", form).value.trim() || null,
        base_url: $("#custom-url", form)?.value.trim() || null });
      ({ models, suggested, passed_on: passedOn } = r);
      draw();
      status(models.length ? `${plural(models.length, "model")} available.` : "");
    } catch (err) { models = null; draw(); status(""); toast(err.message, "bad"); }
  };
  draw();
  if (p.has_key || (custom && p.base_url)) list();
  else setTimeout(() => { if (!form.contains(document.activeElement)) $(custom ? "#custom-label" : "#ai-key", form)?.focus(); }, 30);
  form.addEventListener("click", (e) => { if (e.target.closest("[data-list]")) list(); });
  form.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.id === "ai-key") { e.preventDefault(); list(); } });
  form.addEventListener("input", (e) => { if (e.target.id === "ai-key" && models) { models = null; draw(); $("#ai-key", form).focus(); } });
  connectBtn.addEventListener("click", async () => {
    const label = custom ? ($("#custom-label", form).value.trim() || "That service") : name;
    const who = custom ? whoGets(label, $("#custom-url", form).value, passedOn?.[$("#ai-model", form).value]) : { vendor: id, name: label };
    const agreed = await consent(who.name, who.vendor);
    if (!agreed) return;
    const key = $("#ai-key", form).value.trim();
    const password = key || (custom && $("#custom-url", form).value.trim() !== (p.base_url || ""))
      ? await askPassword(p.connected ? name : `Connect ${name}`, PHONE_ASKS) : undefined;
    if (password === null) return;
    const makeDefault = !cfg.configured || isDefault || !!$("#make-default", form)?.checked;
    const body = { provider: id, model: $("#ai-model", form).value, make_default: makeDefault, password, ...agreed, ...(key ? { api_key: key } : {}),
      ...(custom ? { base_url: $("#custom-url", form).value, label: $("#custom-label", form).value, allow_public_http: !!$("#custom-http", form)?.checked } : {}) };
    const letGo = hold(connectBtn);
    try {
      if (!(await saveAi(body))) { letGo(); return; }
    } catch (err) {
      if (/unencrypted/.test(err.message)) { allowHttp = true; draw(); }
      toast(err.message, "bad");
      letGo();
      return;
    }
    m.close();
    await afterConnect(label, makeDefault);
    done();
  });
}

/** After connecting the default: check that it answers, and whether it can use tools. */
async function afterConnect(label, isDefault) {
  if (!isDefault) { toast(`${label} connected`, "good"); return; }
  toast(`${label} connected. Checking the model…`);
  try {
    const r = await post("/api/ai/test");
    toast(r.tools === false ? `${label} works. ${r.model} answers from a summary of your data.`
      : r.tools ? `${label} works and can look things up (${r.seconds}s).` : `${label} works (${r.seconds}s).`, "good");
  } catch (err) { toast(err.message, "bad"); }
}

/** A model on this computer or another one at home: pick the server and a model. */
function connectLocal({ address, cfg, detected, consent, done }) {
  const saved = cfg.providers.find((p) => p.id === "local");
  const servers = detected?.servers || [];
  const isDefault = cfg.configured && cfg.provider === "local";
  const start = servers.find((s) => s.base_url === address) || (address ? null : servers.find((s) => s.models.length));
  const { m, form, connectBtn } = connectModal({
    logoKey: logoId({ provider: "local", label: start?.name || saved.label }), title: "A model on your computer", fallback: "monitor",
    lead: "Ollama, LM Studio or another local server.",
    connected: saved.connected && (!address || address === saved.base_url),
    onDisconnect: async () => { await del("/api/ai/providers/local"); toast("Local model disconnected"); done(); },
  });
  const st = { address: start?.base_url || address || saved.base_url || "", name: start?.name || "", models: start?.models || [], passedOn: start?.passed_on,
    model: saved.saved_model, private: true, needsConfirm: false, checked: Boolean(start) };
  // Where the chosen model's questions go on to: null when it runs on that server, and undefined until that's known.
  const goesTo = () => st.passedOn?.[$("#local-model", form)?.value];
  const draw = () => {
    const keep = { url: $("#local-url", form)?.value, key: $("#local-key", form)?.value || "", def: $("#make-default", form)?.checked,
      typing: Boolean($(".ai-more", form)?.contains(document.activeElement)) };         // what this computer has is still being found
    mount(form, html`
      ${servers.length ? html`<div class="label">Found on ${detected.in_docker ? "the computer running Docker" : "this computer"}</div>
        <div class="ai-options">${servers.map((s) => html`<button class="ai-option ${s.base_url === st.address ? "selected" : ""}" data-server="${s.base_url}"
            data-name="${s.name}" ${s.models.length ? "" : "disabled"}>
            <span class="ai-radio"></span>${logo(logoId({ provider: "local", label: s.name }), s.name)}
            <span class="grow"><b>${s.name}</b> <span class="muted small">${s.base_url.replace(/^https?:\/\//, "")}</span></span>
            <span class="small muted">${s.models.length ? plural(s.models.length, "model") : "No models yet"}</span></button>`)}</div>`
        : html`<div class="ai-empty">No AI server is running on this computer. Install <b>Ollama</b> (ollama.com) or <b>LM Studio</b>
          (lmstudio.ai) and download a model, or enter another computer's address below.
          ${detected?.in_docker ? html`<br>Syntropy Health is in Docker, so it looks at host.docker.internal. On Linux, the compose file
            needs <code>extra_hosts: ["host.docker.internal:host-gateway"]</code>, and the AI server must listen on more than 127.0.0.1
            (Ollama: OLLAMA_HOST=0.0.0.0).` : ""}</div>`}
      <details class="ai-more" ${servers.length && !(!st.checked && st.address) && !keep.typing && !st.typed ? "" : "open"}>
        <summary>Another computer, or a server that needs a key</summary>
        <div class="grid grid-2">
          <div class="field"><label class="label" for="local-url">Address</label>
            <div class="row"><input class="input grow" id="local-url" value="${keep.url ?? st.address}" placeholder="studio.local:1234">
              <button class="btn btn-sm" type="button" data-check>Check</button></div>
            </div>
          <div class="field"><label class="label" for="local-key">API key <span class="small muted">(optional)</span></label>
            <input class="input" id="local-key" type="password" autocomplete="off" value="${keep.key}" placeholder="${saved.has_key ? "Saved, for this address only" : "Only if the server needs one"}"></div>
        </div></details>
      ${st.models.length ? html`<div class="field" style="margin-top:12px"><label class="label" for="local-model">Model</label>
          ${modelSelect("local-model", st.models.map((x) => ({ ...x, name: x.id })), st.models.some((x) => x.id === st.model) ? st.model : (st.models.find((x) => !x.cloud) || st.models[0]).id)}
          <div class="hint">One that can use tools, such as Qwen 3.5 with 4B or 9B, lets Ask look things up.</div></div>` : ""}
      ${st.needsConfirm ? html`<label class="row small ai-confirm"><input type="checkbox" id="local-http">
        This address is on the internet and uses plain HTTP. Send my questions and health data to it unencrypted anyway.</label>` : ""}
      ${st.models.length ? defaultToggle(cfg, isDefault) : ""}
      <p class="small muted ai-status-line" id="local-status"></p>`);
    if (keep.def) { const d = $("#make-default", form); if (d) d.checked = true; }
    const lead = $(".ai-connect-head p", m.el);
    const where = () => {
      const to = goesTo();
      if (lead) lead.textContent = st.private === false ? "This address is on the internet. Your questions and the records Ask looks up go to that server."
        : to ? `Your questions and the records Ask looks up go to ${whoGets(st.name || "that server", st.address, to).name}.`
          : `Ollama, LM Studio or another local server.${to === null ? " Nothing leaves your network." : ""}`;
    };
    where();
    $("#local-model", form)?.addEventListener("change", where);
    connectBtn.disabled = !st.models.length;
  };
  const RECHECK = "Check the address to see its models.";
  const check = async (addr, name) => {
    const s = $("#local-status", form);
    if (s) s.textContent = "Connecting…";
    // Another address was typed meanwhile: what comes back is about the one before it.
    const other = () => { const now = $("#local-url", form); if (!now || now.value === addr) return false; $("#local-status", form).textContent = RECHECK; return true; };
    try {
      const r = await post("/api/ai/local/check", { base_url: addr, api_key: $("#local-key", form)?.value || null });
      if (other()) return;
      Object.assign(st, { address: r.base_url, models: r.models, passedOn: r.passed_on, name: name || r.name || (r.private && Object.values(r.passed_on).includes(null) ? "Local model" : "Model server"),
        private: r.private, needsConfirm: r.needs_confirmation, checked: true });
      draw();
      const s2 = $("#local-status", form);
      if (s2) s2.textContent = r.models.length ? `${st.name}: ${plural(r.models.length, "model")}` : "Connected, but no models are downloaded.";
    } catch (err) { if (other()) return; if ($("#local-status", form)) $("#local-status", form).textContent = ""; toast(err.message, "bad"); }
  };
  draw();
  if (!start && st.address) check(st.address, saved.label);
  form.addEventListener("click", (e) => {
    const b = e.target.closest("[data-server]");
    if (b) { const s = servers.find((x) => x.base_url === b.dataset.server); Object.assign(st, { address: s.base_url, name: s.name, models: s.models, passedOn: s.passed_on, private: true, checked: true }); draw(); }
    const again = e.target.closest("[data-check]");
    if (again) st.typed = true;       // what they're filling in stays open
    if (again) busy(again, () => check($("#local-url", form).value, ""));
  });
  // What's saved is the address that was checked: another one in the box has to be checked first.
  form.addEventListener("input", (e) => {
    if (e.target.id !== "local-url" || !st.models.length) return;
    st.models = [];
    st.checked = false;
    connectBtn.disabled = true;
    $("#local-model", form)?.closest(".field").remove();
    $("#local-status", form).textContent = RECHECK;
  });
  form.addEventListener("keydown", (e) => { if (e.key === "Enter" && ["local-url", "local-key"].includes(e.target.id)) { e.preventDefault(); $("[data-check]", form).click(); } });
  connectBtn.addEventListener("click", async () => {
    const to = goesTo();
    const who = whoGets(st.name || "That server", st.address, to);
    const agreed = to || st.private === false ? await consent(who.name, who.vendor) : {};
    if (!agreed) return;
    const key = $("#local-key", form)?.value;
    const password = key || st.address !== (saved.base_url || "") ? await askPassword("A model on your computer", PHONE_ASKS) : undefined;
    if (password === null) return;
    const makeDefault = !cfg.configured || isDefault || !!$("#make-default", form)?.checked;
    const letGo = hold(connectBtn);
    try {
      const saved = await saveAi({ provider: "local", base_url: st.address, model: $("#local-model", form).value, label: st.name || "Local model",
        allow_public_http: !!$("#local-http", form)?.checked, make_default: makeDefault, password, ...agreed, ...(key ? { api_key: key } : {}) });
      if (!saved) { letGo(); return; }
    } catch (err) {
      if (/unencrypted/.test(err.message)) { st.needsConfirm = true; draw(); }
      toast(err.message, "bad");
      letGo();
      return;
    }
    m.close();
    await afterConnect(st.name || "The local model", makeDefault);
    done();
  });
}

/** An AI app already on this computer (Claude Code, Codex CLI, Antigravity CLI), on the person's own plan. */
function connectAgent({ manage = false, agent, cfg, consent, done, refresh }) {
  const isDefault = cfg.configured && cfg.provider === "agent" && cfg.agent_id === agent.id;
  const { m, form, connectBtn } = connectModal({
    logoKey: logoId({ provider: "agent", agent: agent.id }), title: agent.label,
    lead: `Uses your ${agent.plan} plan. It gets read-only access to your records: no shell, no files, no web.`,
  });
  let a = agent;
  const draw = () => {
    const ready = a.installed && a.signed_in !== false;
    const current = isDefault ? cfg.agent_model || "" : "";
    // The tool's own default, its models by name, and one saved from before that it no longer lists.
    const listed = a.models || [];
    const models = [{ id: "", name: `${a.label}'s default` }, ...listed,
      ...(current && !listed.some((x) => x.id === current) ? [{ id: current, name: current }] : [])];
    mount(form, html`
      <div class="kv ai-agent-status"><dt>On this computer</dt><dd>${!a.installed ? "Not installed" : a.signed_in === false ? "Installed, not signed in" : a.signed_in ? "Signed in" : "Installed"}${a.version ? `, version ${a.version}` : ""}</dd></div>
      ${!ready ? html`<div class="ai-empty">${!a.installed ? a.install : a.sign_in}
          <div style="margin-top:8px"><button class="btn btn-sm" data-refresh>Check again</button></div></div>`
        : html`<div class="field"><label class="label" for="agent-model">Model</label>
            <select class="input" id="agent-model">${models.map((x) => html`<option value="${x.id}" ${x.id === current ? "selected" : ""}>${x.name}</option>`)}</select>
            <div class="hint">${a.usage}</div></div>
          ${defaultToggle(cfg, isDefault)}`}
      <details class="ai-terms"><summary>Terms and privacy</summary><p class="small muted">${a.terms}</p></details>`);
    connectBtn.disabled = !ready;
    connectBtn.textContent = isDefault || manage ? "Save" : "Connect";
  };
  draw();
  form.addEventListener("click", async (e) => {
    if (e.target.closest("[data-refresh]")) { a = (await refresh()) || a; draw(); }
  });
  connectBtn.addEventListener("click", async () => {
    const agreed = await consent(a.vendor, vendorKey("agent", a.id));
    if (!agreed) return;
    const makeDefault = !cfg.configured || isDefault || !!$("#make-default", form)?.checked;
    try {
      if (!(await saveAi({ provider: "agent", agent: a.id, model: $("#agent-model", form).value, make_default: makeDefault, ...agreed }))) return;
    } catch (err) { toast(err.message, "bad"); return; }
    m.close();
    toast(makeDefault ? `${a.label} is now the default for Ask` : `${a.label} is ready`, "good");
    done();
  });
}

const APP_LOGO = { "Claude Desktop": "claude", "Claude Code": "claudecode", "Codex CLI": "codex", "Antigravity CLI": "antigravity",
  Cursor: "cursor", Windsurf: "windsurf", "LM Studio": "lmstudio", Goose: "goose", "Claude Desktop, another computer": "claude",
  ChatGPT: "openai" };

/** Connect an app: choose it, choose whose records it may read (creating a token), then copy its setup. */
function connectApp({ url, local, profiles, state, onToken }) {
  let app = null;        // index into snippets()
  let token = null;
  let localNow = local;  // the setup for whoever the connection on this computer is limited to
  let localWho = profiles.find((p) => p.is_self)?.id || profiles[0]?.id || "";
  // A token starts with the person open (or the only one). Leaving it to no one in particular reaches everyone this account
  // can see, people added later included, so that's never the default, and says so.
  const tokenWho = profiles.some((p) => p.id === state.profile?.id) ? state.profile.id : profiles[0]?.id || "";
  const m = modal({ title: "Connect an app", wide: true, body: "" });
  const draw = () => {
    const list = snippets(url, token?.token, localNow);
    if (app == null) {
      m.setBody(html`<p class="muted" style="margin-bottom:14px">Which app? It gets read-only access, which you can revoke.</p>
        <div class="ai-app-grid">${list.map(([name], i) => html`<button class="ai-app" data-i="${i}">${logo(APP_LOGO[name] || "", name)}<span>${name}</span></button>`)}</div>`);
      return;
    }
    const [name, how, code, needsToken] = list[app];
    const step = needsToken && !token
      ? html`<div class="grid grid-2">
          <div class="field"><label class="label" for="tok-name">Name</label>
            <input class="input" id="tok-name" value="${name}" maxlength="80"></div>
          <div class="field"><label class="label" for="tok-profile">Can read</label>
            <select class="input" id="tok-profile">${profiles.map((p) => html`<option value="${p.id}" ${p.id === tokenWho ? "selected" : ""}>Only ${p.name}'s records</option>`)}
              <option value="" ${tokenWho ? "" : "selected"}>Everyone you can see, including people added later</option></select></div>
          <div class="field"><label class="label" for="tok-expires">Works for</label>
            <select class="input" id="tok-expires"><option value="">Until you revoke it</option><option value="30">30 days</option>
              <option value="90">90 days</option><option value="365">A year</option></select></div></div>
        <div class="row"><button class="btn btn-primary" data-step="create">Create access</button></div>`
      : html`${token ? html`<div class="banner good"><div class="grow"><b>Access created.</b> Copy the setup now: the token isn't shown again.</div></div>` : ""}
        <p class="small" style="margin-bottom:8px">${how}</p>
        ${code && !needsToken ? html`<div class="field"><label class="label" for="local-who">Can read</label>
          <select class="input" id="local-who">${profiles.map((p) => html`<option value="${p.id}" ${p.id === localWho ? "selected" : ""}>Only ${p.name}'s records</option>`)}
            <option value="everyone" ${localWho === "everyone" ? "selected" : ""}>Everyone on this computer, including people who have their own sign-in</option></select></div>` : ""}
        ${code ? html`<div class="snippet"><pre>${code}</pre><button class="btn btn-sm" data-copy>Copy</button></div>
          <p class="hint">Then ask it something like "Summarize my latest lab results".</p>` : ""}
        <div class="field" style="margin-top:14px"><div class="label">Server address</div>
          <div class="row"><code class="grow">${url}</code><button class="btn btn-sm" data-copy-url>Copy</button></div></div>`;
    m.setBody(html`<button class="link-btn small" data-back>${icon("chevronLeft")} All apps</button>
      <h3 style="margin:10px 0 12px">${name}</h3>${step}`);
  };
  m.body.addEventListener("change", async (e) => {
    if (e.target.id !== "local-who") return;
    const who = e.target.value;
    try {
      localNow = await get("/api/agents/local-command", who === "everyone" ? { everyone: true } : { profile_id: who }, { fresh: true });
      localWho = who;
    } catch (err) { toast(err.message, "bad"); }
    draw();
  });
  m.body.addEventListener("click", async (e) => {
    const pick = e.target.closest("[data-i]");
    if (pick) { app = Number(pick.dataset.i); draw(); return; }
    if (e.target.closest("[data-back]")) { app = null; token = null; draw(); return; }
    if (e.target.closest("[data-copy]")) { copyText(snippets(url, token?.token, localNow)[app][2]); return; }
    if (e.target.closest("[data-copy-url]")) { copyText(url); return; }
    if (e.target.closest("[data-step=create]")) {
      const password = await askPassword("Connect an app", PHONE_ASKS);
      if (password === null) return;
      try {
        const days = Number($("#tok-expires", m.el).value);
        token = await post("/api/agents/tokens", { name: $("#tok-name", m.el).value.trim() || "AI app", profile_id: $("#tok-profile", m.el).value || null, password,
          ...(days ? { expires_days: days } : {}) });
        onToken({ ...token, profile_name: profiles.find((p) => p.id === token.profile_id)?.name });
        draw();
      } catch (err) { toast(err.message, "bad"); }
    }
  });
  draw();
}
