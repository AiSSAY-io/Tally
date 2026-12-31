// Copyright © 2026 AiSSAY, Inc. All rights reserved.
// Use is governed by the LICENSE file that ships with this copy.
//
// opencode.js: Tally in OpenCode, and in Kilo Code, which is built on it. When a session comes to rest, what the agent has
// just said is held against what the session ran. When the record does not back it, a note says so in the corner of the screen.
import { fileURLToPath } from "node:url";
import { ask } from "./ask.js";

const SKILLS = fileURLToPath(new URL("../skills", import.meta.url));
const ME = /kilo/i.test(process.execPath) || Object.keys(process.env).some((k) => k.startsWith("KILO")) ? "kilo" : "opencode";

export const Tally = async ({ client }) => {
  const answered = new Set(); // a session that has been asked once: its answer is not sent back again
  const mine = async (id) => {
    try {
      return !(await client.session.get({ path: { id } })).data?.parentID; // not a sub-agent's
    } catch {
      return true;
    }
  };
  return {
    // "run Tally": the same skill the other programs find by themselves
    config: async (config) => {
      config.skills ??= {};
      config.skills.paths ??= [];
      if (!config.skills.paths.includes(SKILLS)) config.skills.paths.push(SKILLS);
    },
    event: async ({ event }) => {
      const id = event?.properties?.sessionID;
      if (event?.type !== "session.idle" || !id || !(await mine(id))) return;
      const said = await ask({ agent: ME, session_id: id, stop_hook_active: answered.delete(id) });
      if (!said.systemMessage) return;
      try {
        await client.tui.showToast({ body: { title: "Tally", message: said.systemMessage.replace(/^Tally: /gm, ""), variant: "warning", duration: 30_000 } });
      } catch {}
      if (said.decision !== "block") return;
      answered.add(id);
      try {
        await client.session.promptAsync({ path: { id }, body: { parts: [{ type: "text", text: said.reason }] } });
      } catch {
        answered.delete(id);
      }
    },
  };
};

export default Tally;
