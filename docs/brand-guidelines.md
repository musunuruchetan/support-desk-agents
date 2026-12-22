# Baton brand guidelines

**Baton** is a support desk where AI agents pass work to each other, and to a person when they should. The name and the logo both show that pass.

**Tagline:** AI support agents that know when to hand over to a person.

## Logo

Two bars at the moment of a relay handover. The blue bar is the agent. The yellow bar is the person.

| File | Use |
|---|---|
| `assets/logo.svg` | The README, the app's sidebar, slides. At least 90 px wide. |
| `assets/logo-dark.svg` | The same, on dark backgrounds. The blue bar is lighter (`#5B94E0`) so it stays visible. |
| `assets/mark.svg` | The browser tab, avatars and other small spaces. At least 16 px wide. |

Keep clear space around the logo equal to the thickness of one bar. Use it on white or Mist. Do not recolor it in any other way, swap the two bars or add effects.

## Color

Color has a job in this product. **Blue always means an agent. Yellow always means a person.** Someone scanning the activity log can see where a human was involved without reading it.

| Name | Hex | Use |
|---|---|---|
| Lane blue | `#1D4F91` | Agents, main buttons, links |
| Baton yellow | `#F2B705` | People. A fill only, never text |
| Ink | `#14202E` | Text |
| Mist | `#F2F5F9` | Sidebar, quiet backgrounds |
| Line | `#D5DDE7` | Borders |
| Pale blue | `#E6EEF8` | Background for agent messages and notices |
| Pale yellow | `#FFF3C9` | Background for steps that involve a person |
| Dark yellow | `#7A5B00` | Text on Pale yellow |

Contrast ratios: Lane blue on white 8.1, Ink on Baton yellow 9.1, Dark yellow on Pale yellow 5.7. All pass WCAG AA for normal text. Baton yellow on white is 1.8, so it must never carry meaning without an icon or words.

Red is only for errors.

## The relay track

The activity log is one line that runs from step to step. It is blue while agents hold the work and turns yellow where it passes to a person, just like the logo. Use it only for work moving between agents and people, not as decoration.

## Type

Headings use **Archivo** SemiBold, a sturdy typeface that looks at home on a race bib. Everything else uses the app's default, Source Sans. Both are free and open.

## Voice

Baton sounds like a calm colleague who tells you where things stand.

| Do | Don't |
|---|---|
| "Paused. A person needs to answer in the Team inbox." | "Oops! We hit a little snag!" |
| "Refund of $32.00 for ORD-1001 is on its way." | "Your request has been processed." |
| Say when an agent is unsure or a reply is scripted | Suggest the AI is a person, or always right |

- Say what happened, then what comes next.
- Name the action on a button: "Approve refund", not "Submit".
- Say "a person" or "the team", not "human in the loop".

## Where it lives

The app's colors and type are set in `.streamlit/config.toml`. Change them there first, then update this page.
