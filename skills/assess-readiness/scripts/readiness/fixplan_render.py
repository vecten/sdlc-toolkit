"""Renders a fix plan as Markdown for a person or an agent to follow."""

from readiness.fixplan import UNASSIGNED_FIXER, FixPlan

MODE_MEANINGS = (
    "automated: the fixer skill makes the change; you review the PR",
    "interactive: the fixer skill asks for decisions, then makes the change",
    "guidance: a person acts (settings, process, product decisions); the skill says what and how",
)


def render_fix_plan(plan: FixPlan) -> str:
    lines = [
        f"# Fix plan: {plan.repository} @ `{plan.commit[:12]}` (Level {int(plan.achieved_level)})",
        "",
        "Run the fixer skills in this order; each one re-assesses its criteria when done.",
        "",
        *(f"- {meaning}" for meaning in MODE_MEANINGS),
    ]
    if plan.notes:
        lines += ["", *(f"> ⚠️ {note}" for note in plan.notes)]
    if plan.to_judge:
        lines += [
            "",
            "## Judge first",
            "",
            "These are unresolved in the report; settle them with assess-readiness judgements",
            "before deciding whether they need a fix: "
            + ", ".join(f"`{criterion_id}`" for criterion_id in plan.to_judge),
        ]
    if not plan.tasks:
        lines += ["", "Nothing to fix: every resolved criterion passes."]
    for index, task in enumerate(plan.tasks, start=1):
        heading = (
            "no fixer skill: follow each criterion's remediation"
            if task.fixer == UNASSIGNED_FIXER
            else f"`{task.fixer}`"
        )
        lines += [
            "",
            f"## {index}. {heading}",
            "",
            "| Criterion | Level | Mode | Score | Failing apps | Also fixed by |",
            "|---|---|---|---|---|---|",
        ]
        lines.extend(
            f"| `{item.criterion.id}` | {int(item.criterion.level)} "
            f"| {item.criterion.fix_mode.value} "
            f"| {item.score:.0%} | {', '.join(f'`{app}`' for app in item.failing_apps) or '-'} "
            f"| {', '.join(item.also_fixed_by) or '-'} |"
            for item in task.items
        )
        if task.fixer == UNASSIGNED_FIXER:
            lines += [
                "",
                *(f"- `{item.criterion.id}`: {item.criterion.remediation}" for item in task.items),
            ]
    return "\n".join(lines) + "\n"
