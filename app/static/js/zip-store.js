// Packs chosen files into one zip without compressing them, so a folder or a disc goes up as a single upload the
// server reads like any other zip. The files aren't copied in memory: the zip is a Blob that points at them.

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[n] = c >>> 0;
  }
  return table;
})();

async function crcOf(file, onBytes) {
  let crc = 0xffffffff;
  const reader = file.stream().getReader();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    for (let i = 0; i < value.length; i++) crc = CRC_TABLE[(crc ^ value[i]) & 0xff] ^ (crc >>> 8);
    onBytes?.(value.length);
  }
  return (crc ^ 0xffffffff) >>> 0;
}

// The plain zip format holds up to 4 GB and 65,535 files. Beyond that the person zips the folder themselves, which
// their computer does in the larger format.
export const MAX_PACKED_BYTES = 0xffffffff - 64 * 1024 * 1024;
export const MAX_PACKED_FILES = 65000;

/** `entries` is [{ name, file }]. `onProgress(fraction)` follows the reading every file needs for its checksum. */
export async function packFiles(entries, onProgress) {
  const total = entries.reduce((sum, e) => sum + e.file.size, 0);
  if (total > MAX_PACKED_BYTES || entries.length > MAX_PACKED_FILES) throw new Error("too large to pack");
  const encoder = new TextEncoder();
  const parts = [], central = [];
  let offset = 0, read = 0;
  for (const { name, file } of entries) {
    const nameBytes = encoder.encode(name);
    const crc = await crcOf(file, (n) => { read += n; onProgress?.(total ? read / total : 1); });
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true);
    local.setUint16(4, 20, true);
    local.setUint16(6, 0x0800, true);         // names are UTF-8
    local.setUint16(12, 0x21, true);          // 1 January 1980: the files' own dates say nothing useful
    local.setUint32(14, crc, true);
    local.setUint32(18, file.size, true);
    local.setUint32(22, file.size, true);
    local.setUint16(26, nameBytes.length, true);
    parts.push(local.buffer, nameBytes, file);
    const entry = new DataView(new ArrayBuffer(46));
    entry.setUint32(0, 0x02014b50, true);
    entry.setUint16(4, 20, true);
    entry.setUint16(6, 20, true);
    entry.setUint16(8, 0x0800, true);
    entry.setUint16(14, 0x21, true);
    entry.setUint32(16, crc, true);
    entry.setUint32(20, file.size, true);
    entry.setUint32(24, file.size, true);
    entry.setUint16(28, nameBytes.length, true);
    entry.setUint32(42, offset, true);
    central.push(entry.buffer, nameBytes);
    offset += 30 + nameBytes.length + file.size;
  }
  const centralSize = central.reduce((sum, part) => sum + part.byteLength, 0);
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, entries.length, true);
  end.setUint16(10, entries.length, true);
  end.setUint32(12, centralSize, true);
  end.setUint32(16, offset, true);
  return new Blob([...parts, ...central, end.buffer], { type: "application/zip" });
}

/** Every file under what was dropped, folders included, each with its path. */
export async function filesFromDrop(dataTransfer) {
  const roots = [...(dataTransfer.items || [])].map((item) => item.webkitGetAsEntry?.()).filter(Boolean);
  if (!roots.length) return [...(dataTransfer.files || [])].map((file) => ({ name: file.name, file }));
  const out = [];
  const walk = async (entry, path) => {
    if (entry.isFile) {
      out.push({ name: path + entry.name, file: await new Promise((resolve, reject) => entry.file(resolve, reject)) });
      return;
    }
    const reader = entry.createReader();
    for (;;) {      // a folder is read in batches until an empty one
      const batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
      if (!batch.length) break;
      for (const child of batch) await walk(child, `${path}${entry.name}/`);
    }
  };
  for (const root of roots) await walk(root, "");
  return out;
}
