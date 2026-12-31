// Copyright © 2026 AiSSAY, Inc. All rights reserved.
// Use is governed by the LICENSE file that ships with this copy.
//
// pi.js: Tally in Pi. When the agent has finished, what it has just said is held against what the session ran.
import { ask } from "./ask.js";

export default function (pi) {
  let answering = false;
  pi.on("agent_end", async (_event, ctx) => {
    const file = ctx.sessionManager.getSessionFile();
    if (!file) return; // a session that is not being kept has no record to read
    // taken now: by the time the answer is back, `pi -p` has let go of the session
    const tell = ctx.hasUI ? ctx.ui.notify.bind(ctx.ui) : (text) => console.error(text);
    const said = await ask({ agent: "pi", transcript_path: file, stop_hook_active: answering });
    answering = false;
    try {
      if (said.systemMessage) tell(said.systemMessage, "warning");
      if (said.decision !== "block") return;
      answering = true;
      pi.sendUserMessage(said.reason, { deliverAs: "followUp" });
    } catch {
      answering = false; // the session was left while the answer was on its way
    }
  });
}
