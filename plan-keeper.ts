// Copyright 2026 aitchwhy-ple authors
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

/**
 * A2 plan-keeping compaction. Pi's compaction summarizes the oldest messages,
 * and the first of them is the task statement, so after a few compactions the
 * model works from a summary of a summary of what it was asked. In our v0 dev
 * run two of three failures stopped right after a compaction. Before each
 * model request, if the context starts from a compaction summary, this puts
 * the task statement (and the deliverables the harness watches) back in front
 * of the summary, verbatim. The brief file holds only the task instruction the
 * model was already given and file names derived from it.
 */
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { readFileSync } from "node:fs";

const HEAD =
	"ORIGINAL TASK STATEMENT, kept verbatim by the harness across context" +
	" compaction. Files you already wrote are still in the task container;" +
	" check them before redoing work.\n\n";

export default function registerPlanKeeper(pi: ExtensionAPI) {
	const file = process.env.TASK_BRIEF_FILE;
	if (!file) return;
	const brief = readFileSync(file, "utf8");
	pi.on("context", (event) => {
		const i = event.messages.findIndex(
			(m: any) => m.role === "compactionSummary",
		);
		if (i < 0) return;
		const m: any = event.messages[i];
		if (typeof m.summary !== "string" || m.summary.startsWith(HEAD)) return;
		const messages = event.messages.slice();
		messages[i] = {
			...m,
			summary: `${HEAD}${brief}\n\nSUMMARY OF YOUR WORK SO FAR:\n\n${m.summary}`,
		};
		return { messages };
	});
}
