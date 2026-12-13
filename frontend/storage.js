// Offline drafts are encrypted per authenticated session. No API response cache.
const enc = new TextEncoder(),
  dec = new TextDecoder();
async function sessionKey(token) {
  const raw = await crypto.subtle.digest(
    "SHA-256",
    enc.encode("house-outbox-v1/" + token),
  );
  return crypto.subtle.importKey("raw", raw, "AES-GCM", false, [
    "encrypt",
    "decrypt",
  ]);
}
async function saveOffline(body) {
  const token = S.token,
    iv = crypto.getRandomValues(new Uint8Array(12)),
    key = await sessionKey(token);
  const ct = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv },
    key,
    enc.encode(JSON.stringify(body)),
  );
  if (S.token !== token || S.demo) throw Error("Session changed");
  localStorage.setItem(
    "outbox:" + body.key,
    JSON.stringify({
      iv: [...iv],
      ct: [...new Uint8Array(ct)],
      ts: Date.now(),
    }),
  );
  pendingRecords.set(body.key, body);
}
async function restoreOffline() {
  const token = S.token;
  if (!token || S.demo) return;
  const key = await sessionKey(token);
  for (const k of Object.keys(localStorage).filter((k) =>
    k.startsWith("outbox:"),
  )) {
    try {
      const row = JSON.parse(localStorage.getItem(k));
      if (Date.now() - row.ts > 7 * 86400000) {
        localStorage.removeItem(k);
        continue;
      }
      const body = JSON.parse(
        dec.decode(
          await crypto.subtle.decrypt(
            { name: "AES-GCM", iv: new Uint8Array(row.iv) },
            key,
            new Uint8Array(row.ct),
          ),
        ),
      );
      if (S.token !== token || S.demo) return;
      if (k === "outbox:" + body.key && /^[0-9a-f-]{36}$/.test(body.key))
        pendingRecords.set(body.key, body);
    } catch {
      /* Other sessions cannot read these drafts. */
    }
  }
  renderPending();
}
function discardOffline(key) {
  pendingRecords.delete(key);
  localStorage.removeItem("outbox:" + key);
}
function clearOffline() {
  for (const k of pendingRecords.keys()) discardOffline(k);
}
async function vaultKey(secret, salt) {
  const key = await crypto.subtle.importKey(
    "raw",
    enc.encode(secret),
    "PBKDF2",
    false,
    ["deriveKey"],
  );
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", salt, iterations: 600000, hash: "SHA-256" },
    key,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  );
}
const vaultType = "application/x-house-vault";
async function lockFile(file, secret) {
  if (!["image/png", "image/jpeg", "application/pdf"].includes(file.type))
    throw Error("Select a PDF, JPG or PNG.");
  const salt = crypto.getRandomValues(new Uint8Array(16)),
    iv = crypto.getRandomValues(new Uint8Array(12));
  const key = await vaultKey(secret, salt),
    data = await new Blob([file.type + "\n", file]).arrayBuffer();
  const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, data);
  return readFile(new Blob(["HOS1", salt, iv, ct], { type: vaultType }));
}
async function unlockFile(blob, id) {
  const secret = $("#unlock" + id);
  if (!secret.value) throw Error("Enter the document passphrase");
  const data = new Uint8Array(await blob.arrayBuffer()),
    key = await vaultKey(secret.value, data.slice(4, 20));
  secret.value = "";
  const plain = new Uint8Array(
    await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: data.slice(20, 32) },
      key,
      data.slice(32),
    ),
  );
  const pos = plain.indexOf(10),
    type = dec.decode(plain.slice(0, pos));
  if (!["image/png", "image/jpeg", "application/pdf"].includes(type))
    throw Error("Invalid document");
  return new Blob([plain.slice(pos + 1)], { type });
}
