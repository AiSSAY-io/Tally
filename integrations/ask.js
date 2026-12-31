// Copyright © 2026 AiSSAY, Inc. All rights reserved.
// Use is governed by the LICENSE file that ships with this copy.
//
// ask.js: run tally_live.py for a coding agent whose plugins are JavaScript, and give back what it says.
// It hands over which session, and nothing else. Whatever goes wrong comes back as nothing to say.
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const LIVE = fileURLToPath(new URL("../tally_live.py", import.meta.url));
const PYTHONS = [["python3"], ["python"], ["py", "-3"]];
const LONGEST = 30_000;

function once([command, ...first], about) {
  return new Promise((done) => {
    let out = "";
    let child;
    try {
      child = spawn(command, [...first, LIVE], { stdio: ["pipe", "pipe", "ignore"], windowsHide: true });
    } catch {
      return done(null);
    }
    const stop = setTimeout(() => child.kill(), LONGEST);
    child.on("error", () => (clearTimeout(stop), done(null)));
    child.stdout.on("data", (piece) => (out += piece));
    child.stdin.on("error", () => {});
    child.on("close", (code) => {
      clearTimeout(stop);
      if (code !== 0) return done(null);
      try {
        done(out.trim() ? JSON.parse(out) : {});
      } catch {
        done({});
      }
    });
    child.stdin.end(JSON.stringify(about));
  });
}

/** {} for nothing to say; {systemMessage} for the person, and {decision, reason} when the agent is to be told too. */
export async function ask(about) {
  for (const python of PYTHONS) {
    const said = await once(python, about);
    if (said) return said;
  }
  return {};
}
