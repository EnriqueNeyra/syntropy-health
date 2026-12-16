// A clinical note as a page to read. Notes reach here as plain text in one simple form (see app/connectors/note_text.py): "## "
// headings, "• " lists, tabs between a table's cells. What a source sent as plain text to begin with has none of that, only what
// its system typed: capitals for headings, lines broken at a fixed width, columns lined up with spaces. This reads both.
import { html } from "./ui.js";

const HEADING = /^## +(.+)$/;
const ITEM = /^(\s*)(•|[-*–](?=\s)|\(?\d{1,2}[.)](?=\s))\s+(\S.*)$/;
const RULE = /^\s*([-=_*~.])\1{3,}\s*$/;
const LABEL_ONLY = /^[A-Z][^:.!?]{1,60}:$/;
const PAIR = /^([A-Z][^:.!?;]{0,38}):\s+(\S.*)$/;
const COLUMNS = /\S {3,}\S/;
const VALUE_HEADS = /^(values?|results?|dates?|reactions?|status|dose|comments?|readings?|details?|descriptions?|notes?|when|units?|type)$/i;

/** The text without its heading marks, for copying, printing and anything else that isn't this page. */
export const plainNote = (text) => String(text || "").replace(/^## /gm, "");

/** A few words of a text on one line, for a list. */
export function oneLine(text, most = 90) {
  const line = plainNote(text).replace(/\s+/g, " ").trim();
  return line.length > most ? `${line.slice(0, most).replace(/\s+\S*$/, "")}…` : line;
}

/** Where a search was found in a record's text, with the words marked. */
export function foundIn(r, q) {
  const words = String(q || "").split(/\s+/).map((w) => w.replace(/[^\p{L}\p{N}]/gu, "")).filter((w) => w.length > 1);
  if (!r.match || !words.length) return "";
  const parts = r.match.split(new RegExp(`(${words.map((w) => w.replace(/s$/i, "")).join("|")})`, "i"));
  return html`<div class="found">${parts.map((p, i) => (i % 2 ? html`<mark>${p}</mark>` : p))}</div>`;
}

const shouted = (line) => line.length <= 70 && !PAIR.test(line) && /[A-Z]{3}/.test(line) && !/[a-z]/.test(line) && !/\d{3,}/.test(line) && !/[.;,]$/.test(line);

/** The width the source broke its lines at, if it did: many lines reach it and none pass it. */
function wrapWidth(lines) {
  const lengths = lines.filter((l) => !/\t/.test(l) && !COLUMNS.test(l.trim())).map((l) => l.length);
  const most = Math.max(0, ...lengths);
  return most >= 50 && most <= 140 && lengths.filter((n) => n > most - 14).length >= 2 ? most : 0;
}

function cellsOf(line) {
  if (line.includes("\t")) return line.split("\t").map((c) => c.trim());
  if (/\S \| \S|^\| | \|$/.test(line)) return line.replace(/^\s*\|\s?|\s?\|\s*$/g, "").split(/\s?\|\s?/).map((c) => c.trim());
  return null;
}

/** The text as blocks: {kind: heading | text | list | pairs | table | pre}. */
export function readNote(text) {
  const lines = String(text || "").replace(/\r\n?/g, "\n").split("\n").map((l) => l.trimEnd());
  const wrap = wrapWidth(lines);
  const blocks = [];
  let open = null;          // the block the next line may belong to
  const start = (block) => { blocks.push(block); open = block; return block; };
  // The next word wouldn't have fitted, or a long line stops mid-sentence: it ended because the page did, not the thought.
  const runsOn = (before, line) => (before.length >= 45 && !/[.:;!?]$/.test(before) && !COLUMNS.test(before.trim()) && /^\s*[a-z]/.test(line))
    || wrap > 0 && before.length + 1 + line.trim().split(" ")[0].length > wrap - 3;
  let before = "";
  lines.forEach((line, i) => {
    const bare = line.trim();
    const next = lines[i + 1]?.trim() || "";
    if (!bare || RULE.test(line)) { open = null; before = ""; return; }
    const heading = line.match(HEADING);
    const item = line.match(ITEM);
    const cells = cellsOf(line);
    const continues = before && runsOn(before, line);
    if (heading) { start({ kind: "heading", text: heading[1].replace(/:$/, "") }); open = null; }
    else if (cells && cells.length > 1) (open?.kind === "table" ? open : start({ kind: "table", rows: [] })).rows.push(cells);
    else if (item && !(continues && /^[-*–]$/.test(item[2]))) {
      const level = Math.min(3, Math.floor(item[1].replace(/\t/g, "  ").length / 2));
      (open?.kind === "list" ? open : start({ kind: "list", items: [] })).items.push({ level, mark: /\d/.test(item[2]) ? item[2] : "", text: item[3] });
    } else if (open?.kind === "list" && (continues || /^\s{2,}/.test(line))) open.items.at(-1).text += `${continues || /^[a-z]/.test(bare) ? " " : "\n"}${bare}`;
    else if (open?.kind === "pre" ? / {2,}\S/.test(bare) : COLUMNS.test(bare) && COLUMNS.test(next)) (open?.kind === "pre" ? open : start({ kind: "pre", lines: [] })).lines.push(line);
    else if (!continues && (shouted(bare) && !(open?.kind === "text" && shouted(before.trim()))) || LABEL_ONLY.test(bare) && next && !continues) {
      start({ kind: "heading", text: bare.replace(/\s*:$/, "") });
      open = null;
    } else if (!continues && (PAIR.test(bare) || /^\S.{0,38}? {3,}\S/.test(bare))) {
      const [, name, value] = bare.match(PAIR) || bare.match(/^(\S.*?):? {3,}(\S.*)$/);
      (open?.kind === "pairs" ? open : start({ kind: "pairs", rows: [] })).rows.push([name, value]);
    } else if (open?.kind === "pairs" && continues) open.rows.at(-1)[1] += ` ${bare}`;
    else if (open?.kind === "text") { if (continues) open.lines[open.lines.length - 1] += ` ${bare}`; else open.lines.push(bare); }
    else start({ kind: "text", lines: [bare] });
    before = line;
  });
  return blocks.map(settle);
}

/** Columns lined up with spaces are a table where every line has as many; one "Name: value" alone is a line of text. */
function settle(block) {
  if (block.kind === "pre") {
    const rows = block.lines.map((l) => l.trim().split(/ {2,}/));
    return rows.every((r) => r.length === rows[0].length) ? { kind: "table", rows } : block;
  }
  if (block.kind === "pairs" && block.rows.length === 1) return { kind: "text", label: block.rows[0][0], lines: [block.rows[0][1]] };
  return block;
}

function tableBlock({ rows }) {
  const width = Math.max(...rows.map((r) => r.length));
  const first = rows[0];
  const named = rows.length > 1 && first.length === width && first.every((c) => c && c.length <= 40 && !/\d/.test(c)) && (width > 2 || VALUE_HEADS.test(first[1]));
  const cell = (r, i) => r[i] ?? "";
  const columns = [...Array(width).keys()];
  return html`<div class="table-wrap"><table class="note-table">${named ? html`<thead><tr>${columns.map((i) => html`<th scope="col">${first[i]}</th>`)}</tr></thead>` : ""}
    <tbody>${rows.slice(named ? 1 : 0).map((r) => html`<tr>${columns.map((i) => html`<td>${cell(r, i)}</td>`)}</tr>`)}</tbody></table></div>`;
}

const SMALL = new Set(["and", "or", "of", "the", "to", "in", "on", "for", "by", "at", "a", "with", "no"]);
/** SHOUTED WORDS at a speaking volume, unless some are short enough to be initials: HPI, MRI KNEE, ECG RESULTS. */
function spoken(text) {
  const words = text.match(/\p{L}+/gu) || [];
  const plain = words.every((w) => w === w.toUpperCase() && (w.length > 3 || SMALL.has(w.toLowerCase())));
  return plain ? text.charAt(0) + text.slice(1).toLowerCase() : text;
}
const broken = (lines) => lines.map((l, i) => html`${i ? html`<br>` : ""}${l}`);

export function noteHtml(text) {
  return html`<div class="note-text">${readNote(text).map((b) => {
    switch (b.kind) {
      case "heading": return html`<h3>${spoken(b.text)}</h3>`;
      case "list": return html`<ul>${b.items.map((i) => html`<li class="l${i.level} ${i.mark ? "numbered" : ""}"><span class="mark" aria-hidden="${!i.mark}">${i.mark || "•"}</span><span>${broken(i.text.split("\n"))}</span></li>`)}</ul>`;
      case "pairs": return html`<dl>${b.rows.map(([name, value]) => html`<div><dt>${spoken(name)}</dt><dd>${value}</dd></div>`)}</dl>`;
      case "table": return tableBlock(b);
      case "pre": return html`<pre>${b.lines.join("\n")}</pre>`;
      default: return html`<p>${b.label ? html`<b>${spoken(b.label)}:</b> ` : ""}${broken(b.lines)}</p>`;
    }
  })}</div>`;
}
