# Design: an Assistant that answers harder questions and never misleads

_Date: 2026-12-29. Labels: [Decided] = agreed in chat, [My call] = a builder decision made without asking._

## Intent

A new user types a normal question and gets the right answer, or is told what was not understood and offered questions that work. In a trial of 40 realistic questions, 18 were refused and most of the others answered a different question with no warning ("excluding Quebec" showed only Quebec).

## Goals

1. **Suggestions instead of an error** [Decided]: 3 to 5 clickable questions, chosen by the words that were typed. Every one of them must run.
2. **Nothing dropped silently:** words not used are listed above the answer. If dropping one would change the meaning (excluding, over, a date it can't read), no answer is given, only suggestions.
3. **Harder forms on company data:** months, quarters and date ranges; excluding; over and under; two breakdowns; A against B; best and worst week; share of sales on promotion; close misspellings of names.
4. **Answers from what the app already works out:** promotion profit and trade spend, forecast, alerts, distribution gaps, out-of-stocks, stores, brand switching, us against the market, our price against competitors.
5. One plain sentence above the table, and a link to the page the numbers come from.

## Non-goals

- No AI model [Decided: free and built-in]. The existing optional switch stays as it is.
- No company profit: the data has none. "Profit" means what promotions earned after trade spend, and the answer says so.
- "Why" questions show what moved most, not a cause.
- Loaded files get goal 1 only; they already list unused words. [My call]

## Anti-goals

- A confident answer to a question that was not asked.
- A number that differs from the page it links to.

## Constraints

- Questions and the context the browser sends are untrusted: names are checked against the data, and every query passes the existing guard and limits.
- Page answers call the functions the pages call; no figure is worked out twice.
- Existing follow-ups, the SQL box and the MCP `ask` tool keep working.
- No new dependency; close spellings use the standard library's `difflib`.

## Approaches

- **A. Extend the built-in rules and route to the app's own functions.** Free, private, repeatable, works on the live site. Very unusual wording still gets suggestions. **Picked.**
- **B. Claude writes the query.** Looser wording, but a paid key, questions leave the app, answers vary, and guests would spend the owner's money. It would still need A's routing for promotions, forecasts and alerts.
- **C. Suggestions only.** Smallest, but leaves the wrong answers in place.

## Testing

- The 40 questions become a test: each has an expected reading, or is expected to offer suggestions.
- Page answers are compared with the page's own function.
- Every suggestion the Assistant can offer is run.
- Browser tests: a question it can't answer shows suggestions, and clicking one answers it.

## Left to the builder

Names of functions, the wording of sentences, and which columns each answer shows.
