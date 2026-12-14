---
name: Talent Market Scout
description: Hiring market briefs from live job postings, set as an analyst's market note.
colors:
  ink: "#14213d"
  ink-raised: "#22345b"
  ink-line: "#2f4270"
  rail-text: "#c3cde0"
  rail-muted: "#8d9bb8"
  ground: "#f4f5f7"
  sheet: "#ffffff"
  rule: "#dde2ea"
  rule-soft: "#edf0f4"
  body: "#2a3552"
  muted: "#56637f"
  mark: "#2d5bd7"
  mark-strong: "#2049b8"
  mark-wash: "#e6ecfb"
  favourable: "#0b7451"
  competitive: "#9a5a00"
  hard: "#b2223c"
  wait: "#8a5a00"
  wait-wash: "#fdf4e3"
  wait-line: "#f0d9ad"
typography:
  display:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "36px"
    fontWeight: 600
    lineHeight: 1.1
  headline:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "30px"
    fontWeight: 600
    lineHeight: 1.25
  verdict:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "34px"
    fontWeight: 600
    lineHeight: 1.25
  title:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "22px"
    fontWeight: 600
    lineHeight: 1.25
  lead:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "18px"
    fontWeight: 400
    lineHeight: 1.625
  prose:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "16.5px"
    fontWeight: 400
    lineHeight: 1.625
  body:
    fontFamily: "Figtree, ui-sans-serif, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.5
    fontFeature: "\"tnum\" 1"
  ui:
    fontFamily: "Figtree, ui-sans-serif, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 600
    lineHeight: 1.43
    fontFeature: "\"tnum\" 1"
  label:
    fontFamily: "Figtree, ui-sans-serif, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 600
    lineHeight: 1.4
    fontFeature: "\"tnum\" 1"
  numeral:
    fontFamily: "Figtree, ui-sans-serif, system-ui, sans-serif"
    fontSize: "26px"
    fontWeight: 600
    lineHeight: 1
    fontFeature: "\"tnum\" 1"
  footnote-mark:
    fontFamily: "Figtree, ui-sans-serif, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 600
    lineHeight: 1
    fontFeature: "\"tnum\" 1"
rounded:
  hairline: "1px"
  chip: "2px"
  control: "3px"
  sheet: "4px"
spacing:
  inline: "8px"
  row: "12px"
  block: "20px"
  stack: "24px"
  sheet-x: "28px"
  sheet-top: "28px"
components:
  sheet:
    backgroundColor: "{colors.sheet}"
    rounded: "{rounded.sheet}"
  rail:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.rail-text}"
    width: "17rem"
  button-primary:
    backgroundColor: "{colors.mark}"
    textColor: "{colors.sheet}"
    typography: "{typography.ui}"
    rounded: "{rounded.control}"
    padding: "0 16px"
    height: "40px"
  button-primary-hover:
    backgroundColor: "{colors.mark-strong}"
  button-primary-active:
    backgroundColor: "{colors.ink}"
  button-primary-disabled:
    backgroundColor: "{colors.rule}"
    textColor: "{colors.muted}"
  button-secondary:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    typography: "{typography.ui}"
    rounded: "{rounded.control}"
    padding: "0 16px"
    height: "40px"
  button-secondary-hover:
    backgroundColor: "{colors.ground}"
  button-quiet:
    textColor: "{colors.muted}"
    typography: "{typography.ui}"
    rounded: "{rounded.control}"
    padding: "0 16px"
    height: "40px"
  button-quiet-hover:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.ink}"
  input:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.control}"
    padding: "8px 12px"
  option-toggle:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    typography: "{typography.ui}"
    rounded: "{rounded.control}"
    padding: "0 14px"
    height: "36px"
  option-toggle-pressed:
    backgroundColor: "{colors.mark}"
    textColor: "{colors.sheet}"
  chip:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.ink}"
    rounded: "{rounded.chip}"
    padding: "2px 8px"
  waiting-band:
    backgroundColor: "{colors.wait-wash}"
    textColor: "{colors.wait}"
    typography: "{typography.ui}"
    padding: "12px 28px"
  footnote-mark:
    textColor: "{colors.mark}"
    typography: "{typography.footnote-mark}"
    rounded: "{rounded.chip}"
    padding: "0 2px"
  footnote-mark-hover:
    backgroundColor: "{colors.mark-wash}"
  confidence-segment:
    backgroundColor: "{colors.ink}"
    rounded: "{rounded.hairline}"
    width: "14px"
    height: "7px"
  confidence-segment-empty:
    backgroundColor: "{colors.rule}"
  rail-item-current:
    backgroundColor: "{colors.ink-raised}"
    textColor: "{colors.sheet}"
    rounded: "{rounded.control}"
    padding: "6px 10px"
---

# Design System: Talent Market Scout

## Overview

**Creative North Star: "The Analyst's Market Note"**

The brief is an analyst's market note, not a dashboard. A deep navy rail holds the shell, the run's steps and the brief's contents; the main column holds one white note sheet laid on a cool grey ground, divided into parts by thin rules rather than boxed into cards. Headlines and findings are set in a book serif and read like prose; every control, label and number is set in a plain grotesque with tabular figures, so the instrument and the argument never blur.

Evidence is the decoration. A finding ends in small blue footnote marks; following one scrolls to the cited posting in Sources and washes it blue for a moment. The verdict lives in a single rating box beside the headline, the only place the outlook colours appear. Confidence is drawn as a three-segment meter with its word beside it, so it reads without colour. When the agent pauses for a person, an amber band opens the sheet and the rail's current step turns amber; apart from the Competitive verdict, nothing else uses amber.

The system rejects the white card-grid dashboard with metric tiles, decorative gradients and shadows, and any branding that imitates Joveo or another company.

**Key Characteristics:**
- One white note sheet per screen, parts divided by hairline rules, no cards inside cards.
- Serif for headlines and findings prose; Figtree with tabular numerals for everything operable or countable.
- One blue for footnote marks, links, focus and primary actions.
- Outlook colours confined to the rating box verdict; amber reserved for "waiting for you".
- Flat: no shadows anywhere; depth comes from the navy rail against the grey ground and the white sheet.

## Colors

A cool, ink-led palette: navy shell, grey ground, white paper, one working blue, and three verdict colours held in reserve.

### Primary
- **Footnote Blue** (#2d5bd7): footnote marks, source numbers, links on hover, skill-share bars, the salary median tick, focus outlines, input caret, and the primary button. **Pressed Blue** (#2049b8) is its hover; **Blue Wash** (#e6ecfb) is the footnote hover, the source flash, text selection and option-toggle hover.

### Neutral
- **Rail Navy** (#14213d): the left rail, headline and strong text on the sheet, filled confidence segments, the salary band bar, and the primary button's pressed state.
- **Rail Raised** (#22345b) and **Rail Line** (#2f4270): the current step and hover fill in the rail, and the rail's dividers and outline buttons.
- **Rail Text** (#c3cde0) and **Rail Muted** (#8d9bb8): rail link text and rail group labels or pending steps.
- **Grey Ground** (#f4f5f7): the page behind the sheet, chip fill, and secondary and quiet button hover.
- **Sheet White** (#ffffff): the note sheet, inputs and secondary buttons.
- **Rule** (#dde2ea) and **Soft Rule** (#edf0f4): the sheet border and part dividers, then row dividers and empty meter or bar tracks.
- **Body Ink** (#2a3552) and **Muted Slate** (#56637f): running prose, then labels, bylines, captions and secondary figures.

### Tertiary (verdict and waiting)
- **Favourable Green** (#0b7451), **Competitive Amber** (#9a5a00), **Hard Rose** (#b2223c): the hiring outlook verdict word in the rating box. Hard Rose also carries error alerts (text and a 30% border).
- **Waiting Amber** (#8a5a00) on **Waiting Wash** (#fdf4e3) with **Waiting Line** (#f0d9ad): the band at the top of every pause sheet.

### Named Rules
**The One Blue Rule.** Footnote Blue is the only interactive colour on the sheet: if something is blue it is a footnote, a link, a focus ring or the primary action, and nothing decorative is blue.

**The Verdict Box Rule.** Green, amber and rose appear only as the outlook verdict inside the rating box (rose also marks error alerts); findings, tables and bars stay in ink and blue.

**The Amber Means You Rule.** Outside the Competitive verdict, amber marks one thing: the agent is waiting for a person. It appears as the Waiting Band on pause sheets and as the "Your turn" step in the rail, never as a warning or highlight elsewhere.

## Typography

**Display Font:** Source Serif 4 (Georgia, serif), self-hosted variable 200 to 900. A sober text serif that makes headlines and findings read as written argument.
**Body and UI Font:** Figtree (ui-sans-serif, system-ui, sans-serif), self-hosted variable 300 to 900, with tabular numerals set on `html` so every figure aligns in columns.

### Hierarchy
- **Display** (Source Serif 4 600, 36px, 1.1): the brief headline, role in place. One per brief.
- **Headline** (Source Serif 4 600, 30px, 1.25): the h1 of pause, working and end-state sheets; the request sheet uses 32px.
- **Verdict** (Source Serif 4 600, 34px, 1.25): the outlook word in the rating box, coloured by outlook.
- **Title** (Source Serif 4 600, 22px, 1.25): part headings on the sheet (Findings, Recommendations, Sources). Clarification questions use the same face at 18px.
- **Lead** (Source Serif 4 400, 18px, 1.625, max 66ch): the brief summary under the byline.
- **Prose** (Source Serif 4 400, 16.5px, 1.625, max 72ch): findings and plan strategy; recommendation notes at 15.5px.
- **Body** (Figtree 400, 15px): intro copy, inputs, definition rows; 14px for tables, sources and method text.
- **UI** (Figtree 600, 14px): buttons, field labels, option toggles; rail links at 13.5px.
- **Label** (Figtree 600, 13px, Muted Slate): row terms, finding dimensions, rating box labels, part asides.
- **Numeral** (Figtree 600, 26px, 1): the live counts on the working sheet.
- **Footnote Mark** (Figtree 600, 12px, superscript, Footnote Blue): citation numbers inside serif prose.

**The Two Voices Rule.** Serif speaks the findings; Figtree runs the instrument. A control, label or number set in the serif, or a finding set in Figtree, breaks the note.

## Layout

On large screens (from 1024px) the page is a two-column grid: a 17rem navy rail, sticky at full viewport height, and a main column padded 40px horizontally and 36px vertically, centring content at a 68rem maximum. Below 1024px the rail collapses to a top bar with the product name, the steps and the downloads, and the main column pads 20px (32px from 640px).

Inside the sheet, every part pads 28px horizontally; headings sit 32px from the part's top rule with 12px below. Rows divide by Soft Rule and pad 12 to 16px vertically. Definition rows use a 7.5rem term column (11rem on the plan); findings use a three-column grid (5rem dimension, prose, 8.5rem confidence and count) from 640px. The brief header splits into prose and a 19rem rating box from 1024px. Sources run in two columns from 768px. Sheets in the main column stack 24px apart.

## Elevation & Depth

Flat. No `box-shadow` is used anywhere in the build. Depth is tonal: the navy rail against the grey ground, the white sheet with a 1px Rule border on the grey, and the rating box set in a faint off-white panel beside the headline. Focus is a 2px Footnote Blue outline offset 2px; inputs instead take a Footnote Blue border with a 2px ring at 20% blue.

**The Paper Not Cards Rule.** Structure comes from rules on one sheet, not from lifted cards: a new section is a 1px Rule across the sheet, never a new shadowed box.

## Shapes

Corners are nearly square, read as cut paper: 4px for the sheet and alerts, 3px for buttons, inputs, toggles and rail items, 2px for chips and footnote hover fills, 1px for meter segments and bars. Round forms appear only in the rail's 18px step dots and the spinner. Borders are 1px throughout.

## Components

### Sheet
The one container: a white note on the grey ground (4px radius, 1px Rule border). Its parts are separated by a full-width 1px Rule, with the first part unbordered. Every screen, from request to brief, is one or more sheets.

### Rail
The navy shell: product name in white Figtree 700 at 15px, a 12.5px Rail Muted tagline, then the run title, the step list, the brief's section links and the Markdown and JSON downloads, with an outline New research button (Rail Line border) at the foot. Rail items take Rail Raised on hover and for the current step.

### Run Steps
Seven steps with 18px round markers: done steps show a check on Rail Text fill, the active step a spinner, pending steps a numbered Rail Line outline. A waiting step turns its dot amber and adds a "Your turn" tag.

### Buttons
Square-shouldered and compact (40px min height, 16px side padding, 3px radius, Figtree 600 14px, colour transitions at 150ms).
- **Primary:** Footnote Blue fill, white text; Pressed Blue on hover, Rail Navy when pressed; disabled turns Rule with Muted Slate text.
- **Secondary:** white with a Rule border and ink text; Grey Ground on hover, Soft Rule when pressed.
- **Quiet:** text only in Muted Slate; ink text on Grey Ground on hover. Used for Cancel this research.

### Inputs and Fields
White, 1px Rule border, 3px radius, 8px by 12px padding, Figtree 15px. Hover darkens the border; focus sets a Footnote Blue border with a 2px 20% blue ring. Fields stack a 14px semibold ink label, an optional 13px muted hint on the same line, then the control 6px below.

### Option Toggles
Suggested answers on the clarification sheet: 36px tall, 3px radius, Rule border, Figtree 600 14px. Hover washes blue; pressed fills Footnote Blue with white text and carries `aria-pressed`.

### Chips
Static tags for titles searched and lead skills: Grey Ground fill, ink text at 14px, 2px radius, 2px by 8px padding. Not interactive.

### Waiting Band
The pause signal across the top of every pause sheet: Waiting Wash fill, a Waiting Line bottom border, Waiting Amber 14px semibold text with a stroked pause icon, padded 12px by 28px.

### Rating Box
The verdict beside the brief headline: a 19rem off-white panel separated by a Rule, holding a muted "Hiring outlook" label, the outlook word in the Verdict style and its colour, a one-line reason, then a ruled definition list of confidence, score, salary band and pay disclosure with figures right-aligned.

### Confidence Meter
Three 14px by 7px segments 3px apart (1px radius), filled Rail Navy up to the level and Rule beyond, followed by the level word in 13px Muted Slate. Low fills one, Medium two, High three.

### Footnote Marks and Sources (signature)
Superscript Figtree 12px semibold numbers in Footnote Blue after each finding, comma-separated, collapsing beyond six into "+N more". A mark hovers to Blue Wash and, when followed, scrolls its source to centre and flashes it Blue Wash fading out over 1.6s (ease-out-expo; held static under reduced motion). Sources list the blue number, the posting title with an external-link icon, and the employer in muted text.

### Bars
Data bars are thin and flat: the salary band is an 8px Soft Rule track with a Rail Navy band and a 2px Footnote Blue median tick; skill shares are 6px Soft Rule tracks filled Footnote Blue.

### Icons
Inline SVG strokes at 1.6px (2px for the 12px check), round caps and joins, `currentColor`, 16px or 12px. Never glyphs or an icon font.

## Do's and Don'ts

### Do:
- **Do** put each screen on a white sheet (4px radius, 1px #dde2ea border) and divide its parts with 1px rules.
- **Do** set headlines, part titles and findings in Source Serif 4 600 or 400, and every control, label and figure in Figtree with tabular numerals.
- **Do** attach a Footnote Blue (#2d5bd7) mark to every finding that rests on postings, linking to its numbered source.
- **Do** show confidence as the three-segment meter plus its word, never colour alone.
- **Do** open every pause sheet with the Waiting Band (#fdf4e3 wash, #8a5a00 text).
- **Do** keep "Jobs data by Adzuna" visible wherever postings are listed.

### Don't:
- **Don't** build card grids or metric tiles; the brief is one note, not a dashboard.
- **Don't** use green, amber or rose outside the rating box verdict, except Waiting Amber for pauses and Hard Rose for error alerts.
- **Don't** introduce a second accent colour or make decorative elements blue.
- **Don't** add box shadows, gradients or radii above 4px.
- **Don't** set numbers, labels or buttons in the serif.
- **Don't** imitate Joveo's or any company's branding.
