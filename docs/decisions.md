[Back to the documentation index](README.md)

# Decisions

Design decisions that depart from the research sketch the skill was
commissioned from are recorded here, with the reason for each one.
The sketch lives outside this repo. This file is the in tree record
that the departures were chosen and not lost.

## 1. The packet is two files

A run writes one packet document and one manifest, and the tiers are
sections of the document. This supersedes the directory of tier files
in the sketch.

The reason is loading. One document arrives in one read, in tier
order, and a reviewer or an agent lane never has to assemble the
record from parts. The manifest stays a single receipt that a script
can check on its own, which is what the packet check does.

## 2. Whole function context instead of a fixed radius

The change tier carries whole enclosing function context and no fixed
line radius or hunk fusion. This supersedes the stated radius in the
sketch.

The reason is fidelity. A fixed radius cuts functions at arbitrary
lines and fusion hides where one hunk ended and the next began.
Whole function context matches what a careful reviewer opens by
hand, and the zero context diff still runs underneath for counting.

## 3. The evaluation corpus is deferred

The corpus of real pull requests from the design sketch, with
findings measured per tier per token, is not built yet.

The reason is order. A corpus measured against an extractor that
could silently drop files would certify the wrong thing. The
extractor and its gate had to be trustworthy first. The corpus
belongs to a later cycle, and this note is its placeholder so the
deferral stays visible.

The deferral condition has now expired, recorded on 2026-10-23.
The extractor hardening it waited for has landed and so has the
promotion to the working branch, and the corpus exists in its
first form as an index at `evals/corpus.md`, mapping each audit
incident to the regression test or fixture that now covers it.
The paired evidence the sketch called for lives at
`evals/RESULTS.md`. A corpus that runs as its own suite can still
follow when a round needs one.

A further note recorded on 2026-10-23 in round 2. The concrete
path from the index to a runnable corpus runs from any index row
to the regression test it names, and that test is part of the
suite the gate runs, so the corpus already runs on every gate
invocation in that form. A separate runnable incident suite that
replays the incidents as skill tasks stays deferred, and its
reason is duplication. Such a suite would rebuild the same
fixture histories the regression tests already build and grade
the extractor a second time, while the skill outcome measurement
belongs to the paired eval layer that now carries a clean task
and published run notes. A future round that needs findings per
tier per token can lift the incidents into tasks then, using the
tests and fixtures the index rows point at.

A further note recorded on 2026-10-23 in round 4. The deferral
above now carries an explicit trigger instead of an open ended
one. The incident rows lift into a runnable suite at the first
of three events. The first event is a provider adaptation build
whose brief needs the corpus rows as runnable skill tasks for its
evidence, because such a build gains a consumer that runs the
suite on purpose. The second event is the
opening of any round whose brief asks for findings measured
per tier per token, because that measurement needs tasks to
run the skill against and the index rows are those tasks in
waiting. The third event is the close of this audit program
under its stopping rule, if neither earlier event has fired
by then, because a deferral that outlives the program that
recorded it would leave the lift to chance. The reason for an
event based trigger rather than a date is that the cost the
round 2 note names is duplication, and duplication is only
worth paying when a consumer exists or when the program ends
and the record must stand on its own.

A further note recorded on 2026-10-23 in round 12. The first
event above is amended through the plan-round10 section 7
routing, and now reads as a provider adaptation build whose
brief needs the corpus rows as runnable skill tasks for its
evidence. The reason is that ruling 1 cancelled the standalone
tool outright, so the event as written could never fire, while
a provider adaptation build that needs incident replay tasks as
its eval evidence is the consumer this program can actually
produce. The second and third events stand unchanged. The
shorthand at evals/corpus.md that names the first event as a
standalone tool decision now defers to this amended wording,
and the corpus file itself is untouched by this round.

## 4. Enforcement ships as a script and as prose

Packet enforcement ships as the packet check script in this repo
plus the workflow steps in the skill text. Hooks belong to the
plugin layer, and plugin packaging is deferred by an earlier
decision.

The reason is reach. A script any agent can run today enforces the
rule in every environment the skill runs in, while a hook would
only exist where a plugin host loads it. When packaging lands, the
hook can call the same script and the rule does not move.

Packaging has now landed, recorded on 2026-10-23. The plugin
manifest and the marketplace listing live under `.claude-plugin/`
and enforcement stays script first, exactly as this decision
promised. No hook ships yet, and when one does it will call the
same packet check script and the rule will not move.

## 5. The smoke fixture stays independent

The smoke script builds its own small fixture history rather than
reusing the fixture the unit tests build.

The reason is diversity. Two independent fixtures mean a defect in
one cannot hide inside the other. The smoke history has the same
shape as the test history, with a module, a caller and a test file,
and the smoke asserts companion and history content, not only a
verified flag.

## 6. Generated files and lockfiles are placeholdered, never dropped

A file the extractor detects as generated or as a lockfile keeps its
place in the change tier as a named placeholder, with its lines and
hunks counted in the manifest and its name and reason in the packet
header.

The reason is the founding rule of the project. Nothing leaves the
packet silently. The reviewer trades the noise of a generated diff
for a receipt that names what was withheld and proves the counts
still cover it.

## 7. Main is the working branch

Recorded on 2026-10-23. Work branches off `main` and pull requests
target `main`, and release tags are cut from `main` by David
alone. The `dev` branch is vestigial and carries history only.

The reason is a ruling by David on 2026-10-22. The branch
ceremony that moved `main` only through promotion pull requests
cost an extra landing for every change and bought no safety the
gate and the reviews do not already give, so the ceremony was
dropped on the same evening the promotion it governed landed.
This decision supersedes the branch flow the repo opened with.

## 8. The eval gate re-derives the task-06 scores and leaves the tasks 01 to 05 distribution to the totals check

Recorded on 2026-10-23. The eval integrity gate derives the
task-06 raw and packet scores from the transcript fences, the
planted grading rule and the rebuilt artefacts, and fails when
the derived scores disagree with the recorded sentences in the
results file and the per pass notes. The gate does not derive
scores for tasks 01 to 05, because their passes survive only as
curated notes and a parser over that prose would manufacture
confidence the record does not carry. A moved score
distribution over tasks 01 to 05 that keeps every total and
every headline true still passes the gate after a checksum
refresh, and that residual stands here in the open as the
deliberate limit of the check rather than as a hidden gap.

The reason is evidence. Task-06 is the one task with verbatim
transcripts beside its summaries, so its scores can be tied leg
by leg to the words the passes actually wrote. The earlier tasks
have no transcript to tie to, and the round 9 red team proved
the gap is real by moving two cells with the totals unchanged.
Recording the limit beats pretending the totals check sees
what it cannot see.

A further note recorded on 2026-10-23 in round 11. The fixture
integrity counterpart to the residual above now lands. The gate
runs a planted defect anchor for each of tasks 01 to 04, probing
the rebuilt head for the effect each planted file describes, and
a clean behavior anchor for task-05, the clean control, pinning
its documented behavior instead of a planted defect. A sources
tamper that drops a defect fails the anchor even after the
documented anchor move and checksum refresh. The score
distribution residual above stands unchanged.

## 9. Build 1, the skill frontmatter control panel

Recorded on 2026-10-23 in round 11. The skill frontmatter gains
the Claude Code extension fields the round 11 external lane
graded from the primary docs, and nothing else. `context: fork`
runs the skill in an isolated subagent, because packet assembly
does git reads and file writes that should not pollute the
review conversation, and `background: false` keeps the run
synchronous so the reviewer waits for the packet instead of
racing it. The skill text accounts for the fork, and a forked run
returns only the packet directory, the manifest's verified flag,
and the base, head, and merge base refs, while the reviewer opens
the packet file itself for the evidence.

Five fields stay unset on purpose, and each omission is a limit
stated here rather than a promise. `disable-model-invocation`
stays at its default false, because setting it true changes the
trigger mechanism the description protocol tests. `paths` stays
unset, because review requests span every file and the primary
docs promise only narrower auto activation, not a smaller skill.
`arguments` stays unset, because the skill takes its inputs from
the invoking message and declaring placeholders without using
them would be a dead control. `model` and `effort` stay unset,
because a model pin names a moving target the retirements keep
moving, and both fields are silently not used when the session
or the organization does not support them.

Two carve outs to the description protocol follow from the field
grading. A future change that sets `disable-model-invocation`
to true, or that sets `paths` to narrow auto activation, counts
as a trigger surface change and reruns the full trigger protocol
with two judge families, because the skill the model can no
longer auto invoke is not the skill the protocol tested. The six
Agent Skills spec fields remain the portability floor, and every
panel field above it is documented as a Claude Code extension.
What other hosts do with an unrecognized frontmatter field has
no primary source on record, so the record treats it as unknown.
Hard fail is documented only on Anthropic's own distribution
paths, meaning the claude.ai upload, the Skills API, and the
packaging path, which the round 11 external lane records.

## 10. Build 3, the packet output style

The plugin ships the review packet as an output style under
`output-styles/packet.md` at the plugin root, declared in both the
plugin manifest and the marketplace entry with `force-for-plugin`
set to true. The style is a second spelling of the packet the
extractor writes, and the boundary of decision 4 does not move.
Format is not enforcement. Every enforcement claim stays on the
deterministic scripts and the skill workflow steps, and the style
carries no instruction beyond the canonical skill text. A host
that ignores the style falls back to the prose packet, which
enforces every guarantee unchanged.

The style shows its derivation in the open. Its derivation
section names `.agents/skills/recognitio/SKILL.md` as its only
source, and the gate pins the guarantee sentences against that
text, checks the style's heading list against the extractor's
headings, and fails any style sentence that is not a sentence
the canonical text carries. The `force-for-plugin` spelling and
its true value are pinned, because the host ignores a
misspelling in silence.

The style's reach is stated as a limit. It reaches the main
conversation and the forked extraction run, because the skill
runs its extraction in a fork and a fork inherits the session
style. It does not reach other subagents, which run their own
system prompt. Enabling the plugin overrides the output style
chosen in the user's own settings, and when another enabled
plugin forces its own style and loads first, that style wins.
The README discloses all of this.

The style path joins the instruction name set. A change to the
style steers the next agent that loads the tree exactly the way
the flagged names do, so the extractor flags it in triage and
in the manifest, and the copy fence scans the plugin directory
by rule.

Recorded on 2026-10-23 in round 17. The plugin agent files
join the same set. A change to a file under the plugin root
`agents/` folder steers the session agent's system prompt,
which is the same steering with higher privilege under the
manifest `settings` key, so the extractor flags it the way
decision 10 flags the style. The rule mirrors the style rule,
root level and Markdown only, because no primary source
covers a deeper `agents/` folder as a plugin surface. The
round 17 red team demonstrated the gap live with a planted
system prompt widening the extractor did not flag, and the
regression test carries that plant.

## 11. Build 4, the headless print mode CI shape

Recorded on 2026-10-23 in round 14. The unattended review shape
runs `claude -p` with `--output-format stream-json`,
`--permission-mode dontAsk`, and `--permission-prompts none`,
with the packet piped in so the run needs no file read
permission, and `--json-schema` carrying the findings schema.
The gate script at `scripts/check_headless.py` reads the
stream's final result message and the run's exit code and fails
the run closed on the first problem it names.

The denial signal is primary sourced. The headless docs page,
in the section on turning off permission prompts in
unattended runs, says denials appear as `permission_denied`
system messages and the final result message lists them in
`permission_denials`. The round 14 external lane read the page
before that text landed and filed R14-EX-01 against the plan's
wording, and the page gained the text the same day, so the
build keeps the signal and cites the page. Denial detection is
the exit code plus the result message parsing, meaning a
nonzero exit fails the run, a non empty `permission_denials`
list fails the run, and a missing `structured_output` field
fails the run, because the docs say a run that ends without
valid structured output carries no such field and an in run
failure prints as the result on stdout, so exit zero is not
proof of a clean run.

The findings must match the schema the doc pins, and every
evidence path a finding cites must stand in the packet
manifest's file list, because a run with missing evidence must
never read green. A pass verdict beside a non empty findings
list fails too, because the two contradict each other. The
check cannot run a live host on the gate box, so its
adversarial pass runs against fixtures, and the doc says so in
the open. Decision 4 still binds the shape. The headless run
is a review consumer of the packet, and no model judgment in
it replaces a script check.

## 12. Build 16, the ZCode plugin build, posture reversed

Recorded on 2026-10-23 in round 16 under the retrospective
correction convention. The round 15 plan proposed this change
and the round 16 fix lane records it. The "plugin on hold"
posture is withdrawn, because the ZCode plugin API is now
fully primary documented. The build ships recognitio as a
ZCode plugin with the manifest at
`.zcode-plugin/plugin.json`, the flat skills layout, and a
custom marketplace through a GitHub repo carrying
`marketplace.json`. The brief respects the format limits, a
1024 character description cap and 100KB body truncation, and
notes that ZCode preloads the Claude Code marketplace and
reads `.claude-plugin/plugin.json` as a fallback. The trust
posture the plan already required stands unchanged. The data
upload controversy means the trust text must be explicit that
the skill is local git only and exfiltrates nothing.

## 13. Build 18, the Trae skill build, condition suspended

Recorded on 2026-10-23 in round 16 under the retrospective
correction convention. The round 15 plan proposed this change
and the round 16 fix lane records it.

Round 32 retraction, recorded on 2026-10-24. The primary
confirmed sentence in the round 15 paragraph below is
retracted, and the lifted condition in the former heading
is withdrawn. The paragraph below stands only as the round
15 historical record. It is superseded for Build 18 purposes
by the round 31 note and the round 32 deferral note below,
and the paths it carries are not to be used as a build
target.

The round 15 research primary confirmed Agent Skills support
in Trae CLI and IDE, so the condition lifts and the build
proceeds as documented. Global skills live at
`~/.traecli/skills`, project skills at `.traecli/skills/`,
IDE skills at `.trae/skills/` and `~/.traecn/skills`, with
`SKILL.md` carrying name and description frontmatter, plus
auto skills from `.agents/skills`.

Round 31 note, recorded on 2026-10-24. The round 30 check
found no primary Trae skill surface in any lane, so the
primary Trae skill surface stays UNVERIFIED at primary
level. The paths above are carried from round 15 and are
not re-proven in round 30. Build 18 proceeds only after
round 32 establishes the surface from Trae primary docs,
and the merger is never cited as evidence of a Trae skill
or plugin surface. No Trae brief, gate script, or manifest
lands in round 31.

Round 32 deferral, recorded on 2026-10-24. The round 32
primary check found no Trae skill or plugin surface. The
trae-agent repo at https://github.com/bytedance/trae-agent
states Releases 0 and Tags 0, and its README names no skill
surface and no plugin surface. Primary docs searches
returned no Trae vendor skill specification. Build 18 is
DEFERRED rather than built, and the deferral is revisited
only after a future primary Trae docs page defines a
targetable surface. No Trae brief, gate script, or manifest
lands in round 32. The opening paragraph above is superseded
for Build 18 purposes by the round 31 note and this
deferral, and the carried paths are not to be used as a
build target. The secondary pages that must never lift the
surface from UNVERIFIED are the skills.sh Trae marketplace
page at https://www.skills.sh/agent/trae, the agentgid
aggregator page at https://agentgid.com/agents/trae/, and
user repos with .trae/skills layouts. A secondary article
about VS Code extension compatibility is about extensions,
not skills, and it must never lift the surface either. The
Trae and TraeWork merger is never cited as evidence of a
Trae skill or plugin surface. The TraeWork shutdown date
of October 23 has passed, so any future Build 18 brief
must recheck each Trae link on unified TRAE primary docs
and must flag any link that still points to a TraeWork
location as retired. The .traecli and .traecn paths in the
opening paragraph are marked as round 15 carries with
UNVERIFIED status, since no source found in round 32 names
them. The .trae/skills and .agents/skills members stay
only as carried, unproven paths.

Conversion note, recorded on 2026-11-29 in round 36. The
programme re-check of 2026-11-16 found TRAE now
officially supports Agent Skills on the open standard in
its primary docs, so the deferral above stands
converted and Build 18 stands an open build decision.
No Trae brief, gate script, or manifest lands with this
note. The carried paths above stay unproven until a
build brief rechecks them on the unified TRAE primary
docs.

## 14. Build 5, the plugin reviewer persona as the main thread

Recorded on 2026-10-23 in round 16. The plugin ships an agent
file at `agents/reviewer.md`, declares it under the `agents`
key of the plugin manifest, and names it as the session
agent under the manifest `settings` key, exploiting the host
`agent` key the round 15 research confirmed on the primary
plugin components page. The persona changes the persona and
not the tool access. The precedence rules are written as
host behavior and the cannot widen statement sits on the
persona side, per the round 16 spec finding. The gate pins
the manifest keys, the agent frontmatter field by field,
and forbids a tool allowlist and a permission mode as
defense in depth, and the sentence discipline reaches the
persona prose. The brief lives at
`docs/reviewer-persona.md`. Decision 4 binds the build like
every other build. The `disable-model-invocation` field
stays at its default false, so scheduled runs through
`/loop` keep working.

## 15. Build 6, dynamic workflows for review fan out

Recorded on 2026-10-23 in round 17. The review fans out one
reviewer per file group with an adversarial second pass,
exploiting the `multiagent_20261001` default the round 15
research confirmed on primary, with subagents and workflows
both enabled by default, and schema validated JSON findings
through `claude -p --json-schema`, which returns structured
output in the `structured_output` field.

The runbook at `workflows/review-fanout.md` orders three
phases. The extractor builds a verified packet and
`scripts/check_packet.py` validates it before any reviewer
spawns. One reviewer per group returns structured output
against the findings schema at
`workflows/findings.schema.json`. The adversarial second
pass re reads every finding, confirms or contests each one
with cited evidence, and raises what the first pass missed
as new findings. Groups may overlap, and findings merge by
the identity of file, line, and rule.

Decision 4 binds the build. The run record validator at
`scripts/check_fanout.py` gates the stamp after the second
pass, and no model judgment replaces it. The validator
proves coverage group by group, proves the merge deduped,
requires an evidenced verdict for every finding, and pins
the concurrency caps at or under the primary numbers, 16
concurrent locally and 64 on managed runs with 1000 agents
started per run. A run may use fewer agents and never more.

Three platform limits are recorded, all read on primary.
The 64 figure carries the platform's own note that the API
does not guarantee the number, so the caps are planning
numbers. A run can create more than one thread for the same
piece of work, so the dedupe rule is the answer to the
double count. A run can end completed even though work on
its threads failed, so the validator proves coverage
instead of trusting the run's end state.

Skill tightness holds. The runbook, the schema, the
validator, and the shipped proof run under
`workflows/proof-run/` live outside the canonical skill
text, and the description protocol is untouched. The proof
run shows overlapping groups, a merged finding, a
contested finding, and a planted defect the first pass
missed and the second pass caught, and the gate validates
it on every run.

## 16. Build 7, the Claude Code mod with in process hooks

Recorded on 2026-10-23 in round 18. The mod gates the
reviewer fan out at spawn time, exploiting the Mods
surface the round 15 research confirmed on primary. The
hooks module at `hooks/register.js`, named by
`hooks/hooks.json`, registers one hook on the
`agent.spawn` event. The hook reads the review packet
manifest named by `RECOGNITIO_PACKET_DIR` and denies the
spawn unless the manifest reads verified, applying the
shipped deterministic rule and never a model judgment.
The registration carries a `.catch` handler returning
the deny shape for `agent.spawn`, so a hook crash fails
closed. The brief at `docs/mod-build7.md` records the
second layer fail open as a stated limit. If the catch
handler itself throws or times out, the host skips the
hook as if it had no handler and the spawn proceeds.

The brief strikes the `onFailure` language as a category
error and the `--mod` flag as withdrawn, and narrows the
`agent.spawn` claim to model choice and deny, which is
what the primary Mods reference documents. Prompt
rewriting by the hook stays unverified. The hook sees
only in session agent spawns. Reviewers the runbook
starts as `claude -p` subprocesses stay gated by
`scripts/check_fanout.py`. When mods are disabled or
unavailable, the mod never loads and the packet scripts
gate unchanged, which is the decision 4 degradation.
The mod leaves `disable-model-invocation` at its default
false with no deny rule, so scheduled `/loop` runs keep
working. The deployment gate is `claude plugin validate
--json` with its `gatingHooks` `hasCatch` flags, and the
host side test story is `claude plugin test` running the
`*.test.ts` files under `hooks/`. Where the CLI is
absent, `scripts/check_mod.py` pins the same contract
deterministically in the repo gate.

Skill tightness holds. The mod, its tests, and the brief
live outside the canonical skill text, and the
description protocol is untouched.

Narrowing note, recorded on 2026-12-26 in round 38. The
contract the repo gate at `scripts/check_mod.py` pins
stands narrowed by the Option B settlement of
2026-11-01, under which the gate certifies the shipped
module and its enumerated structural family and refuses
anything outside it fail closed. The narrowed contract
stands specified in the structural family section of
the brief at `docs/mod-build7.md` and in the docstring
at the head of `scripts/check_mod.py`. The contract
sentence above stands as recorded in round 18, and
this note records the settlement that sentence does
not name.

## 17. Build 8, the Agent Plugins 1.0.0 portable package

Recorded on 2026-10-23 in round 19. The package at
`agent-plugins-package/` carries only the portable core, the
manifest at `agent-plugins-package/plugin.json` and the skills
tree at `agent-plugins-package/skills/`, against the Agent
Plugins Specification v1.0.0 the round 19 spec lane read on
primary.

The manifest schema is closed. Section 5 permits exactly the ten
top level fields `$schema`, `name`, `version`, `description`,
`author`, `homepage`, `repository`, `license`, `keywords` and
`extensions`, with the canonical `$schema` value
`https://agent-plugins.org/schemas/1.0.0/plugin.schema.json`.
The repo native manifest keys `agents`, `settings`,
`outputStyles` and `skills` are unknown top level fields under
that schema, and a conformant client must ignore them without
assigning them semantics, so reusing them would silently drop
the persona, the session agent setting, the forced output style
and the hook wiring. The portable manifest carries none of them
at the top level, and the gate fails any top level field outside
the permitted set. That is the inversion guard the spec lane
named, the portable package that silently drops the native
enforcement, closed before it could land.

The Claude Code native shapes ride as per platform extensions
beside the portable core under the section 8 mechanism. Build 8
uses the repo root representation for the shape files and the
extension manifest data representation to declare them. The
shapes do not move into the package. The agent persona at
`agents/reviewer.md`, the output style at
`output-styles/packet.md`, the mod hooks at `hooks/hooks.json`
and `hooks/register.js`, the headless runbook at
`docs/headless-review.md` with `scripts/check_headless.py`, and
the fan out workflow at `workflows/review-fanout.md` with
`workflows/findings.schema.json` stay where the home platform
install expects them, and the portable manifest declares each
one under the `com.anthropic.claude-code` reverse domain
namespace, with the native install path named at
`.claude-plugin/plugin.json` and
`.claude-plugin/marketplace.json`. The gate resolves every
declared path in the repo. The mod hooks cannot ride in the
portable core at all, because version 1.0 defines exactly two
component types, skills and MCP servers, so the extension
mechanism is the only honest ride for them.

Recognitio ships no MCP servers, so the package omits
`mcp.json`, which section 6 permits. The gate pins the omission,
so a later edit cannot quietly add a server the trust text never
approved.

The package skill at `agent-plugins-package/skills/recognitio/`
is a second spelling of the canonical skill at
`.agents/skills/recognitio/` by construction, because section 6
fixes skill discovery at `skills/` with one immediate child
directory per skill. The canonical is the only spelling that
ever changes, and the gate pins the package copy byte identical
to the canonical on every run, file by file across the whole
skill tree.

The package does not install natively in Claude Code on current
evidence. No primary source puts Claude Code among the
implementing hosts, and the brief at
`docs/agent-plugins-brief.md` states the negative plainly with
the gate pinning the sentence. The brief keeps the two
governances distinct. The Agentic AI Foundation governs the
Agent Skills standard, and the Agent Plugins project is governed
separately under its own Technical Charter. The 70 plus platform
integrations are Agent Skills integrations, not Agent Plugins
implementing hosts.

Decision 4 binds the build. The package is a packaging format
with no execution or enforcement semantics, and enforcement
stays on the shipped scripts and the per platform extension.

Skill tightness holds. The package, its gate script at
`scripts/check_package.py`, and the brief live outside the
canonical skill text, and the description protocol is untouched.

## 18. Build 9, the Codex review rules package

Recorded on 2026-10-24 in round 21. The brief at
`docs/codex-review-brief.md` exploits OpenAI's custom code
review rules surface, the primary codex-plugin-cc Stop gate
with its usage loop warning, and the dedicated cloud
environments reference. The rules section states seven rules,
and every rule carries a derivation note naming the canonical
skill section or gate it restates or the primary OpenAI
citation it reports. A rule with neither is a rival instruction
source and fails the round, which is the second packet guard
the round 20 plan named. The gate at `scripts/check_codex.py`
pins the notes, so a later edit cannot add an underived rule in
silence, and the restraint test runs against the rules
directly, with no invented finding, no claimed schedule, and no
claimed coverage surviving.

The brief rests the Security Cloud surface on the three primary
citations. Scheduled scans through the GitHub Actions page with
the cron plus max cost budget, one time scans, and continuous
commit monitoring with the scan window, threat model scoping,
pause, and resume. It states the no product native calendar
schedule negative plainly. Continuous monitoring covers the
default branch only, and a completed scan and complete coverage
are separate claims, so exit 0 does not mean every file was
reviewed. The two pauses are named separately, the per
repository monitoring pause or enable toggle in Monitoring
settings and the automatic pause when funding is unavailable.
The model pins are dated and scoped to the surface they were
read from. The Actions example defaults to gpt-6-sol at
action-v0.3.0, the workbench recommends gpt-5.6-sol with xhigh
reasoning effort, and CLI 0.161.0 made GPT-6.1 Sol the default
model. The 98 percent rule guided against 58.3 percent baseline
figures are flagged as OpenAI's on OpenAI's tasks. Codex Cloud
Legacy is described as under active restriction with no
retirement date promised, as a watch item for the external lane.
The Guardian auto review keys, the review_model key, and
project_doc_max_bytes at 32768 are primary on the
configuration reference and the sample config, read on
2026-10-24. The brief folds in the openai/codex-security CLI
and SDK material, the bulk scan CSV schema, the exit code
contract, the deep mode knobs, the policy command, and the
ghcr.io image, the PR review artifact layout with the sealed
scan manifest receipt and coverage.json, the threat model draft
and edit loop, and the CI example with the same repo guard.
SECURITY.md is policy context, not executable instructions.
The Codex max diff size stays unfound on primary and is not
load bearing.

Decision 4 binds the build. The rules advise and never
enforce, and enforcement stays on the shipped scripts and the
per platform extension.

Skill tightness holds. The brief, its gate script at
`scripts/check_codex.py`, and its tests live outside the
canonical skill text, and the description protocol is untouched.

## 19. Build 10, the Cursor plugin

Recorded on 2026-10-24 in round 22. The brief at
`docs/cursor-plugin-brief.md` exploits the Cursor Plugin
manifest at `.cursor-plugin/plugin.json` with its packaging
rules, the six component set using the primary term Agents, the
Bugbot rules in `.cursor/BUGBOT.md` with the effort levels, and
the second rule surface at `.cursor/config/bugbot.yaml` with its
precedence order, distributed through the manually reviewed
Cursor Marketplace.

The plugin ships the manifest, the README, the skill as a real
directory copy under `skills/recognitio/`, and one rule file
under `rules/`. It ships no agents, no commands, no MCP servers,
and no hooks. The reviewer persona stays a Claude Code plugin
agent, so the Cursor plugin carries no second persona. The
plugin copy is real files because Cursor skips a symlink that
points to a plugin repository elsewhere on disk, and the gate
verifies the copy is a real directory and byte identical to the
canonical skill. A desktop verification run on 2026-10-25
discharged the real client run this record carried as owed,
and its evidence is recorded in the brief. The duplicate
skill residual is settled at the level of desktop
registration by that run and stays open at the level of
invocation precedence, and the standing guidance is
unchanged. Never ship two separate copies of the same
skill.

The Bugbot surface pins the round 22 findings. Effort level is a
Teams dashboard setting billed from prepaid credit, and no
`bugbot.yaml` field pins it. Smart effort does not read the PR
description, labels, or BUGBOT.md when it chooses a level.
Findings default to neutral, so a gate built on Bugbot must
enable fail on unresolved where available and must never read
neutral as a pass. The shipped `bugbot.yaml` sets
`autofix.mode` to `disabled`, the only documented repo field,
because Autofix is model judgment in place of script
enforcement. Unknown fields fall back silently down the
precedence order, so the gate rejects them. The platform
provided `${CURSOR_PLUGIN_ROOT}` is exempt from the manifest
variables schema checklist item, which covers user set values
only. Marketplace update review latency has no stated SLA and is
carried as an unbounded risk. The prebuilt canvases ride as an
optional mention, not a packaged component.

Decision 4 binds the build. The plugin and the Bugbot rules
advise and never enforce, and enforcement stays on the shipped
scripts.

Skill tightness holds. The brief, its gate script at
`scripts/check_cursor.py`, and its tests live outside the
canonical skill text, and the description protocol is untouched.

A correcting note recorded on 2026-10-25. The limitation
paragraph above replaces the statement this decision
recorded at round 22, which held that this box had no Cursor
client and the real client run was owed. The official Cursor
desktop build 3.27.12 for Linux ran on this box under a
virtual display and loaded the plugin with zero failures
across reload cycles and a full restart, every load before
any sign-in, and the Customize backing records registered
two copies of the skill with no dedupe. Invocation
precedence, marketplace installation, and Bugbot behaviour
on a real pull request stay open, for the reasons the brief
states.

A second correcting note recorded on 2026-10-25. The
statements above that invocation precedence stays open
stand narrowed by the agent CLI precedence run recorded
in the brief on the same date. Live sessions on that
surface settled invocation precedence in the shipped
state and in the duplicate state, and precedence stays
open on the desktop client alone, where no signed-in
session could be landed on this box. Marketplace
installation and Bugbot behaviour on a real pull request
stay open as recorded above.

## 20. Build 11, the CodeRabbit guidelines build

Recorded on 2026-10-24 in round 23. The brief at
`docs/coderabbit-review-brief.md` exploits the Code Guidelines
entry reading `.claude/rules/` with `paths` frontmatter, pairing
the packet with the autonomous fix loop for the review fix
cycle. The guidelines section states five guidelines, and every
guideline carries a derivation note naming the canonical skill
section or the primary CodeRabbit citation it restates or the
binding decision it follows. A guideline with neither is a rival
instruction source and fails the round, which is the second
packet guard the round 20 plan named. The gate at
`scripts/check_coderabbit.py` pins the notes, so a later edit
cannot add an underived guideline in silence, and the restraint
test runs against the guidelines directly, with no invented
finding, no claimed schedule, no deeper analysis reading of
high, and no claimed coverage surviving.

The brief records the rename direction as primary. Fix comments
was Autofix and Autofix was Autopilot, with the old commands
kept as compat aliases. It records the focus toggle table as
the constraint. High trims verbosity and does not deepen
analysis, and the brief must never treat high as deeper review.
The focus axis governs review output verbosity while the
profile axis governs feedback volume and scope, and each
section opens by naming its axis with the two controls never
mixed. The summary fold at high
is pinned explicitly, so no reader counts it as added analysis.
It records the Quiet, Chill, and Assertive profiles as primary,
with the July 2 2026 Quiet launch. It records the pre merge
checks with Error mode merge blocking, the Automatic Approvals
surface, and the approval risk limits as primary. It records
the October 2026 entries as primary. Deep Scan with linked
repositories, the Deep Scan API on all plans, and
`reviews.allow_author_approval`. It records the guideline file
provenance now shown in review summaries, with each file listed
as configured, auto discovered, or an Agent Skill, and
`.claude/rules/` as the fourth guideline source with its
`paths` scoping. The Deep Scan runtime verification sentence is
skipped by choice, and the round 23 fix report records the skip
for a later round.

The round 23 red team proved the joint check plus test
softening gap is not mechanically stoppable in full, so the
gate gains a test vacuity guard at
`scripts/check_test_vacuity.py`. Every test method must carry a
real assertion and touch a fixture, which catches the
demonstrated vacuous body attack shape. The guard does not catch
a subtle tautology that argues about fixture derived values,
and the spec lane diff review stays the guard for that shape.

Decision 4 binds the build. The guidelines advise and never
enforce, and enforcement stays on the shipped scripts.

Skill tightness holds. The brief, its gate script at
`scripts/check_coderabbit.py`, and its tests live outside the
canonical skill text, and the description protocol is untouched.

A note from round 28 on 2026-10-24. No decision 21 exists in this record. The numbering jumps from decision 20 to decision 22. No text in the tree references a decision 21. The gap is a numbering gap, not a deleted decision.

## 22. Build 12, the Antigravity plugin alteration

Recorded on 2026-10-24 in round 24. The brief at
`docs/antigravity-plugin-brief.md` records the Antigravity
plugin format with `plugin.json`, `skills/`, `agents/`,
`rules/`, and `hooks.json` per the primary plugins page read
as text on 2026-10-24, the six hook events with the
`PreToolUse` decision contract per the primary hooks page read
the same day, and a `PreToolUse` hook carrying the `deny`,
`force_ask`, and `auto_approve` decisions as the build's
declared mapping for the review run tool call, because the
primary page names no `agent.spawn` event. The Build 7 mod
hooks are Claude Code only on current evidence.

The brief records the dated sunset evidence as primary. Starting
October 9 2026, no new Gemini Code Assist Standard or Enterprise
subscriptions can be purchased, with existing subscriptions
continuing through their contract terms, license additions and
annual renewals running to January 31 2027, and monthly
renewals running to December 31 2027, and the page names
Antigravity as the forward path for agentic coding assistance.
The sunset page was read live on 2026-10-24, and the page
showed the stamp Last updated 2026-10-20 UTC that day. The
October 9 2026 date is the content date, and the brief never
pins a page stamp, because a stamp is a moving target.

The brief records the v0.65.0 stable pin read from the GitHub
releases page on 2026-10-24, with the docs changelog page at
geminicli.com still rendering v0.64.0 released October 13
2026, so the lag is real and the brief trusts the releases
page over the docs page. The v0.66.0 pre-release is not
stable, so the pin stands, and its SKILL.md frontmatter
parsing hardening is an adjacent watch item with no brief
impact, because the recognitio description carries no colon.

No primary source names a reverse domain namespace for an
Antigravity plugin, so the portable manifest uses
`com.google.antigravity` as a documented placeholder following
the section 8 reverse domain convention, and the brief does not
present it as primary. The Antigravity native shapes live as a
second extensions namespace beside the portable core, never
blended into it, and the gate resolves every declared path
across every namespace and pins the package root tree to
`plugin.json` and the `skills/` tree.

The harness contract is the repo-documented contract. This
lane has no Antigravity product and no live browser, so the
brief claims no product enforcement behavior it cannot run. A
missing or unparseable hook file is a planned degraded state,
never a silent pass, and the gate fails on either. Every
contract statement carries a derivation note naming the
canonical skill section, the primary citation, or the binding
decision it restates.

Decision 4 binds the build. The brief and the hook wiring
document the contract and never enforce it, and enforcement
stays on the shipped scripts.

Skill tightness holds. The brief, its gate script at
`scripts/check_antigravity.py`, its tests, the `.antigravity/`
plugin tree, and the manifest's second namespace live outside
the canonical skill text, and the description protocol is
untouched.

A correction recorded on 2026-10-31. The statement above
that the brief and the hook wiring document the contract
and never enforce it stands as the round 24 record and no
longer states the current position. The shipped hook
wiring now enforces the contract through the shipped
packet gate script at `.antigravity/scripts/packet_gate.py`,
returning the deny and force_ask and auto_approve decisions
the brief states.

## 23. Build 13, the Copilot SDK agent build

Recorded on 2026-10-24 in round 26. The brief at
`docs/copilot-sdk-brief.md` records the Copilot code review
surface as primary, read on 2026-10-24. Head branch
instructions are untrusted input for the review run, and
merge authority lives in base branch CODEOWNERS and
rulesets only, per the July 17 2026 head branch change with
its security note. An approval never fires on a red packet,
including opt in approvals that count toward branch
protection. The review model reports as unknown, so model
pinning stays at capability level and no rule names a
review model. The brief records the effort levels, the
approvals public preview posture, the review cost surface,
the Microsoft Agent Framework integration, the code review
API surface, the settings surface, the improved review
experience, the October 9 2026 weekly releases, the
November 16 2026 retirement wave, the bot authored pull
request surface, and the October 22 2026 usage metrics,
each with the vendor reported or telemetry caveat its
primary source carries. Every rule carries a derivation
note naming the canonical skill section or primary
citation it reports, pinned by the gate at
`scripts/check_copilot.py`, so the scoped guidance cannot
become a rival instruction source. Decision 4 binds this
build like every other build. Skill tightness holds. The
brief, its gate script, and its tests live outside the
canonical skill text, and the description protocol is
untouched.

## 24. Build 14, the Kimi managed plugin

Recorded on 2026-10-24 in round 27. The brief at
`docs/kimi-plugin-brief.md` records the Kimi managed plugin
surface as primary, read on 2026-10-24. The manifest `agents`
field takes one or more `./` paths to agent files, with an
`agents/` directory at the plugin root auto discovered when the
field is omitted. User level, extra, project level, and
`--agent-file` agents all win over the plugin provided agent,
and replacing a built in agent requires an explicit
`override: true` in the frontmatter. Plugin skills are invoked
under their qualified `<pluginId>:<skillName>` name, and the
bare name no longer works. Global hooks such as `PreToolUse`
and `Stop` run in the session's project directory, while each
plugin hook runs with its working directory set to the plugin
root, and the brief keeps the two scopes distinct. Each
`systemPrompt` field is limited to 32 KB, with 64 KB total
across one prompt build. Unsupported runtime fields appear as
diagnostics and are ignored. Print mode CI runs under the
reviewer persona through `kimi -p --agent reviewer`, and the CI
gate waits for the run to settle because print mode stays alive
while background tasks are pending. The four hook events
TurnStarted, UserPromptQueued, TaskStarted, and SessionHeartbeat
are configurable under `[[hooks]]` in `config.toml`, and each
of them is observation only on the Kimi host. A hook script on
any of them runs fire and forget, and its return value does not
affect the main flow. Only PreToolUse, Stop, and
UserPromptSubmit have return values that affect the main flow,
so no check on the four events can stop a turn. The managed
plugin wires each of the four events through an observation
check of its own. A correction recorded on 2026-10-27 in the
300 round program restates the hook posture in this record and
in the brief, because the primary Kimi hooks page read that
day lists the four events as observation only and names only
the three events above as ones whose return values affect the
main flow. Plugins install per
user and apply to all projects, and the reference layout is the
alibaba/open-code-review package with `.kimi-plugin/plugin.json`
beside `.claude-plugin/`. The primary plugins page names exactly
two valid manifest locations, `<plugin_root>/kimi.plugin.json` and
`<plugin_root>/.kimi-plugin/plugin.json`. Every rule
carries a derivation note naming the canonical skill section or
primary citation it reports, pinned by the gate at
`scripts/check_kimi.py`, so the scoped guidance cannot become a
rival instruction source. Decision 4 binds this build like every
other build. Skill tightness holds. The brief, its gate script,
and its tests live outside the canonical skill text, and the
description protocol is untouched.

## 25. Build 14 gate hardening, round 28

Recorded on 2026-10-24 in round 28. The Build 14 gate pins are
semantic pins, not phrase lists. A negative check that names only
the exact planted sentence is defeated by rewording, so every
negative in scripts/check_kimi.py now forbids the claim in any
phrasing, and every pinned claim now carries a negative check, so
an added contradiction fails even while the original pin sentence
stays in place. The derivation check covers every rule shaped
heading and every paragraph after a derivation note, not only
R numbered blocks, and a derivation note must name a specific
primary page path and the claim it supports, not only a host stem
or a decision number. The decision record pins its load bearing
fragments, not only its decision 4 statement. The extractor flags
the Kimi plugin surfaces under a .kimi-plugin directory, agents
and hooks and the plugin manifest, as instruction bearing. The
live hook probe runs pass mode as well as fail mode, so a fixture
that always blocks fails the gate. The collision fixture contents
are pinned, not only their directory names. Decision 4 binds this
build like every other build.

Round 31 note, recorded on 2026-10-24. The any phrasing
wording above is narrowed in this round to the phrasing
families the gate tests, including the replacement
rewordings and the new synonyms the round 31 red team
proved. The gate now forbids the blocking, precedence,
qualified names, workdir, auto discovery, override, and
event claims in those tested families, and every pinned
claim carries a negative check in that tested sense. This
note does not claim the gate forbids a phrasing no test
has yet named.

Residuals burn-down note, recorded on 2026-10-30. The
round 36 battery widened the tested families again and
closed two surface gaps the round named. The blocking
negative now reads the decision 24 record beside the
brief, under the same families, so a blocking sentence
planted in the record fails the same way it fails in the
brief. The families now also cover the synonym verbs
vetoes, rejects, aborts, cancels, refuses, and ends, the
must pass and keeps from conditions, the gatekeeper and
checkpoint nouns, the waits for verdict construction,
the exit code 2 and deny decision returns, and the fail
closed idiom. The live hook probe now requires the event
in the printed form the fixture contract states, sends a
decoy event name in a neighbouring field, and sends a
malformed payload, an empty payload, a non object
payload, a payload with no event field, and one unknown
event beside the four events, each held to exit 0 with no
false event printed. The remainder stands where the
round 34 residual left it. A blocking claim phrased in a
fresh synonym outside the tested families could still
escape, that single synonym paraphrase residual stands
accepted, and the gate states the limit in the brief
beside the posture rather than claiming a meaning check
it does not run. The round 35 must not adopt list binds
the method throughout, and its five items stand as
follows. No embedding similarity threshold stands as a
verdict. No judge verdict gates a result. No model
weights stand in the tree. No word list grows by
automatic expansion without a per family precision
pass. No sampling consistency method judges the text.
The gate also stays inside the standard library and
makes no network calls.

## 26. Build 15 deferral, round 29

Recorded on 2026-10-24 in round 29. Build 15, the Qwen Code
marketplace presence, was scheduled for round 28 and did not
land, and the round 28 fix report recorded no deferral for it,
so the round 29 spec lane filed the silence as a finding. This
decision closes the silence without landing the build. Build 15
lands in round 33, the next build round after Build 17 in round
31 and Build 18 in round 32, with the interactive review high
effort figure of 16 parallel agents, the Agent Plugins v1 native
path with its exact support matrix, exit 4 in the headless CI
gate table, the extension skill prefixed naming rule, and the
shared `.agents/skills` alias, with conversion runtime fidelity
still UNVERIFIED and the conditional publication decision still
with David. No Qwen brief, gate script, or manifest lands in
round 29, and no round 29 claim states otherwise. Decision 4
binds this build like every other build.

Round 31 note, recorded on 2026-10-24. The 16 parallel agents
figure above stands as the deferred pin until round 33
resolves the 12 versus 16 conflict from primary pages. The
primary commands page states 12 and the primary code review
page states up to 16, and the conflict is unresolved in this
round. Exit 4 above is the internal verify refusal, not a
wrapper exit. The wrapper exits are 0, 1, and 3, and exit 4
belongs to the internal verifier gate at the compose floor.
The compose floor variable is
QWEN_REVIEW_DEADLINE_COMPOSE_FLOOR_SECONDS with default 1200
and 0 disabling the gate. No round 31 draft copies the
unqualified exit 4 phrasing as a wrapper exit code.

Round 33 note, recorded on 2026-10-24. The 12 versus 16
conflict is not resolved to a single figure and not
resolved by date. Both primary pages were live on
2026-10-24 and neither shows a revision date. The code
review page supplies the scoped table because the
commands page itself points to it for full
documentation, but that does not resolve the conflict.
The commands page figure of 12 is a conflicting summary
that is not used, and no single figure is ever
presented as the Qwen figure. The scoped figures are
Step 3A up to 16 agents, same repo up to 17 tasks,
16 to 19 in practice with finders, and the local, file,
and cross repo ranges, each labelled by page and by
basis as roster narrative or token efficiency table.
The wrapper exits are 0, 1, and 3, and the internal
verify exit 4 belongs to the internal verifier gate at
the compose floor, with
QWEN_REVIEW_DEADLINE_COMPOSE_FLOOR_SECONDS default
1200 and 0 disabling the gate. The decision 26 main
paragraph is superseded for Build 15 purposes by the
round 31 note and this round 33 note, and no Build 15
sentence copies the main paragraph phrasing without
that qualification. The Agent Plugins v1 matrix, the
Qoder and scoped npm routes, the prefixed naming
asymmetry with its cancellation exception, and the
shared skills alias precedence are recorded in the
Build 15 brief. Conversion file install fidelity holds
for the skill tree only, runtime invocation stays
UNVERIFIED, and the scoped npm route stays untested.
The bundled CLI version line on the primary releases
listing read on 2026-10-24 states 0.26.0, with no tag
shown beside that entry, and no Qwen listing file
ships in this round, and the version stays 1.3.0.
Decision 4
binds this build like every other build.

Round 34 note, recorded on 2026-10-24. The brief R1
table uses Effort table as a third basis label beside
roster narrative and token efficiency table. The round
33 note names only the first two labels, and this note
records the third so a reader checking the table
against the note finds every label named. No figure
changes and no other note text changes.

Round 38 note, recorded on 2026-10-24. The round 37
full bundle conversion attempt qualifies the round 33
fidelity sentence above. Skill file byte fidelity
does not hold for a Qoder install of the current
canonical skill text, because the installed SKILL.md
differs in exactly one line, the rules folder rewrite
at 15231 bytes against 15233, with the extractor
untouched. The converted manifest drops the author
and license fields the input manifest carried, and
the installer mirror of the input manifest loses only
its trailing newline at 355 bytes against 356. File
carriage beyond the skill tree is now tested, and the
full bundle install preserved the side shape files
byte for byte, with no activation of them shown.
Runtime invocation stays UNVERIFIED, and the scoped
npm route stays UNTESTED. The round 33 note text
stands as the historical record it is.

## 27. Build 16, the ZCode plugin build

Recorded on 2026-10-24 in round 29. Recognitio ships on ZCode
as a native plugin with its manifest at
`.zcode-plugin/plugin.json`, distributed through the in client
plugin marketplace with the version bump rule, so no bump means
no update offered. The portable v1 shape loses output styles
and settings on ZCode, and channels, lspServers, outputStyles,
and settings register but do not execute. The format limits are
a 1024 character description cap and a 100KB body truncation.
The trust posture and the trust text requirement stand
unchanged. The brief at `docs/zcode-plugin-brief.md` records
the contract with a derivation note on every rule, and the gate
at `scripts/check_zcode.py` pins the manifest path, the
version bump sentence, the register but not execute sentence,
the format limits, and the trust sentence. Decision 4 binds
this build like every other build.

## 28. Build 17, the Devin playbook and coordinator build

Recorded on 2026-10-24 in round 31. Recognitio gains the Devin
playbook and coordinator build, with the brief at
`docs/devin-playbook-brief.md` and the gate at
`scripts/check_devin.py`. Devin Review runs beside GitHub
Enterprise Server and GitLab and now beside Bitbucket Cloud,
with the automatic webhook install and the personal account
link conditions. Devin Review analytics count a finding as
resolved only when it was fixed in code, by a later push or
by Devin, and dismissed findings and duplicates no longer
count. Each finding carries a Quote in chat button, and a
user whose GitHub account may bypass a repository merge
requirement can merge a blocked pull request directly from
Devin Review after confirming, so a packet workflow that
treats Devin Review as read only must not assume the bypass
path is absent. A pull request reviewed at an earlier commit
offers a one off review of the latest commit without turning
on automatic review. Code scan automations can be created
and updated through the API with a service user API key
where the service user role needs the relevant scan
permission. Code scan findings export as SARIF 2.1.0 in
addition to CSV. Repositories and blueprint endpoints are
part of the stable v3 API, with the v3beta1 paths continuing
to work. Code scan auto scan schedule routes are generally
available in the v3 org and enterprise APIs, kept separate
from the session schedules deprecation dated September 10,
with the devin_schedule Terraform resource deprecated in
favor of devin_automation and no end date published, so the
time sensitive flag stays set. The coordinator surfaces are
structured questions with clickable choices, shared Outpost
runs, plain language schedule display, and Linear triggered
child sessions. Devin Oncall is an adjacent incident surface
only, with Lite mode noted, never a code review result.
Devin Dynamic Workflows are a recorded, resumable script
orchestration option, with the enterprise enablement
condition carried as secondary. Targeted plugin saves name
a specific uploaded plugin, and reinstall keeps version
history as a new revision. Skills sit at
`.agents/skills/skill-name/SKILL.md` with automatic
discovery across connected repositories and user trigger
and model trigger both enabled by default. A Devin Dynamic
Workflows script in a skill is a Devin extension, not a
portable Agent Skills core item, and auto suggested skill
content passes human curation before entering packet
procedure. Each stack layer and the integrated whole are
verified separately. An AI Scan pass is signal and never a
merge gate. Explicit Copilot feature choices are recorded
rather than relying on a default set during the October 22
through October 26 rollout window. The Copilot model policy
API is the governance surface for those choices, generally
available since October 19 2026. The Fusion score claim
carries the chart caveat and the higher Sonnet 5.5 figure
from the same chart, never as a top score claim. The brief
qualifies every Devin Dynamic Workflows mention with Devin,
so the Build 6 Claude Code fan out surface is never
confused with Devin Dynamic Workflows. Decision 4 binds
this build like every other build.

### Round 31 note on the Graphite CLI changelog pin

Recorded on 2026-10-24 in round 31. This note is the home
for the future Graphite material, and no Graphite brief,
gate script, or manifest lands in round 31. The Graphite
CLI changelog newest block is 2026-05-04, with no entry
after it found on primary in the round 30 sweep. The gt
delete flags clarification sits in the 2025-11-14 block,
not at the top of the changelog, so the round 25 pin
naming it as newest is corrected here. The secondary
acquisition context stays watch only on reviewer
independence.

## 29. Build 19, the Codex plugin build

Recorded on 2026-10-27 in the top 20 program. Recognitio
ships on Codex as a plugin whose OpenAI specific settings
ride the portable manifest under the com.openai extension,
with the interface carrying the discovery fields and the
brand icon from the package assets. The repo marketplace at
`.agents/plugins/marketplace.json` offers the package with
its source at `./agent-plugins-package`. The canonical skill
already stands in the `.agents/skills` location Codex scans,
so the build adds no skill copy, and the one Codex specific
file `agents/openai.yaml` rides inside the skill folder with
implicit invocation left on and no tool dependencies. The
extension replaces the `.codex-plugin/plugin.json` overlay
whole on the primary packaging page, so no overlay directory
ships. The Codex CLI on this box registered the marketplace,
listed the plugin, and installed it into a scratch home
cache on 2026-10-27, and invocation in a live session stays
unverified. No universal plugin directory listing exists or
has been submitted. The brief at `docs/codex-plugin-brief.md`
records the contract with a derivation note on every rule,
and the gate at `scripts/check_codex_plugin.py` pins the
extension, the marketplace, the skill folder file, and the
brief. Decision 4 binds this build like every other build.

## 30. The release draft is retired and written just in time

Recorded on 2026-10-27 under the round 54 verdict of the
300 round audit program. The release draft and its
highlights graphic are deleted rather than repaired,
because the draft named a base that later landings had
already replaced and its facts moved faster than its
repair cycle across five rounds of indictment. A fresh
draft will be written just in time when a head is named
for tagging, gated at that head, with the post publish
record updates built into its checklist from the start.
The prepared 17 topics list survives in the changelog
entry that records this retirement, and decision 7
keeps the tag rule standing as the governing process
text in the meantime.

## 31. The marketplace listing carries the mod as its own entry

Recorded on 2026-10-27 in the marketplace polish pass.
The Claude marketplace listing carried one entry from
the round 6 pass on, and the gates pinned the count at
one, because a second entry naming the same skill under
another name is the identity family in its purest form.
The polish pass adds a second entry that names no skill
at all. The recognitio-mod entry installs the Build 7
spawn gate on its own, sourced from the plugin folder at
`plugins/recognitio-mod/`, whose manifest is its whole
definition and whose hooks files are byte identical
copies of the module under `hooks/`, pinned by the mod
gate. The discovery gate now pins the entry set by name,
and the mod entry by its source, in place of the bare
count, which states the property the count guarded,
that no entry may rename the skill plugin or stand in
for it, and only the recognitio entry names components.
Each entry carries the tags of its own manifest keyword
set, so the mod is found under its own terms and never
under the skill terms of a plugin it does not ship. The
recognitio entry source and the strict values of both
entries stand pinned in the submissions gate and the
gate script suite. A setup installs one entry or the
other and never both, because the recognitio plugin
already includes the mod.

## 32. Build 20, the Comate adaptation

Recorded on 2026-10-30 in the Comate build lane. Baidu
Comate 4.0 ships Skills support compatible with the
community Skill protocol on the announcement the parent
seat read in a live browser, and the implementer record
states the skill as a folder holding SKILL.md at two
project paths and one user path. The canonical skill
already stands at `.agents/skills/recognitio/`, one of the
two project paths the record names, so the build adds a
byte identical copy at `.comate/skills/recognitio/` for
the native project path and ships no manifest, package,
or registration artifact, because none is evidenced. The
user scope path at `~/.comate/skills/recognitio/` stands
as placement guidance in the brief, and no listing or
submission pack ships, because no Comate skill
marketplace or submission route is evidenced. The
official Linux client at version 3.11.5 was downloaded
against its published hash, installed into scratch, and
opened on this box on 2026-10-30, and its agent surface
demands a sign in before any task runs.
Invocation inside a live Comate session stays unverified,
and the frontmatter tolerance, bundled script execution,
size limit, and precedence questions stand open in the
brief. Decision 4 binds this build like every other
build. The brief at `docs/comate-brief.md` records the
contract with a derivation note on every rule.

## 33. The wordmark follows the GitHub theme, not the system scheme

Recorded on 2026-10-29 in the wordmark theme fix pass.
The README wordmark stood in a picture element keyed to
the `prefers-color-scheme` media feature, and the WP1
rendered pass proved the pairing correct for a reader
whose GitHub appearance follows their system scheme.
A signed in reader who forces a GitHub theme against
their system scheme broke the pairing, because the
media feature reads the system scheme and never the
GitHub setting. The proven case stood system light with
GitHub forced dark, and the page served the light master
with its dark ink on the near black dark ground. The
wordmark now stands as two plain images, the dark master
carrying the `gh-dark-mode-only` fragment and the light
master carrying the `gh-light-mode-only` fragment. The
GitHub changelog entry of November 24 2021 defines those
fragments as showing an image only to viewers using the
matching GitHub theme, so on the strength of that
definition the choice is keyed to the GitHub setting
itself, forced or not. A picture element cannot
be made to follow the GitHub setting, because README
markup carries no author styling and the media feature
has no input but the system scheme. A single dual safe
mark was weighed and set aside, because no one ink
reaches the brand gate contrast floor of 4.5 to 1
against both grounds, and a plated mark would change
the shipped lockup to solve a selection problem the
fragments solve with each master unchanged from its
shipped form.
The cost of the fragments stands on the record.
Renderers outside GitHub ignore them and would show
both masters stacked, and the current GitHub formatting
documentation names the picture element and no longer
documents the fragments. The fragment behaviour is
taken from the changelog definition and is not yet
rendered verified on the live signed in page in either
forced direction. Until the rendered checks named in
the fix report are run, signed in and forced both ways,
the mechanism rests on that definition alone.
