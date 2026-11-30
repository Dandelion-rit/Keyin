/**
 * Keyin / 壳印 —— DSH host half。
 *
 * 移植自 Dandelion-rit 的 Codex 插件 `keyin` v0.1.5（MIT）。Codex 通过
 * `UserPromptSubmit` 钩子把 `<!-- turn -->` 规则作为 additionalContext
 * 塞进每一次用户提交；DSH 没有该钩子，因此改用 DSH 的官方机制：
 * 把同一段规则注册为常驻系统提示段（ctx.systemPrompt.section），
 * 每个模型步骤自动生效，不写入聊天记录、不联网、不保存状态。
 *
 * 规则来源：优先 $DSH_HOME/skills/keyin/SKILL.md（便于用户改），
 * 不存在时回退到本包内置的 skills/keyin/SKILL.md（开箱即用）。
 * 每次组装时重新读取，所以改完技能文件后下一次模型步骤即生效。
 * 两处都没有时本段为空。
 */

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const PACKAGE_DIR = path.dirname(fileURLToPath(import.meta.url));

export const name = "dsh-plugin-keyin";

/** 需要 systemPrompt 服务：规则以系统提示段的形式进入每个模型步骤。 */
export const inject = ["systemPrompt"];

const TURN_START = "<!-- turn -->";
const TURN_END = "<!-- /turn -->";

/** @returns SKILL.md 绝对路径：优先用户技能目录，其次插件包内副本。 */
function skillFile() {
  const home =
    typeof process.env.DSH_HOME === "string" && process.env.DSH_HOME.trim()
      ? process.env.DSH_HOME
      : path.join(os.homedir(), ".dsh");
  const candidates = [
    path.join(home, "skills", "keyin", "SKILL.md"),
    path.join(PACKAGE_DIR, "skills", "keyin", "SKILL.md"),
  ];
  return candidates.find((file) => fs.existsSync(file)) ?? candidates[0];
}

/**
 * 从 SKILL.md 中取出 `<!-- turn -->` 与 `<!-- /turn -->` 之间的每轮规则。
 * @param file - SKILL.md 绝对路径。
 * @returns 去掉首尾空白的规则文本。
 */
function readTurnRules(file) {
  const text = fs.readFileSync(file, "utf8");
  const start = text.indexOf(TURN_START);
  if (start < 0) throw new Error('missing "<!-- turn -->" marker');
  const end = text.indexOf(TURN_END, start + TURN_START.length);
  if (end < 0) throw new Error('missing "<!-- /turn -->" marker');
  return text.slice(start + TURN_START.length, end).trim();
}

/**
 * 注册 Keyin 的常驻规则段。
 * @param ctx - 插件 Cordis 上下文。
 */
export function apply(ctx) {
  const file = skillFile();
  let warned = false;

  ctx.effect(
    () =>
      ctx.systemPrompt.section({
        name: "keyin:turn-rules",
        order: 3000,
        interpolate: false,
        text: () => {
          try {
            const rules = readTurnRules(file);
            return [
              "## Keyin / 壳印（每轮规则，由 dsh-plugin-keyin 注入）",
              "",
              rules,
              "",
              "需要转印或设置小时模式时读取：" + file,
            ].join("\n");
          } catch (error) {
            if (!warned) {
              warned = true;
              ctx.logger.warn(`keyin: cannot load ${file}: ${String(error)}`);
            }
            return "";
          }
        },
      }),
    "keyin: turn rules system-prompt section"
  );
}
