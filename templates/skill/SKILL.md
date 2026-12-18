---
# name: required. At most 64 characters: lowercase letters, digits and single
# hyphens (kebab-case). It must equal the name of the skill's directory.
name: my-skill-name
# description: required. At most 1024 characters. Say what the skill does and
# when an agent uses it.
description: >-
  A clear, detailed description of what this skill does and when an agent
  should activate it. Include specific trigger conditions — keywords, task
  types, or user intent patterns that signal this skill is relevant.
# license: optional. This repository uses MIT for first-party skills.
# license: MIT
# compatibility: optional. The agent tools the skill is written for, space-separated.
# compatibility: claude-code
# allowed-tools: optional. The tools the skill may use without a permission prompt.
# allowed-tools: Read Grep
---

# Skill Title

Brief overview of what this skill enables the agent to do.

## Scope

What's in scope and out of scope for this skill.

## Instructions

Step-by-step procedure the agent should follow:

1. **Step one** — description
2. **Step two** — description
3. **Step three** — description

## Validation

How the agent should verify its output:

- [ ] Check 1
- [ ] Check 2

## Platform execution notes

<!-- Only include this section if the skill has tool-specific behavior. -->
<!-- Keep the core instructions above tool-agnostic. -->

- **Claude Code**: any tool-specific notes
