// Sample data: a made-up person to look around with, kept apart from everyone real (app/services/sample_data.py).
import { del, post } from "./api.js";
import { busy, confirmDialog, toast } from "./ui.js";

export const isSample = (person) => person?.relationship === "sample";

/** Makes the sample person, and has the app open on them. */
export async function openSample() {
  const person = await post("/api/profiles/sample");
  try { localStorage.setItem("syntropy-profile", person.id); } catch {}
}

/** All of it, at once. There's nothing real in it to lose, and the setup steps bring it back, so it doesn't ask first; the
    iPhone app has no setup steps, so there it does. */
export async function removeSample(button, done) {
  if (document.documentElement.hasAttribute("data-native-nav")
    && !(await confirmDialog("Remove the sample person?", "To add them again, open Syntropy Health on your computer.", { confirmLabel: "Remove", danger: true }))) return;
  await busy(button, async () => {
    try { await del("/api/profiles/sample"); } catch (err) { toast(err.message, "bad"); return; }
    toast("Sample data removed", "good");
    await done();
  });
}
