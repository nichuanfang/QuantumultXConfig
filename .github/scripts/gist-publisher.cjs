"use strict";

const fs = require("fs");
const path = require("path");

function readReleasePlan(workspace) {
  const planPath = path.join(workspace, "dist", "release-plan.json");
  const plan = JSON.parse(fs.readFileSync(planPath, "utf8"));

  if (plan.version !== 1 || !Array.isArray(plan.items) || plan.items.length === 0) {
    throw new Error(`Invalid release plan: ${planPath}`);
  }

  return plan;
}

function loadReleaseItems(workspace, environment) {
  const plan = readReleasePlan(workspace);
  const workspaceRoot = path.resolve(workspace);
  const items = [];
  const seenTargets = new Set();

  for (const item of plan.items) {
    const secretName = item.gist_secret;
    const gistId = environment[secretName];
    if (!gistId) {
      throw new Error(`Missing Gist ID secret for ${item.id}: ${secretName}`);
    }

    const sourcePath = path.resolve(workspaceRoot, item.path);
    const relativePath = path.relative(workspaceRoot, sourcePath);
    if (relativePath.startsWith("..") || path.isAbsolute(relativePath)) {
      throw new Error(`Release artifact escapes the workspace for ${item.id}: ${item.path}`);
    }

    const target = `${gistId}/${item.gist_file}`;
    if (seenTargets.has(target)) {
      throw new Error(`Duplicate Gist target: ${target}`);
    }
    seenTargets.add(target);

    const content = fs.readFileSync(sourcePath, "utf8");
    if (!content.trim()) {
      throw new Error(`Release artifact for ${item.id} is empty: ${item.path}`);
    }

    items.push({
      id: item.id,
      gistId,
      sourcePath,
      gistFile: item.gist_file,
      content,
    });
  }

  return items;
}

function groupReleaseItems(items) {
  const groups = new Map();

  for (const item of items) {
    if (!groups.has(item.gistId)) {
      groups.set(item.gistId, { gistId: item.gistId, files: [] });
    }
    const group = groups.get(item.gistId);
    if (group.files.some((file) => file.gistFile === item.gistFile)) {
      throw new Error(`Duplicate Gist file in ${item.gistId}: ${item.gistFile}`);
    }
    group.files.push(item);
  }

  return [...groups.values()];
}

function verifyPublishedSecrets(items) {
  const hasActiveServer = (content) => {
    const match = content.match(/\[server_remote\]\n([\s\S]*?)\n\[filter_local\]/);
    if (!match) {
      throw new Error("Release artifact is missing [server_remote] or [filter_local]");
    }
    return match[1]
      .split("\n")
      .map((line) => line.trim())
      .some((line) => line && !/^[#;]|^\/\//.test(line));
  };

  for (const item of items) {
    if (!hasActiveServer(item.content)) {
      throw new Error(
        `Release artifact for ${item.id} has no injected subscription; `
          + "check QX_SERVER_REMOTE",
      );
    }
    const isFullProfile = item.sourcePath.replaceAll("\\", "/").endsWith(
      "/quantumultx_full.conf",
    );
    if (isFullProfile) {
      if (!/^passphrase\s*=\s*\S+/m.test(item.content)) {
        throw new Error(
          "Full release artifact has no injected MITM passphrase; "
            + "check QX_MITM_PASSPHRASE",
        );
      }
      if (!/^p12\s*=\s*\S+/m.test(item.content)) {
        throw new Error(
          "Full release artifact has no injected p12; check QX_MITM_P12",
        );
      }
    }
    if (!isFullProfile && /^passphrase\s*=|^p12\s*=/m.test(item.content)) {
      throw new Error(`Non-full release artifact ${item.id} contains MITM credentials`);
    }
  }
}

async function publishRelease(workspace, environment, github) {
  const items = loadReleaseItems(workspace, environment);
  verifyPublishedSecrets(items);
  const groups = groupReleaseItems(items);

  for (const group of groups) {
    const files = Object.fromEntries(
      group.files.map((file) => [file.gistFile, { content: file.content }]),
    );
    try {
      await github.rest.gists.update({
        gist_id: group.gistId,
        files,
      });
    } catch (error) {
      throw new Error(
        `${group.files.map((file) => file.id).join(", ")} `
          + `(${Object.keys(files).join(", ")}) failed with HTTP ${error.status}`,
        { cause: error },
      );
    }
    console.log(
      `Updated ${group.gistId}: ${group.files
        .map((file) => file.gistFile)
        .join(", ")}`,
    );
  }

  return groups.length;
}

module.exports = {
  groupReleaseItems,
  loadReleaseItems,
  publishRelease,
  readReleasePlan,
  verifyPublishedSecrets,
};
