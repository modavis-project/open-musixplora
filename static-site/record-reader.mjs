// Read exact members from a SHA-256-pinned Portable edition.
export function createRecordReader({pin, t, url = location.href, archiveMirror = "", siteMode = false, embedded = false}) {
  const localFetch = embedded ? {mode: "cors", credentials: "omit"} : {mode: "same-origin"};
  const base = new URL(url);
  const MIB = 1048576;

  function shaHex(bytes) {
    return Array.from(bytes, (x) => x.toString(16).padStart(2, "0")).join(
      "",
    );
  }
  async function sha(bytes) {
    return shaHex(
      new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
    );
  }
  const invalid = () =>
    new Error(
      t(
        "File integrity verification failed.",
        "Die Integritätsprüfung der Datei ist fehlgeschlagen.",
      ),
    );
  async function bytes(stream, limit) {
    const reader = stream.getReader(),
      chunks = [];
    let length = 0;
    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        length += value.length;
        if (length > limit) {
          await reader.cancel();
          throw invalid();
        }
        chunks.push(value);
      }
    } finally {
      reader.releaseLock();
    }
    const result = new Uint8Array(length);
    let pos = 0;
    for (const chunk of chunks) {
      result.set(chunk, pos);
      pos += chunk.length;
    }
    return result;
  }
  function compare(left, right) {
    // Python's source index sorts Unicode scalar values, including supplementary characters.
    const a = Array.from(left),
      b = Array.from(right);
    for (let i = 0; i < Math.min(a.length, b.length); i++) {
      const delta = a[i].codePointAt(0) - b[i].codePointAt(0);
      if (delta) return delta;
    }
    return a.length - b.length;
  }
  function locate(blocks, key) {
    let lo = 0,
      hi = blocks.length;
    while (lo < hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (compare(blocks[mid].last, key) < 0) lo = mid + 1;
      else hi = mid;
    }
    const block = blocks[lo];
    return block && compare(block.first, key) <= 0 ? block : null;
  }
  const utf8 = new TextDecoder("utf-8", { fatal: true });
  let indexPromise;
  async function loadIndex() {
    if (
      !globalThis.crypto?.subtle ||
      typeof DecompressionStream === "undefined"
    )
      throw Error(
        t(
          "Use an HTTPS site or localhost and a browser with raw DEFLATE support.",
          "Öffnen Sie die Seite über HTTPS oder localhost in einem Browser mit Unterstützung für das Format DEFLATE.",
        ),
      );
    const response = await fetch(new URL("index.json", base), localFetch);
    if (!response.ok)
      throw Error(
        t(
          "The edition index is unavailable.",
          "Das Verzeichnis der Datenausgabe ist nicht erreichbar.",
        ),
      );
    const data = await bytes(response.body, 32 * MIB);
    if ((await sha(data)) !== pin) throw invalid();
    const index = JSON.parse(utf8.decode(data));
    if (
      index.format !== "openMusiXplora-portable-records/1" ||
      index.compression !== "zip-deflate" ||
      !/^[A-Za-z0-9][A-Za-z0-9._-]*\.zip$/.test(index.archive.name) ||
      !Number.isSafeInteger(index.archive.bytes) ||
      index.archive.bytes <= 0
    )
      throw invalid();
    return index;
  }
  async function compressedBlock(index, block) {
    const {offset, compressed_bytes: length} = block, end = offset + length - 1;
    if (siteMode) {
      if (!/^(records|evidence)\/[0-9]{6}\.jsonl$/.test(block.member)) throw invalid();
      const response = await fetch(new URL("blocks/" + block.member + ".deflate", base), localFetch);
      if (!response.ok) throw Error(t("Archive file unavailable.", "Die Archivdatei ist nicht erreichbar."));
      const compressed = await bytes(response.body, length);
      if (compressed.length !== length) throw invalid();
      return {compressed, rangeUnseen: false};
    }
    const archiveURL = new URL(
      archiveMirror || index.archive.name,
      base,
    );
    const remote = archiveURL.origin !== base.origin;
    const response = await fetch(archiveURL, {
      mode: remote ? "cors" : "same-origin",
      credentials: "omit",
      referrerPolicy: "no-referrer",
      headers: { Range: "bytes=" + offset + "-" + end },
    });
    const range = "bytes " + offset + "-" + end + "/" + index.archive.bytes;
    const declaredRange = response.headers.get("Content-Range");
    // A CORS-filtered response cannot distinguish a hidden header from an absent one.
    const rangeUnseen =
      remote &&
      response.type === "cors" &&
      new URL(response.url).origin !== base.origin &&
      declaredRange === null;
    if (
      response.status !== 206 ||
      (!rangeUnseen && declaredRange !== range) ||
      !["identity", null].includes(response.headers.get("Content-Encoding"))
    ) {
      await response.body?.cancel();
      throw Error(
        t(
          "The host did not return the requested byte range. Use the offline reader below.",
          "Der Dateiserver hat den angeforderten Bytebereich nicht geliefert. Verwenden Sie die unten beschriebene Offline-Abfrage.",
        ),
      );
    }
    const compressed = await bytes(response.body, length);
    if (compressed.length !== length) throw invalid();
    return {compressed, rangeUnseen};

  }
  async function loadRow(index, kind, key) {
    const missing = () =>
      Error(
        t(
          "No entry has this exact identifier in this edition.",
          "In dieser Datenausgabe ist kein Eintrag mit dieser Kennung verzeichnet.",
        ),
      );
    const block = locate(
      index.blocks[kind === "id" ? "records" : "evidence"],
      key,
    );
    if (!block) throw missing();
    const { offset, compressed_bytes: length, bytes: size } = block,
      end = offset + length - 1;
    if (
      ![offset, length, size, end].every(Number.isSafeInteger) ||
      offset < 0 ||
      length < 1 ||
      size < 1 ||
      end >= index.archive.bytes ||
      Math.max(length, size) > 256 * MIB
    )
      throw invalid();
    const {compressed, rangeUnseen} = await compressedBlock(index, block);
    let inflate;
    try {
      inflate = new DecompressionStream("deflate-raw");
    } catch {
      throw Error(
        t(
          "This browser cannot decompress ZIP members. Use the offline reader below.",
          "Dieser Browser kann die ZIP-Daten nicht entpacken. Verwenden Sie die unten beschriebene Offline-Abfrage.",
        ),
      );
    }
    let plain;
    try {
      plain = await bytes(
        new Blob([compressed]).stream().pipeThrough(inflate),
        size,
      );
    } catch {
      throw invalid();
    }
    if (plain.length !== size || (await sha(plain)) !== block.sha256)
      throw invalid();
    const text = utf8.decode(plain);
    let start = 0;
    while (start < text.length) {
      const stop = text.indexOf("\n", start);
      if (stop < 0) throw invalid();
      const line = text.slice(start, stop),
        obj = JSON.parse(line);
      if ((kind === "id" ? obj.profile.id : obj.evidence_id) === key)
        return { obj, raw: line + "\n", range: length, rangeUnseen };
      start = stop + 1;
    }
    throw missing();
  }

  function index() {
    return indexPromise ??= loadIndex().catch(error => {
      indexPromise = undefined;
      throw error;
    });
  }

  return {
    index,
    async read(kind, key) {
      return loadRow(await index(), kind, key);
    },
  };
}
