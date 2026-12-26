// What the person acknowledges, kept short: their records live on their own computer and are theirs to secure; an AI
// outside their network sees what it's asked about; none of it is medical advice. Full text on the website.
import { post, put } from "./api.js";
import { confirmDialog, html, info } from "./ui.js";

export const TERMS_URL = "https://health.syntropylabs.io/terms/";
export const PRIVACY_URL = "https://health.syntropylabs.io/privacy/";
// Under the AGPL, a changed version that others use over a network must offer them its source: point this at yours.
export const SOURCE_URL = "https://github.com/EnriqueNeyra/syntropy-health";

/** The acknowledgment checkbox for setup and the password screen. */
export function termsCheckbox(id = "s-terms") {
  return html`<label class="checkbox small terms-check"><input type="checkbox" id="${id}" required>
    <span>I understand that my health records are stored on this computer, that keeping it secure and backed up is up to
      me, and that Syntropy Health isn't medical advice.
      <span class="nowrap"><a href="${TERMS_URL}" target="_blank" rel="noopener">Terms</a> · <a href="${PRIVACY_URL}" target="_blank" rel="noopener">Privacy</a>${info("This is an acknowledgment, not a condition of the open-source license. The Terms cover Syntropy's website and sign-in relay.", "this acknowledgment")}</span></span></label>`;
}

/** Who an AI's data goes to, as the server keys it: a company, or the server at an address someone typed. */
export function vendorKey(provider, agent, address) {
  if (provider === "agent") return `agent:${agent}`;
  if (provider !== "local" && provider !== "custom") return provider;
  try {
    const at = new URL(address.includes("://") ? address : `http://${address}`), port = at.port || (at.protocol === "http:" ? "80" : "443");
    return `host:${port === "443" ? at.hostname.replace(/^\[|\]$/g, "") : `${at.hostname}:${port}`}`;      // another port is another server
  } catch { return "host:"; }
}

/** Who a model at an address someone typed sends to, as {vendor, name}. `to` is the server its questions are passed on to:
 * its own when it can't tell, and nothing when the model runs there. */
export function whoGets(label, address, to) {
  const own = vendorKey("local", null, address);
  const vendor = to ? `host:${to}` : own;
  return { vendor, name: vendor === own ? `${label} (${own.slice(5)})` : vendor === "host:ollama.com" ? "Ollama Cloud" : to };
}

/** Where an AI in use sends what it's given, by name, from its settings as the server gives them. */
export const sentTo = (c) => (c.kind === "agent" ? c.vendor : c.kind === "local" || c.cloud_model ? c.vendor_name : c.label) || c.vendor_name || "the AI you use";

/** Only the question. Settings saves the answer together with the AI's settings, so nobody has agreed to one that was never connected.
 * A server at an address someone typed can run the model itself or pass the questions on, so what's said is true of both.
 * `picture` says a scan's picture goes too: "now" when it's asked from a scan, "later" where scans may be asked about. */
export function askAiProvider(name, vendor, picture = "") {
  const also = { now: " the picture on screen,", later: " the picture on screen when you ask from a scan," }[picture] || "";
  const typed = vendor.startsWith("host:") && vendor !== "host:ollama.com";
  return confirmDialog(`Send your questions to ${name}?`, typed
    ? html`${name} will see your questions,${also} your name and birth date, and the health records Ask looks up to answer them, or a summary of
      the record if the model can't look things up. If it passes them on to a company that runs the model, that company's own terms and
      privacy policy apply. You can take this back in Settings → AI.`
    : html`${name} will see your questions,${also} your name and birth date, and the health records Ask looks
      up to answer them. ${name}'s own terms and privacy policy apply. You can take this back in Settings → AI.`, { confirmLabel: "I understand" });
}

/** Saves an AI's settings, and with `acknowledged` the agreement to `vendor`. If its address has changed since this page
 * showed it, the server saves nothing and says where it is now: that's asked about in turn. Resolves false if they don't agree. */
export async function saveAi(settings) {
  try { await put("/api/ai/config", settings); } catch (err) {
    if (err.status !== 409 || !err.body?.vendor_key) throw err;
    return (await askAiProvider(err.body.vendor_name, err.body.vendor_key)) && saveAi({ ...settings, vendor: err.body.vendor_key });
  }
  return true;
}

/** Asked once for each company or server, before Ask first uses it. Resolves true once confirmed. */
export async function confirmAiProvider(name, vendor, picture = "") {
  const ok = await askAiProvider(name, vendor, picture);
  if (ok) await post("/api/ai/acknowledge", { vendor, name });
  return ok;
}

/** Asked once for each company whose model can't look things up: it's sent a summary of the record with every question. */
export async function confirmAiSummary(name, vendor) {
  const ok = await confirmDialog(`Send a summary of the record to ${name}?`, html`This model can't look things up, so Ask sends ${name} a summary of the record with every question: conditions,
    medications, lab results, visits and more.`, { confirmLabel: "Send a summary" });
  if (ok) await post("/api/ai/acknowledge", { vendor, name, summary: true });
  return ok;
}
