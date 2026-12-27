"use strict";

/* Decides how a file is copied, within the limits of Amazon S3. */

const MiB = 2 ** 20;
const GiB = 2 ** 30;

const LIMITS = {
  singleCopy: 5 * GiB, // Largest file S3 copies in one request.
  parts: 10_000, // Most parts in one Multi-Part Upload.
  minPart: 5 * MiB, // Smallest part, except for the last one.
  maxPart: 5 * GiB,
  object: 10_000 * 5 * GiB, // Largest object: 48.8 TiB.
};

const MULTIPART_FROM = 100 * MiB; // AWS recommends Multi-Part from about here.
const PART_SIZE = 64 * MiB;

function planCopy(size) {
  if (size > LIMITS.object) {
    return { method: "rejected", reason: `larger than the S3 limit of ${LIMITS.object} bytes` };
  }
  if (size < MULTIPART_FROM) return { method: "single", parts: 1, partSize: size };

  // 64 MiB parts reach 625 GiB. Above that, larger parts keep the count at 10,000.
  const needed = Math.ceil(size / LIMITS.parts / MiB) * MiB;
  const partSize = Math.min(Math.max(PART_SIZE, needed), LIMITS.maxPart);
  return { method: "multipart", parts: Math.ceil(size / partSize), partSize };
}

module.exports = { LIMITS, planCopy };
