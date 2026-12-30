# The design of Sidon

Sidon has 1 design. The dashboard, the lock screen, the guide, the workbook and the app icon take every color, size, corner, space and speed from 1 file:
[`src/sidon/assets/design.css`](src/sidon/assets/design.css). No other file names a value of its own. A test stops every change that breaks this rule.

This page says what each value is for, which parts a page can have, and how to change the design. It is for people and for AI assistants.

## The idea

1. **The number comes first.** Each card answers 1 question with 1 large number. The details are below it.
2. **Quiet by default.** Text is black or white. Color has a meaning: green is good, red is not good, orange needs you, purple is Sidon.
3. **Color is never the only sign.** A plus or a minus, a word or an icon says the same thing.
4. **The bank is always there.** Next to a short name, the page shows the text that the bank prints.
5. **The device decides.** Sidon follows the light or dark design, the size of the text, and the wish for less motion or less glass.
6. **Plain words.** Short sentences, no code, and numbers as digits.
7. **The answer first, then the reason.** The Overview has at most 4 short cards. Each one opens the tab that explains it.

## The tabs

| Tab | What it answers |
|---|---|
| Overview | How much do I have, what did I keep, what needs me, and what comes next? It has no number of its own |
| Cash flow | What came in and what went out, the forecast, and what changed most |
| Spending | Where did the money go? A switch shows only the regular bills |
| Net worth | What do I own and owe, why did it change, and when are the loans at zero? |
| Portfolio | What did I put in, and what did it earn? |
| Analysis | All advice, the state of each account, and the check of the 2 systems |

- The bar of a phone has room for 5 tabs. So the Analysis opens from "All advice" on the Overview, and the menu of a computer shows it too.
- "Needs attention" shows 3 points. An open difference between the systems and missing data always come first.
- A card without data does not show. "Needs attention" is always there, because it is the way to the Analysis.
- Large amounts have no cents: `$185,039`. Each amount is rounded alone, so a sum can look wrong by 1. The exact amounts are in single purchases and bills, in the
  readout of a chart, in the Analysis with the check of the 2 systems, and in the workbook.
- An arrow says that an amount went up or down. Its color says if that helps the user.

## Color

Each value has a light and a dark side. Light is also the design for paper.

| Value | Use |
|---|---|
| `--bg`, `--field` | The page, and the soft light on it |
| `--card`, `--glass`, `--lens`, `--bar` | A plain surface, the glass of a card, the part that you chose, and the bar with the tabs |
| `--light`, `--scrim` | The shine under the pointer, and the shade behind the clock of a phone |
| `--text`, `--text2`, `--text3` | The main text, the second text, and small notes |
| `--brand`, `--active` | The logo, and what you can press or what is open now |
| `--fill`, `--gloss`, `--banner`, `--on-fill` | A purple surface: flat, as a button, as a large area, and the text on it |
| `--tint` | A light purple wash for a hint |
| `--good`, `--bad`, `--warn` | Text with a meaning |
| `--good-wash`, `--bad-wash`, `--warn-wash`, `--idea-wash`, `--note-wash` | The same meanings behind a label or an icon |
| `--line`, `--wash`, `--wash2`, `--mark` | A line between rows, a quiet surface, a stronger one, and the zero line of a chart |

Rules:

- Every text has a contrast of at least 4.5 to 1, also at the brightest spot of the glass and on a colored label. This is level AA of WCAG 2.2.
- `--good` and `--bad` say if a change helps the user. More debt is `--bad`, also with a plus.
- When the user hides the amounts, `--good` and `--bad` become plain text. The color would say too much.

## Charts

| Value | Use |
|---|---|
| `--up`, `--down`, `--put` | Income or growth, spending or a fall, and a neutral amount |
| `--c1`, `--c2`, `--c3`, `--c4`, `--c5`, `--c6`, `--c7`, `--c8`, `--c9` | Categories. The largest one has `--c1`, and the order never changes |
| `--c0` | Everything after the ninth category |

Every mark has a contrast of at least 3 to 1 with its card. 2 neighbors in this order stay different for a person who does not see red and green.
A chart always has its numbers next to it as text. 1 chart has 1 scale.

## Type

| Value | Size | Use |
|---|---|---|
| `--t-tiny` | 11 | Tabs, badges, the axis of a chart |
| `--t-small` | 12 | Notes below a row |
| `--t-note` | 13 | Labels, buttons, messages |
| `--t-text` | 15 | Rows and sentences |
| `--t-lead` | 17 | The guide, and buttons on the lock screen |
| `--t-head` | 20 | The sum of a group |
| `--t-title` | 22 | The title of a tab |
| `--t-large` | 28 | The month, and the keys of the lock screen |
| `--t-hero` | 48 | The number of a card. It gets smaller when the number is long |

`--font` is the font of the device, and `--mono` is for code. The weights are 400, 500, 600 and 700. Digits have the same width, so the numbers in a column line up.
On paper, the guide uses `--p-note`, `--p-text`, `--p-head` and `--p-title`.

## Shape and space

| Value | Use |
|---|---|
| `--r-small`, `--r-medium`, `--r-large` | The corners of a small part, a message, and a card |
| `--r-full`, `--r-icon` | A pill or a circle, and the icon of an app |
| `--steps` | The only sizes for padding, margins and gaps: 1, 2, 4, 6, 8, 12, 16, 20, 24, 32, 48 and 60 |
| `--side` | The free space at the side of a phone |

A part that you press is at least 40 high and 40 wide on a phone.

## Depth

| Value | Use |
|---|---|
| `--rim`, `--edge` | The light on the edge of the glass |
| `--well`, `--near`, `--lift`, `--float` | Below the page, a bit above it, a card, and the bar with the tabs |
| `--shine` | A purple button |
| `--blur` | What is behind the glass |
| `--frame`, `--frame-bar`, `--frame-text`, `--wall` | A drawn phone or window in the guide |

## Motion

| Value | Use |
|---|---|
| `--quick` | An answer to a finger |
| `--move` | A part that opens or turns |
| `--glide` | A part that slides |
| `--opening` | The logo on the lock screen |
| `--fluid`, `--rise`, `--swift` | The 3 curves: with a small bounce, soft at the end, and even |

Nothing moves without a reason. If the device asks for less motion, nothing moves.

## Parts

Use a part from this list before you make a new one. The names are the classes in [`dashboard.css`](src/sidon/assets/dashboard.css).

| Part | Classes |
|---|---|
| The page: the logo, the title, the date, round buttons | `.brand`, `.logo`, `.titles`, `.sub`, `.demo`, `.step`, `.off`, `.tick`, `.scrolled`, `.js` |
| The period: month or year, and the row of pills | `.period`, `.mode`, `.months`, `.head`, `.yr`, `.part` |
| The bar with the tabs | `.held`, `.aleph` |
| The grid with cards | `.grid`, `.card`, `.lit`, `.wide`, `.narrow`, `.last`, `.top`, `.split`, `.pie`, `.systems`, `.why` |
| A message. A long one opens, so that the numbers stay near the top | `.note`, `.err`, `.warn`, `.wait`, `.app`, `.found` |
| The rest of a long list, which opens | `.rest` |
| A label | `.chip`, `.lbl`, `.same`, `.timing`, `.missing`, `.error`, `.badge`, `.done`, `.better`, `.worse` |
| The large number | `.lead`, `.big`, `.hero`, `.meter`, `.tiles`, `.tile` |
| A forecast with its range | `.reach`, `.span`, `.aim`, `.real` |
| Rows | `.rows`, `.row`, `.sum`, `.way`, `.num`, `.kept`, `.piece`, `.bar`, `.bd`, `.owe` |
| A category that opens, with its shops | `.cat`, `.items`, `.shop` |
| Why the net worth changed | `.fall` |
| A short card of the Overview. A press anywhere on it opens a tab | `.cover`, `.spark`, `.parts`, `.result`, `.duo`, `.ends`, `.hint` |
| A point that needs attention, the way to all of them, and the way back | `.ask`, `.all`, `.back`, `.side` |
| What changed most, with 1 or 2 columns | `.move`, `.names`, `.one`, `.long` |
| The switch above the spending | `.lens` |
| Advice | `.tip`, `.good`, `.watch`, `.idea`, `.report`, `.accounts` |
| Charts | `.chart`, `.bars`, `.gridline`, `.zero`, `.hit`, `.guide`, `.dot`, `.scrub`, `.legend`, `.donut` |
| Text | `.muted`, `.bad` |
| The passcode and the opening | `.dots`, `.on`, `.pad`, `.text`, `.hold`, `.opens`, `.opening`, `.pale` |
| Hidden amounts | `.secret` |

## The logo

The logo is purple on a light page and white on a dark page or on purple. Do not stretch it, turn it or give it another color. [NOTICE.md](NOTICE.md) says who may use it.

## How to change the design

1. Change the value in `design.css`. All screens follow.
2. If you need a new value, add it to `design.css` in light, and in dark if it is different. Then write in this page what it is for.
3. If you add or remove a class, change the list of parts above.
4. Run `python -m pytest tests/test_design.py`. It checks:
   - No screen names a color, a size of text, a corner, a space or a speed that is not in `design.css`.
   - Every value and every part is used, and this page explains it.
   - Every text and every mark of a chart is easy to see, in light and dark, at the worst spot of the glass.
   - In a real browser, on a phone and on a computer: each element of each tab, of the lock screen and of the guide has these colors, sizes and corners. The test
     also reads the real pixels behind each text.
5. Build the guide and its pictures again: `python tools/build_guide.py`. Look at the pictures in light and in dark.
