"use strict";

/*
 * Copies new and changed files from one S3 bucket to another.
 *
 * The Node-RED flow calls these functions in this order:
 *   findNewFiles -> planCopy -> copySingle or copyMultipart -> verify -> finish
 *
 * The data moves inside AWS. It never passes through this computer.
 */

const { randomUUID } = require("node:crypto");
const { appendFile, readFile } = require("node:fs/promises");
const {
  S3Client,
  AbortMultipartUploadCommand,
  CompleteMultipartUploadCommand,
  CopyObjectCommand,
  CreateMultipartUploadCommand,
  DeleteObjectCommand,
  HeadObjectCommand,
  ListMultipartUploadsCommand,
  UploadPartCopyCommand,
  paginateListObjectsV2,
} = require("@aws-sdk/client-s3");
const { planCopy } = require("./plan");

const SOURCE = process.env.SOURCE_BUCKET;
const DESTINATION = process.env.DESTINATION_BUCKET;
const LOG_DIR = process.env.LOG_DIR;

const FILES_AT_ONCE = 4;
const PARTS_AT_ONCE = 8;
const MAX_FILES_PER_RUN = 500; // The rest follow in the next run.
const FIRST_RETRY_MS = 60_000;
const LAST_RETRY_MS = 3_600_000;
const COPIED_HEADERS = ["CacheControl", "ContentDisposition", "ContentEncoding", "ContentLanguage", "ContentType"];

const client = new S3Client({
  maxAttempts: 5, // Each request, and so each part, is retried on its own.
  requestHandler: { connectionTimeout: 5_000, socketTimeout: 120_000 },
  // Without a credentials file, the SDK uses the role of the server it runs on.
  credentials: process.env.CREDENTIALS_FILE ? readCredentials : undefined,
});

let stop = new AbortController();
let cleaned = false;
let scanning = false;
let health = { ok: false, last_run: null, last_error: "no run yet" };
const active = new Set(); // Files being copied now.
const current = new Map(); // Files known to be the same in both buckets.
const failures = new Map(); // Files to try again later.
const fileSlot = slots(FILES_AT_ONCE);

async function readCredentials() {
  const saved = JSON.parse(await readFile(process.env.CREDENTIALS_FILE, "utf8"));
  return {
    accessKeyId: saved.AccessKeyId,
    secretAccessKey: saved.SecretAccessKey,
    sessionToken: saved.SessionToken,
    expiration: new Date(saved.Expiration),
  };
}

const quoted = (etag) => `"${etag}"`;
const send = (command) => client.send(command, { abortSignal: stop.signal });

/** Called when the flow starts. Ends work left from before the flow was changed. */
function start() {
  stop.abort();
  stop = new AbortController();
  active.clear();
  cleaned = false;
}

/** Files that are missing or different in the destination. */
async function findNewFiles() {
  if (scanning) return [];
  scanning = true;
  try {
    if (!cleaned) await removeUnfinishedUploads();
    cleaned = true;

    const [source, destination] = await Promise.all([list(SOURCE), list(DESTINATION)]);
    const found = [];
    await eachLimit([...source.values()], PARTS_AT_ONCE, async (file) => {
      if (found.length >= MAX_FILES_PER_RUN || active.has(file.key) || mustWait(file)) return;
      if (await isCurrent(file, destination.get(file.key))) return;
      active.add(file.key);
      found.push({ ...file, id: randomUUID() });
    });
    health = { ok: true, last_run: new Date().toISOString(), last_error: null };
    return found;
  } catch (error) {
    health = { ...health, ok: false, last_error: describe(error) };
    await log({ event: "list_failed", error: describe(error) });
    return [];
  } finally {
    scanning = false;
  }
}

async function list(bucket) {
  const files = new Map();
  for await (const page of paginateListObjectsV2({ client }, { Bucket: bucket }, { abortSignal: stop.signal })) {
    for (const item of page.Contents ?? []) {
      files.set(item.Key, { key: item.Key, size: item.Size, etag: item.ETag.replaceAll('"', "") });
    }
  }
  return files;
}

/** Each copy remembers the ETag of its source, so any change is noticed. */
async function isCurrent(file, copy) {
  if (!copy) return false;
  const pair = `${file.etag} ${copy.etag}`;
  if (current.get(file.key) === pair) return true;
  try {
    const head = await send(new HeadObjectCommand({ Bucket: DESTINATION, Key: file.key }));
    if (head.ContentLength !== file.size || head.Metadata?.["source-etag"] !== file.etag) return false;
  } catch (error) {
    if (error.name === "NotFound") return false;
    throw error;
  }
  current.set(file.key, pair);
  return true;
}

function mustWait(file) {
  const failure = failures.get(file.key);
  return failure?.etag === file.etag && Date.now() < failure.retryAt;
}

/** A copy that was cut off leaves parts behind. They are billed until removed. */
async function removeUnfinishedUploads() {
  const { Uploads: uploads = [] } = await send(new ListMultipartUploadsCommand({ Bucket: DESTINATION }));
  for (const { Key, UploadId } of uploads) {
    await send(new AbortMultipartUploadCommand({ Bucket: DESTINATION, Key, UploadId }));
    await log({ event: "unfinished_upload_removed", key: Key });
  }
}

/** The settings both copy methods share. Fails if the source changed meanwhile. */
async function prepare(file) {
  const head = await send(new HeadObjectCommand({ Bucket: SOURCE, Key: file.key, IfMatch: quoted(file.etag) }));
  return {
    target: {
      Bucket: DESTINATION,
      Key: file.key,
      Metadata: { ...head.Metadata, "source-etag": file.etag },
      ChecksumAlgorithm: "CRC64NVME",
      ...Object.fromEntries(COPIED_HEADERS.filter((name) => head[name]).map((name) => [name, head[name]])),
    },
    from: {
      CopySource: `${SOURCE}/${file.key.split("/").map(encodeURIComponent).join("/")}`,
      CopySourceIfMatch: quoted(file.etag),
    },
  };
}

function copySingle(file) {
  return timed(async () => {
    const { target, from } = await prepare(file);
    await send(new CopyObjectCommand({ ...target, ...from, MetadataDirective: "REPLACE", TaggingDirective: "REPLACE" }));
  });
}

function copyMultipart(file, plan, onProgress = () => {}) {
  return timed(async () => {
    const { target, from } = await prepare(file);
    const { UploadId } = await send(new CreateMultipartUploadCommand({ ...target, ChecksumType: "FULL_OBJECT" }));
    const upload = { Bucket: DESTINATION, Key: file.key, UploadId };
    try {
      const parts = [];
      await eachLimit(Array.from({ length: plan.parts }, (_, index) => index), PARTS_AT_ONCE, async (index) => {
        const first = index * plan.partSize;
        const last = Math.min(first + plan.partSize, file.size) - 1;
        const { CopyPartResult: part } = await send(new UploadPartCopyCommand({
          ...upload, ...from, PartNumber: index + 1, CopySourceRange: `bytes=${first}-${last}`,
        }));
        parts[index] = { PartNumber: index + 1, ETag: part.ETag, ChecksumCRC64NVME: part.ChecksumCRC64NVME };
        onProgress(parts.filter(Boolean).length, plan.parts);
      });
      await send(new CompleteMultipartUploadCommand({
        ...upload, MultipartUpload: { Parts: parts }, ChecksumType: "FULL_OBJECT", MpuObjectSize: file.size,
      }));
    } catch (error) {
      // Not sent through "send", so that it also works while the flow is stopping.
      await client.send(new AbortMultipartUploadCommand(upload)).catch(() => {});
      throw error;
    }
  });
}

/** Runs a copy when a slot is free. Returns the seconds the copy itself took. */
function timed(copy) {
  return fileSlot(async () => {
    const started = performance.now();
    await copy();
    return (performance.now() - started) / 1000;
  });
}

/** Compares both files. A copy that differs is deleted, so it is copied again. */
async function verify(file) {
  const [source, copy] = await Promise.all([
    send(new HeadObjectCommand({ Bucket: SOURCE, Key: file.key, IfMatch: quoted(file.etag), ChecksumMode: "ENABLED" })),
    send(new HeadObjectCommand({ Bucket: DESTINATION, Key: file.key, ChecksumMode: "ENABLED" })),
  ]);
  try {
    return compare(source, copy);
  } catch (error) {
    await send(new DeleteObjectCommand({ Bucket: DESTINATION, Key: file.key }));
    throw error;
  }
}

/** Uses the strongest proof both files offer. */
function compare(source, copy) {
  if (source.ContentLength !== copy.ContentLength) {
    throw new Error(`size differs: ${source.ContentLength} and ${copy.ContentLength} bytes`);
  }
  if (source.ChecksumCRC64NVME && copy.ChecksumCRC64NVME) {
    if (source.ChecksumCRC64NVME !== copy.ChecksumCRC64NVME) throw new Error("checksum differs");
    return { method: "CRC64NVME", checksum: copy.ChecksumCRC64NVME };
  }
  // Older files may have no such checksum. If only the size was compared, the log says so.
  return { method: "size", checksum: null };
}

/** Ends the work on a file: writes its log entry and plans a retry if it failed. */
async function finish({ file, plan, seconds, verified, error }) {
  const status = plan?.method === "rejected" ? "rejected" : error ? "failed" : "copied";
  const attempt = (failures.get(file.key)?.etag === file.etag ? failures.get(file.key).attempt : 0) + 1;
  if (status === "copied") {
    failures.delete(file.key);
  } else {
    const wait = Math.min(FIRST_RETRY_MS * 2 ** (attempt - 1), LAST_RETRY_MS);
    failures.set(file.key, { etag: file.etag, attempt, retryAt: status === "rejected" ? Infinity : Date.now() + wait });
  }
  active.delete(file.key);

  return log({
    event: "transfer",
    id: file.id,
    status,
    key: file.key,
    source: SOURCE,
    destination: DESTINATION,
    bytes: file.size,
    method: plan?.method ?? null,
    parts: plan?.parts ?? null,
    part_bytes: plan?.partSize ?? null,
    seconds: seconds === undefined ? null : Number(seconds.toFixed(3)),
    mb_per_second: seconds ? Number((file.size / 1e6 / seconds).toFixed(1)) : null,
    verified_by: verified?.method ?? null,
    checksum: verified?.checksum ?? null,
    attempt,
    error: error?.message ?? plan?.reason ?? null,
  });
}

/** One JSON object per line, to the container log and to a file for each day. */
async function log(fields) {
  const entry = { time: new Date().toISOString(), ...fields };
  const line = JSON.stringify(entry);
  console.log(line);
  await appendFile(`${LOG_DIR}/transfers-${entry.time.slice(0, 10)}.jsonl`, `${line}\n`);
  return entry;
}

const describe = (error) => `${error.name}: ${error.message}`;

/** Runs a task for each item, a few at a time. After an error, running tasks finish and no new ones start. */
async function eachLimit(items, limit, task) {
  let next = 0;
  let failure;
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, async () => {
    while (next < items.length && !failure) {
      try {
        await task(items[next++]);
      } catch (error) {
        failure ??= error;
      }
    }
  }));
  if (failure) throw failure;
}

function slots(limit) {
  let used = 0;
  const waiting = [];
  return async (task) => {
    if (used < limit) used++;
    else await new Promise((resolve) => waiting.push(resolve));
    try {
      return await task();
    } finally {
      // Hand the slot to the next task, or free it.
      if (waiting.length) waiting.shift()();
      else used--;
    }
  };
}

module.exports = {
  start, findNewFiles, planCopy, copySingle, copyMultipart, verify, compare, finish,
  health: () => ({ ...health, copying: active.size }),
};
