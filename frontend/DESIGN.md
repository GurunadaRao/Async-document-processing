# V-MAX UI guide

How the website looks and why. Technical design is in `../docs/design.md`; behaviour is in
`../docs/spec.md`. The tokens live in `src/app/globals.css`.

## 1. Direction

V-MAX is a public-service work tool. People file a complaint, or work through a queue of them.

- **Calm first.** Neutral surfaces; colour means something or is not used.
- **One accent.** Orange marks the one thing to do next, and where you are.
- **Words before colour.** Every state is written out; colour only repeats it.
- **Light by default,** dark by choice. The choice is a `theme` cookie, so the server draws it at once.

## 2. What we took from production systems

Read on 2026-12-27. "Not stated" means the page gave no such value.

| Source | What it states | What we use |
|:--|:--|:--|
| [Linear redesign](https://linear.app/now/how-we-redesigned-the-linear-ui) | Limit the accent so the UI stays neutral; themes come from a few variables | one accent; every colour is a token |
| [Vercel Geist colours](https://vercel.com/geist/colors) | Separate background, hover, border and text steps; draw each border once | the surface and line tokens |
| [Atlassian typography](https://atlassian.design/foundations/typography) | Body 14/20 in components; one h1 a page, levels in order | 14px body, one h1 |
| [GOV.UK type scale](https://design-system.service.gov.uk/styles/type-scale/) | Few sizes; use an existing one before adding | five sizes only |
| [GOV.UK colour](https://design-system.service.gov.uk/styles/colour/) | Named colours by job; text and controls meet WCAG 2.2 AA | tokens named by job; AA as the target |
| [Brex](https://www.brex.com) | a marketing page, no design values stated | the orange-on-neutral mood only, by preference |

Spacing and corner radius were not stated on any page read; ours are our own choice.
Shopify Polaris was not read (the page had moved).

Sign-in screen: split layouts are the common pattern in design roundups such as
[LogRocket](https://blog.logrocket.com/ux-design/login-screen-design-examples/) (search summaries, not
audited). The Google button follows
[Google's rules](https://developers.google.com/identity/branding-guidelines) for colours and padding;
its colours are the one exception to "tokens only". The logo is the flat four-colour G drawn inline,
and the text uses the system font, not Google Sans.

## 3. Theme hierarchy

1. **Values** (`:root`, `:root.dark`): the only place a hex colour appears.
2. **Tokens** (`@theme inline`): name a job, such as `surface`, `muted` or `danger`.
3. **Elements** (`@layer base`): plain `h1`, `button`, `input` already look right.
4. **Patterns** (`@layer components`): `.card`, `.cases`, `.badge`, `.btn`.
5. **Components** (`src/components/ui/`): `PageHeader`, `Loading`, `Empty`, `Badge`, `Sidebar`.
6. **Screens** use the above, with utility classes for layout only.

| Token | Light | Dark | Job |
|:--|:--|:--|:--|
| canvas | `#f7f6f3` | `#121110` | page background |
| surface | `#ffffff` | `#1b1a18` | cards, fields, sidebar |
| sunken | `#efede8` | `#262421` | hover, selected, quoted text |
| line / line-strong | `#e4e1da` / `#cbc7bd` | `#2f2d29` / `#47443e` | dividers / control borders |
| ink / muted | `#1c1b19` / `#625e57` | `#f2f0eb` / `#a8a399` | text / secondary text |
| accent / on-accent | `#c2410c` / `#ffffff` | `#fb923c` / `#1c1006` | primary action, links |
| info, success, warning, danger | blue, green, amber, red | lighter shades | state |

### State colours

| Tone | Case | Priority | Document |
|:--|:--|:--|:--|
| info | Open | medium | Being read |
| warning | In progress; at risk | high | |
| accent | Waiting for an answer | | |
| success | Resolved | | Live |
| danger | overdue, escalated | critical | Failed |
| neutral | | low | Waiting to be read, Retired |

## 4. Typography

The system font stack: nothing to download, and the security policy loads nothing from outside.

| Use | Size / line | Weight |
|:--|:--|:--|
| Page title (`h1`) | 24 / 32 | 600 |
| Section title (`h2`) | 16 / 24 | 600 |
| Body, controls | 14 / 24 | 400; 500 on labels and buttons |
| Meta (`small`, badges) | 12 / 16-20 | 400; 500 in badges |
| Dashboard number | 30, tabular figures | 600 |

## 5. Space and shape

Multiples of 4px. Cards: 20px padding, 12px radius. Controls: at least 36px high, 8px radius.
Badges are pills. Borders separate; panels carry only the smallest shadow (`shadow-xs`).

Widths: reading and forms 672px, lists 896px, a case 1152px (two columns from 1024px).

## 6. Components and states

- **Buttons.** Accent: finishes the task (Submit, Resolve, Send answer). Neutral: everything else,
  including priority and reassign (`.quiet`). Red outline: only the confirming step of a removal.
- **Forms.** Label above the field. Errors next to the field, `role="alert"`. A busy button is disabled.
- **Lists.** One panel of rows divided by lines. A case row leads with what was said, then the
  number, place and age; state on the right. The whole row opens the case.
- **Choices.** A few options are shown as `.choice` pills (radios or toggle buttons), not a menu.
- **Progress.** A citizen's case shows three steps: received, in progress, resolved.
- **Every list** has a loading skeleton, an empty message and an error message.
- **Motion.** The sidebar only; the skeleton pulse respects reduced motion.

## 7. Screens

| Screen | Layout |
|:--|:--|
| Sign in, code | split: what the service does, then one sign-in; one column below 1024px |
| Shell | sidebar that opens on hover or focus; a top bar and menu on phones |
| Dashboard | citizen: two start cards, count strip, latest five; staff: count strip, latest five |
| Cases, approvals, escalations | header, status pills, rows |
| New case | three sections: what, where, photo |
| Case | left: reports, triage, actions, documents; right: details and history |
| Documents | upload card; each document with state, text, retire, replace |
| Officer notes, notifications | card list; unread has a dot and heavier text |
| Authenticator, not allowed | narrow, one message and one action |

## 8. Accessibility

Target WCAG 2.2 AA (not audited). Visible 2px accent focus ring; native controls; icon buttons have
names; unread is announced to screen readers; no sideways scrolling at 390px.

## 9. Adding to the UI

1. Use a token, never a hex value or a Tailwind palette colour.
2. Start the screen with `PageHeader`.
3. Give a new state a tone in `ui/badge.tsx`.
4. No inline `style` in server-drawn markup, and no outside fonts or images: the security policy
   blocks them.
