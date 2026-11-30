'use strict';
// Codex supplies PLUGIN_ROOT. Read only this plugin; never read the chat transcript.
const fs = require('node:fs');
const path = require('node:path');
const event = JSON.parse(fs.readFileSync(0, 'utf8'));
if (event.hook_event_name === 'UserPromptSubmit') {
  const skill = path.join(__dirname, '..', 'skills', 'keyin', 'SKILL.md');
  const rules = fs.readFileSync(skill, 'utf8').split('<!-- turn -->')[1].split('<!-- /turn -->')[0].trim();
  process.stdout.write(JSON.stringify({hookSpecificOutput: {
    hookEventName: 'UserPromptSubmit',
    additionalContext: 'Keyin 每轮入口已触发。\n' + rules + '\n需要转印或设置小时模式时读取：' + skill
  }}));
}
