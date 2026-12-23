// The password, asked for on a phone's screens before what can't be undone, or gives someone or something lasting access.
import { state as appState } from "./app.js";
import { $, confirmDialog, html, modal, toast } from "./ui.js";

/** A phone's screens are signed in with its token, not a password: what can't be undone takes the password there. */
export const confirmsWithPassword = () => Boolean(appState.status?.account?.confirms_with_password);

/** The server's words for it, where the dialog's title already says what it's for. */
export const PHONE_ASKS = "From a phone, this takes your password.";

/** The password, on a phone's screens, before something that can't be undone: resolves to it, or to null if they
 * don't go ahead. Elsewhere it resolves to undefined straight away (signed in with the password already). */
export function askPassword(title, message, { confirmLabel = "Continue", danger = false } = {}) {
  if (!confirmsWithPassword()) return Promise.resolve(undefined);
  return new Promise((resolve) => {
    let done = false;
    const m = modal({
      title, onClose: () => { if (!done) resolve(null); },
      body: html`<p>${message}</p>${phonePasswordField("ask-pass")}`,
      footer: html`<button class="btn" data-no>Cancel</button><button class="btn ${danger ? "btn-danger" : "btn-primary"}" data-yes>${confirmLabel}</button>`,
    });
    const field = $("#ask-pass", m.el);
    const go = () => {
      if (!field.value) return toast("Enter your password.", "bad");
      done = true; m.close(); resolve(field.value);
    };
    m.el.querySelector("[data-no]").addEventListener("click", () => m.close());
    m.el.querySelector("[data-yes]").addEventListener("click", go);
    field.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); go(); } });
    field.focus();
  });
}

/** Before the network switch (network.js), wherever it's shown. */
export const askToSwitchNetwork = (enabled) => askPassword(enabled ? "Let other devices connect?" : "Only this computer?",
  enabled ? "Phones and computers you pair will be able to connect." : "Phones and other computers stop reaching Syntropy Health, this one included.");

export function phonePasswordField(id) {
  return html`<div class="field" style="margin-top:12px"><label class="label" for="${id}">Your password</label>
    <input class="input" id="${id}" type="password" autocomplete="current-password" required></div>`;
}

/** Asks whether to go ahead, and on a phone's screens for the password too: resolves to what to send, or null. */
export async function confirmRemoval(title, message, options) {
  if (confirmsWithPassword()) {
    const password = await askPassword(title, message, options);
    return password == null ? null : { password };
  }
  return (await confirmDialog(title, message, options)) ? {} : null;
}
