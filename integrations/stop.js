// Copyright © 2026 AiSSAY, Inc. All rights reserved.
// Use is governed by the LICENSE file that ships with this copy.
//
// stop.js: Tally for Qwen Code, which can start a program without a shell. In a shell on Windows it loses the quotes round a path,
// and a path there often has a space in it. What it hands over goes to tally_live.py as it is, and the answer comes back.
import { ask } from "./ask.js";

let given = "";
try {
  for await (const piece of process.stdin.setEncoding("utf8")) given += piece;
  const said = await ask(JSON.parse(given));
  if (said.systemMessage) process.stdout.write(JSON.stringify(said));
} catch {} // whatever goes wrong is nothing to say
