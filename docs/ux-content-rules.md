# UI content rules

The rules for every word the app's own UI shows: labels, buttons, messages, empty states and dialogs. They are condensed from the company's UX Content Style Guide (v2.4, `gtm_catalog/sources/Vonage UX Content Style Guide.pdf`, git-ignored; page numbers below are PDF pages). The guide wins where this summary is unclear.

These rules are for the **app's interface only**. Generated GTM assets follow the catalog's brand voice (`gtm_catalog/brand/voice.md`), not this file.

When rules conflict, the guide's order is: accessibility, then clarity, then consistency, then brevity (p6).

## Voice
- Clear, helpful and plain. Professional but not stiff. Use active voice ("We'll send you an email", not "An email will be sent"). Put the important words first. Cut filler: "to", not "in order to".
- Never use "please", "sorry", "Oops", "Success!", "successfully", emojis or exclamation marks (p25, p129, p148).
- Errors are reassuring and never blame the user. Confirmations are neutral. Success messages are brief and factual.

## Capitalization and punctuation
- **Sentence case everywhere**: page titles, headings, tabs, menu items, buttons, labels, badges, toasts and dialog titles. Only the first word and proper nouns get a capital (p7). Product and catalog names keep their own casing.
- No full stop after a single sentence in a label, tooltip, toast, chip or inline error. When a message has two sentences, both get one: "Could not save note. Try again." (p28).
- No colon after a field label. Mark a required field with an asterisk and no space: `Name*`.
- Oxford comma. No `&` (write "and"). Ellipsis (`...`) only for "in progress" or "opens another step" ("Uploading file...", "Save as...").
- Write "for example" and "and so on", not "e.g.", "i.e." or "etc.".
- Write "not available", "not valid", "not supported", "not allowed" in sentences. The one-word forms ("Unsupported") are fine in chips and tables (p17-18).

## Numbers, dates and times
- Numerals always ("3 files", not "three files"). Commas from 1,000. Ranges with an en dash: "3–65 characters".
- Dates are day month year with no comma before the year: "12 Feb 2026". Times use the 24-hour clock: "14:30". Together: "12 Feb 2026, 14:30" (`formatDateTime` in `frontend/src/lib/time.ts`).
- Relative times: "Updated just now", "10m ago", "12h ago", "3d ago".
- Counts against a limit as `x/y` with no spaces: "2/7 drafts ready".
- Write "Last updated", never "Modified".

## Buttons and links
- An action is a verb or verb + object, two words where possible: "Create solution", "Add note", "Upload document", "Generate drafts". A persistent area is a noun ("Main menu").
- Never use device verbs (click, tap, press) in a button or link. Say "select" or "open" in text.
- While an action runs, the button says what it is doing: "Uploading file...", "Generating drafts...".
- Word choices (p83-101):

| Use | Not | When |
|---|---|---|
| Log in, Log out | Sign in, Login, Sign out | Buttons and text. "login" is only a noun or adjective ("login options") |
| Create | New | Bringing a new item into existence |
| Add / Remove | | Putting an existing item into a container, or taking it out (a note or document on a solution, a member of a launch) |
| Delete | | Erasing for good. Pair it with Create, never with Add |
| Copy | | Clipboard only. An in-place copy is "Duplicate" (never "Clone") |
| Close | OK | Leaving an information dialog |
| Cancel | | Only to cancel the dialog's action, next to that action |
| I understand | Got it | An explicit acknowledgement |
| Submit | | Only a hand-off to a person or another system, never "save" |
| Show more, Show all | View more, View all | |
| Retry, Reload | | Retry repeats a failed action ("Retry upload"). Reload re-reads a section or record |
| Download PDF, Download .md | | Name the format |

- Link text says where it goes or what it does ("Open the catalog"), never "click here", "here" or "read more". Underline links in running text.
- An icon-only button has an accessible name that describes the action ("Remove document", "More actions for this solution"), not the shape.

## Messages
- **Errors** follow problem, then reason if it helps, then fix (p26-28):
  - Use "Could not [action] [item]", never "Failed": "Could not upload file. The file is larger than the upload limit. Upload a smaller file."
  - Default ending: "Try again. If the problem continues, contact your administrator."
  - Field errors: "[Field] is required", "[Field] is too long. Use 200 characters or fewer."
  - No error codes, no stack traces, no "invalid input". Show a server message only when it is written for people.
- **Success** is "[Object] [past-tense verb]": "Note added", "Document removed", "Tier set to T2". Never "saved successfully".
- **Progress and information** use the present: "Generating drafts...", "This may take a few minutes".
- **Warnings** are calm: condition, then impact or action. No "Warning!" or "Heads up".
- A blocking issue may start "Action required:" followed by verb + object.

## Empty states
- Say what will appear, how to add it, and offer the action (p61-67). Never leave a dead end: "No solutions yet" / "Create a solution or import one from an Aha! export to start." / [Create solution].
- No-permission states are respectful and say who to contact.

## Confirmation dialogs
- Only for destructive or permanent actions, or for losing unsaved work (p68-74).
- The title is a specific question: "Remove document?". Never "Are you sure?".
- The body says what happens: "Its facts leave the solution's context. Drafts already written keep their citations."
- The buttons are `Cancel` and the verb + object from the title ("Remove document"). Never Yes/No or OK/Cancel.

## Forms
- Every field has a visible label. A placeholder is only an example, never the label.
- Helper text is static, 1–2 lines, below the label and tied to the input with `aria-describedby`.
- Checkbox and switch labels are verb phrases ("Include column"). State pairs: On/Off, Yes/No.
- A selection list's heading is "Select a [noun]" ("Select a tier"), never "choose", "pick" or "find".
- An empty value in a table is "(None)". An empty description is "Description not provided".

## Accessibility in the words
- Never use colour alone for a status. Pair it with text, and an icon where it helps (p131, p150).
- No directional words ("above", "on the right"). Name the visible label instead.
- Alt text is under 125 characters and about meaning. A decorative image (a brand pictogram next to a heading, the logo next to the product name) gets `alt=""`.

## Page and section names (p109-111)
- Name a page by what the user does there: Overview, Details, Activity, Settings. Avoid "General" and "Advanced".
- This app's main areas: Home (the launches dashboard), Solutions, Catalog, Activity. Inside a launch: Board, Solutions, Imports, Team, Activity. The Aha! import is a five-step dialog: Import from Aha!, Match launches, Review solutions, Ready to import, What this import changed. Inside a solution: Context, Plan, Drafts.
- A **launch** is the team's container of solutions; call it "launch" everywhere, never "release" or "project". Launch actions are "Create launch", "Rename launch", "Archive launch", "Add member", "Remove member" and "Move to launch". A name warning is the API's own sentence, shown with an icon and the words "Naming warning".
- **Review** (the Review section of a draft): the buttons are "Approve draft", "Request changes" and "Reopen approval", and each dialog's title is the question ("Request changes to Battlecard?", "Reopen approval of Battlecard?") with a required "Comment" field. A button that is working says "Approving...", "Requesting changes..." or "Reopening approval...". The result line is "Draft approved", "Changes requested" or "Approval reopened". The three states are "Ready for review", "Approved" and "Changes requested"; a draft nobody has approved says "Draft, not approved" (never "pending" or "unreviewed"). When a person can't decide, say who can: "Only Product marketing or Product can approve this asset." (role labels from the API, "A or B", never a role key). Filters and counts say "Ready for my review: 3" and "Waiting for your review: 3". The review history shows "12 Feb 2026, 14:30" (one asset can have several decisions in a day); the banner shows only the day, "12 Feb 2026".
