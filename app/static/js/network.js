// Who can reach this server: only this computer, or also the phones and computers paired with it (app/services/door.py).
// Used by Settings → Security, onboarding and the iPhone pairing dialog.
import { get, post, put } from "./api.js";
import { $, busy, html, icon, mount, onAction, toast } from "./ui.js";

export const networkStatus = () => get("/api/system/network", undefined, { fresh: true });

/** Opens or shuts the network door (nothing restarts), and says where things stand after. */
export async function switchNetwork(enabled, { withoutPassword = false, password } = {}) {
  await put("/api/system/network", { enabled, without_password: withoutPassword, ...(password ? { password } : {}) });
  return networkStatus();
}

/** The addresses other devices can use, each with a copy button. */
export function addressList(net) {
  if (!net.on_network) return "";
  return html`<div class="addr-list">${net.addresses.map((a) => html`
    <div class="addr-row"><span class="addr-kind">${a.label}</span><code class="grow">${a.url}</code>
      <button class="btn btn-ghost btn-sm btn-icon" type="button" data-action="copy-addr" data-url="${a.url}" aria-label="Copy ${a.url}">${icon("copy")}</button></div>`)}
    ${net.addresses.length ? "" : html`<div class="small muted">No network connection found. Connect this computer to Wi-Fi or Ethernet.</div>`}
  </div>`;
}

function explain(net) {
  if (!net.managed) {
    return net.on_network
      ? "Phones and computers you pair (Sources → Phones & watches) connect to this server over an encrypted connection, at:"
      : html`For now, only this computer can reach it, so a phone can't connect yet. Whoever set it up can change that where it's started (for developers: <code>--host 0.0.0.0</code>).`;
  }
  return net.on_network
    ? html`Phones and computers you pair, at home${net.tailscale ? " or on Tailscale" : ""}, can connect over an encrypted connection. Nothing else on the network gets an answer. They connect at:`
    : html`Only this computer can open Syntropy Health. Turn this on to pair your phone and other devices at home${net.tailscale ? " or on Tailscale" : ""}: only the devices you pair can connect.`;
}

/**
 * The on/off switch (Mac and Windows apps) or the addresses (servers), with the password requirement.
 * `onChange(net)` runs after a switch, when the server answers on its new address. `askPassword(enabled)`, on a phone's
 * screens, resolves to the password a switch takes there (null: don't switch).
 */
export function renderNetworkPanel(el, net, { onChange, askPassword, waited = 0 } = {}) {
  // syntropyhealth.local is announced a few seconds after the server starts listening; show it once it is.
  if (net.on_network && !net.local_name && waited < 3) {
    setTimeout(async () => {
      if (!el.isConnected) return;
      try { renderNetworkPanel(el, await networkStatus(), { onChange, askPassword, waited: waited + 1 }); } catch {}
    }, 3000);
  }
  const needsChoice = net.managed && !net.on_network && !net.password_set;
  mount(el, html`<div class="stack net-panel">
    ${net.managed ? html`<label class="set-row net-switch"><div class="set-label"><div class="set-title">Let your phone and other devices connect</div>
        <div class="set-hint">${explain(net)}</div></div>
        <div class="set-control"><span class="switch"><input type="checkbox" id="net-on" ${net.on_network ? "checked" : ""}><span></span></span></div></label>`
      : html`<p class="small muted">${explain(net)}</p>`}
    ${needsChoice ? html`<div class="banner warn net-needs-pass" hidden>${icon("shield")}<div class="grow">
        <p><b>Set a password first.</b> Without one, every device you pair opens everything here. Your phone gets its own sign-in either way.</p>
        <form class="net-pass" id="net-pass">
          <input class="input" type="password" id="net-pass1" minlength="8" autocomplete="new-password" placeholder="Password (8 or more characters)" aria-label="Password">
          <input class="input" type="password" id="net-pass2" autocomplete="new-password" placeholder="Confirm password" aria-label="Confirm password">
          <button class="btn btn-primary btn-sm" type="submit">Set password and turn on</button></form>
        ${net.password_optional ? html`<p class="small"><button class="link-btn" type="button" data-action="no-pass">Development mode: turn on without a password</button></p>` : ""}</div></div>` : ""}
    ${addressList(net)}
    ${net.on_network && !net.password_set ? html`<div class="banner warn">${icon("shield")}<div class="grow">No password is set: every device you pair can open all your records without signing in.</div></div>` : ""}
  </div>`);

  const apply = async (enabled, withoutPassword = false) => {
    const box = $("#net-on", el);
    const password = askPassword ? await askPassword(enabled) : undefined;
    if (password === null) { if (box) box.checked = !enabled; return; }
    if (box) box.disabled = true;
    try {
      const next = await switchNetwork(enabled, { withoutPassword, password });
      toast(enabled ? "Devices you pair can connect now" : "Only this computer can connect now", "good");
      renderNetworkPanel(el, next, { onChange, askPassword });
      onChange && onChange(next);
    } catch (err) {
      toast(err.message, "bad");
      renderNetworkPanel(el, net, { onChange, askPassword });
    }
  };
  $("#net-on", el)?.addEventListener("change", (e) => {
    if (e.target.checked && needsChoice) {
      e.target.checked = false;
      $(".net-needs-pass", el).hidden = false;
      return;
    }
    apply(e.target.checked);
  });
  $("#net-pass", el)?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const pass = $("#net-pass1", el).value;
    if (pass.length < 8) return toast("Choose a password of at least 8 characters.", "bad");
    if (pass !== $("#net-pass2", el).value) return toast("The passwords don't match.", "bad");
    await busy(e.submitter, async () => {
      try { await post("/api/auth/password", { current: null, new: pass }); }
      catch (err) { return toast(err.message, "bad"); }
      net = { ...net, password_set: true };
      apply(true);
    });
  });
  // Drawn again after each change (and while the .local name appears): one set of handlers, not one per drawing, or a
  // click would switch the network or copy an address several times over.
  el._netOff?.();
  el._netOff = onAction(el, {
    "no-pass": () => apply(true, true),
    "copy-addr": async ({ url }) => {
      try { await navigator.clipboard.writeText(url); toast("Copied", "good"); }
      catch { toast(url); }
    },
  });
}
