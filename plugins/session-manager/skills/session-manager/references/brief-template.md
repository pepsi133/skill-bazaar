# Brief template

Copy the block, fill each line, and delete a line that does not apply. Write for a reader who knows nothing about the talk before.

```markdown
# Brief: <task in a few words>

From: the session manager, <name>. Date: <date and time>.

## Goal
<What must be true at the end. One goal.>

## The owner's words
"<exact words>" (<card or chat>, <time>)
They cover only: <scope>.

## Sources
- <files, repositories, cards to read first>

## Model
<model>, effort <level>. Reason: <one short reason>.
Choose the model and the effort by the task, also for your subagents and for each session that you start: <the owner's table, or "the smallest model that does the task well">. A model that the owner names wins.

## Steps
1. <step>

## Limits
- Change only: <folders, repositories>.
- Do not: <push, release, touch a device, message other people>.
- Run one heavy job at a time, with a memory limit of <value>.
- At most <number> subagents at the same time.
- If a permission check refuses a step, do not go around it. Report it to me with the exact text that the owner must type.

## Questions
Write each question in your last answer here. I read it there. Do not ask the owner. Give the question, the options and your recommendation. I put it on the board.
For each question or step for the owner, add two lines:
- Place: <one of: the owner's list of places>. It is where the owner must be, not where the device is. Use "anywhere" when only an answer is necessary.
- Time: 5, 15, 30 or 60 minutes of the owner's time, rounded up. 60 means 1 hour or more. Say it when you guess.
If a task needs two places, split it. Continue with the work that does not depend on the answer.

## Report
Write the report as your last answer in this session. I read it here, so a message to me is not necessary. Never type into my terminal.
Report when: <finished, blocked, or a decision is necessary>. Not at each step.
Do not write a shorter answer after the report. A report has: the result, what you tested, what you did not test, and what is open, with place and time for each step of the owner.

## Done when
- <a check that anyone can repeat>
```
