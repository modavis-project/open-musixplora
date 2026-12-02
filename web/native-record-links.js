/* Original identifier to static/Zenodo JSON member. Keep in sync with build_record_files.member_path. */
const bytes = new TextEncoder();
const reserved = /^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])$/u;

export function recordMember(id) {
  if (typeof id !== "string" || !id) throw new Error("An original catalogue ID is required");
  const encoded = bytes.encode(id);
  let hash = 0x811c9dc5;
  for (const octet of encoded) hash = Math.imul(hash ^ octet, 0x01000193);
  const bucket = (hash & 255).toString(16).padStart(2, "0");
  let key = id;
  if (/[^a-z0-9_-]/u.test(key) || reserved.test(key)) {
    key = "~" + Array.from(encoded, value => value.toString(16).padStart(2, "0")).join("");
  }
  if (key.length > 220) key = key.match(/.{1,220}/gu).map(part => "~" + part).join("/");
  return "records/" + bucket + "/" + key + ".json";
}

export function recordFileURL(id, baseDirectoryURL) {
  const base = new URL(baseDirectoryURL);
  if (!base.pathname.endsWith("/")) throw new Error("Expected a static download directory URL");
  return new URL(recordMember(id), base).href;
}

function compareIds(left, right) {
  // The source uses Unicode scalar order. JavaScript's default UTF-16 order differs above U+FFFF.
  const a = Array.from(left), b = Array.from(right);
  for (let i = 0; i < Math.min(a.length, b.length); i++) {
    const diff = a[i].codePointAt(0) - b[i].codePointAt(0);
    if (diff) return diff;
  }
  return a.length - b.length;
}

export function recordShard(id, manifest) {
  if (manifest?.format !== "openMusiXplora-record-files/1" || !Array.isArray(manifest.shards)) {
    throw new Error("Expected the verified native record inventory");
  }
  const shard = manifest.shards.find(row => compareIds(id,row.first) >= 0 && compareIds(id,row.last) <= 0);
  if (shard && !/^records-[0-9]{4,}\.zip$/u.test(shard.name)) throw new Error("Invalid archive filename");
  return shard || null;
}

export function zenodoMemberURL(id, manifest, versionRecordId, archiveNames) {
  if (!/^[1-9][0-9]{0,19}$/u.test(String(versionRecordId))) throw new Error("Expected a version-specific Zenodo record number");
  const shard = recordShard(id,manifest);
  if (!shard) return null;
  const file = archiveNames ? archiveNames[shard.name] : shard.name;
  if (typeof file !== "string" || !/\.zip$/iu.test(file) || file.trim() !== file ||
      /[\/\\\u0000-\u001f\u007f]/u.test(file) || bytes.encode(file).length > 255) {
    throw new Error("Invalid Zenodo archive filename");
  }
  const encode = value => encodeURIComponent(value).replace(/[!'()*]/gu, c => "%" + c.charCodeAt(0).toString(16).toUpperCase());
  const member = recordMember(id).split("/").map(encode).join("/");
  return "https://zenodo.org/records/" + versionRecordId + "/files/" + encode(file) + "/container/" + member;
}
