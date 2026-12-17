// Probe plugin for the edit-hook feasibility trials. Copied into a disposable
// project only. It forwards the native completion to the capture helper on
// stdin and waits for it. It never changes the tool input or result.
import { spawnSync } from "node:child_process"

const EDIT_TOOLS = new Set(["edit", "write", "patch", "apply_patch"])

export default {
  id: "ait-edit-hook-probe",
  async setup(ctx) {
    await ctx.tool.hook("execute.after", async (event) => {
      if (!EDIT_TOOLS.has(event.tool)) return
      const [command, ...args] = JSON.parse(process.env.EDIT_HOOK_PROBE_CMD || "[]")
      if (!command) return
      const { tool, input, sessionID, agent, messageID, id, status, result, error } = event
      const payload = { tool, input, sessionID, agent, messageID, id, status, result }
      if (error) payload.error = { name: String(error.name || "Error") }
      payload.cwd = ctx.location?.directory
      spawnSync(command, args, { input: JSON.stringify(payload), stdio: ["pipe", "ignore", "ignore"], timeout: 60000 })
    })
  },
}
