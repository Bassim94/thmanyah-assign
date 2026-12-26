"use strict";

const { createHash, timingSafeEqual } = require("node:crypto");
const { readFileSync } = require("node:fs");

const hash = (text) => createHash("sha256").update(text).digest();
const password = hash(readFileSync("/run/secrets/editor_password", "utf8").trim());
const user = { username: "admin", permissions: "*" };

module.exports = {
  uiPort: 1880,
  flowFile: "/flow/flows.json",
  flowFilePretty: true,
  credentialSecret: false, // The flow stores no credentials.

  // The editor asks for the user "admin" and the generated password.
  adminAuth: {
    type: "credentials",
    users: async (name) => (name === user.username ? user : null),
    authenticate: async (name, given) =>
      name === user.username && timingSafeEqual(hash(given), password) ? user : null,
  },

  // Function nodes reach the copy functions with global.get("s3copy").
  functionGlobalContext: { s3copy: require("./s3-copy") },

  // Extra nodes and modules are added to the image, not from the editor.
  functionExternalModules: false,
  externalModules: { palette: { allowInstall: false }, modules: { allowInstall: false } },
  telemetry: { enabled: false },
  editorTheme: { tours: false },
  logging: { console: { level: "info", metrics: false, audit: false } },
};
