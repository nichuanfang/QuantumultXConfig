"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");

const {
  groupReleaseItems,
  loadReleaseItems,
  publishRelease,
  verifyPublishedSecrets,
} = require("../../.github/scripts/gist-publisher.cjs");

function createWorkspace(items) {
  const workspace = fs.mkdtempSync(path.join(os.tmpdir(), "quantumultx-release-"));
  fs.mkdirSync(path.join(workspace, "dist"));
  fs.writeFileSync(
    path.join(workspace, "dist", "release-plan.json"),
    JSON.stringify({ version: 1, items }),
  );
  for (const item of items) {
    fs.mkdirSync(path.dirname(path.join(workspace, item.path)), { recursive: true });
    fs.writeFileSync(
      path.join(workspace, item.path),
      [
        `# ${item.id}`,
        "[server_remote]",
        "https://example.com/qx.txt, tag=test",
        "",
        "[filter_local]",
        "final, proxy",
        "[mitm]",
        item.id === "full" ? "passphrase = test" : "",
        item.id === "full" ? "p12 = dGVzdA==" : "",
        "",
      ].join("\n"),
    );
  }
  return workspace;
}

function releaseItem(id, gistFile) {
  return {
    id,
    path: `dist/quantumultx_${id}.conf`,
    gist_file: gistFile,
    gist_secret: "QX_GIST_ID",
  };
}

test("groups both profiles into one Gist update", () => {
  const workspace = createWorkspace([
    releaseItem("full", "qx.conf"),
    releaseItem("minimal", "qx.minimal.conf"),
  ]);

  const items = loadReleaseItems(workspace, { QX_GIST_ID: "existing-gist" });
  const groups = groupReleaseItems(items);

  assert.equal(groups.length, 1);
  assert.equal(groups[0].gistId, "existing-gist");
  assert.deepEqual(
    groups[0].files.map((file) => file.gistFile),
    ["qx.conf", "qx.minimal.conf"],
  );
});

test("publishes all files with one API call", async () => {
  const workspace = createWorkspace([
    releaseItem("full", "qx.conf"),
    releaseItem("minimal", "qx.minimal.conf"),
  ]);
  const calls = [];
  const github = {
    rest: {
      gists: {
        update: async (request) => calls.push(request),
      },
    },
  };

  const count = await publishRelease(
    workspace,
    { QX_GIST_ID: "existing-gist" },
    github,
  );

  assert.equal(count, 1);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].gist_id, "existing-gist");
  assert.deepEqual(Object.keys(calls[0].files), ["qx.conf", "qx.minimal.conf"]);
  assert.equal(
    calls[0].files["qx.conf"].content,
    "# full\n[server_remote]\nhttps://example.com/qx.txt, tag=test\n\n"
      + "[filter_local]\nfinal, proxy\n[mitm]\npassphrase = test\np12 = dGVzdA==\n",
  );
});

test("rejects a missing secret before the API update", async () => {
  const workspace = createWorkspace([releaseItem("full", "qx.conf")]);
  const calls = [];
  const github = {
    rest: { gists: { update: async (request) => calls.push(request) } },
  };

  await assert.rejects(
    publishRelease(workspace, {}, github),
    /QX_GIST_ID/,
  );
  assert.equal(calls.length, 0);
});

test("rejects an empty release artifact", () => {
  const workspace = createWorkspace([releaseItem("full", "qx.conf")]);
  fs.writeFileSync(path.join(workspace, "dist", "quantumultx_full.conf"), "");

  assert.throws(
    () => loadReleaseItems(workspace, { QX_GIST_ID: "existing-gist" }),
    /empty/,
  );
});

test("reports the Gist file after an API error", async () => {
  const workspace = createWorkspace([releaseItem("full", "qx.conf")]);
  const github = {
    rest: {
      gists: {
        update: async () => {
          throw Object.assign(new Error("server error"), { status: 500 });
        },
      },
    },
  };

  await assert.rejects(
    publishRelease(workspace, { QX_GIST_ID: "existing-gist" }, github),
    /full \(qx\.conf\) failed with HTTP 500/,
  );
});

test("rejects artifacts without injected subscription or MITM credentials", () => {
  const full = createWorkspace([releaseItem("full", "qx.conf")]);
  const items = loadReleaseItems(full, { QX_GIST_ID: "existing-gist" });
  items[0].content = items[0].content.replace(
    "https://example.com/qx.txt, tag=test",
    "# subscription is not configured",
  );
  assert.throws(() => verifyPublishedSecrets(items), /QX_SERVER_REMOTE/);

  const missingMitm = createWorkspace([releaseItem("full", "qx.conf")]);
  const mitmItems = loadReleaseItems(missingMitm, {
    QX_GIST_ID: "existing-gist",
  });
  mitmItems[0].content = mitmItems[0].content.replace(/^passphrase = .*\n/m, "");
  assert.throws(() => verifyPublishedSecrets(mitmItems), /QX_MITM_PASSPHRASE/);
});

test("rejects MITM credentials in a non-full profile", () => {
  const workspace = createWorkspace([releaseItem("minimal", "qx.minimal.conf")]);
  const items = loadReleaseItems(workspace, { QX_GIST_ID: "existing-gist" });
  items[0].content = items[0].content.replace(
    "[mitm]\n",
    "[mitm]\npassphrase = leaked\n",
  );

  assert.throws(() => verifyPublishedSecrets(items), /contains MITM credentials/);
});
