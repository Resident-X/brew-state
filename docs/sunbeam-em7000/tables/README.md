# The machine's tables

The figures of this machine's record that a document states more than once are held here, one row each, and the documents substitute them rather than restating them. This folder is read by the component document generator (`firmware/tools/generate_component_docs.py`) along with the templates under `../templates/`. All you need is this repository, the task runner and Python with PyYAML.

A table is one YAML file in this folder, one file for each kind of fact: facts with different columns are different kinds and get different tables.

| Table | Head | One row for | Rendered into |
|---|---|---|---|
| `channels.yaml` | the channel's name, status, direction, signal, count and the other enumeration columns | each channel the controller must serve: the enumerated ones, the ones allocated a header and pins, and the ones not enumerated | the four channel tables of `../controller-io.md`; the counts of `../controller-io-bom.csv` and `../control-board-electrical-requirements.csv` |
| `channel-figures.yaml` | `channel` (reference), `cell` (text), `figure`, `count`, `token` | each figure, part name or count a channel's cell states that another document restates | the cell of the channel that states it, and every document that restates it |
| `confirmation-channels.yaml` | `output` and `observation` (references), `channel kind`, `effect`, `ambiguity`, `time` (reference to a computed figure), `time in words`, `worst corner` (text) | each output that acts on the process and each channel it has, or the one effect-only row of an output with none | the section *What confirms each output* of `../controller-io.md` |
| `dated-records.yaml` | `file`, `kind`, `date`, `trail`, `tool` (text) | each note the restatement rule does not read as a file: the register of dated records (below) | nothing |
| `computed.yaml` | `figure` (computed) | each figure that is arithmetic over rows and is stated once rather than per row (below, Computed figures) | every document that substitutes it |
| `configuration.yaml` | `quantity` (text), `value` (figure), `count` (count) | each value the record declares for the design to work to; so far only those a computed figure needs: a supply figure, the logic rail and its tolerance, the controller's input limit, the control step and the steam band read from the firmware, the serial exchange assumed, the probe resistances | where a document states the value, and the computed figures over it |
| `parts.yaml` | `part`, `role`, `board`, `extract`, `description`, `class` (text), `stock` (count), `price` (figure), `read` (text) | each part the record's documents name; so far only the controller's two packages, each with a reading of its own, which a computed figure prices | the design constraints record's controller rows and the specification's package choice |
| `devices.yaml` | `name`, `role`, `safety` (text) | each device the machine has fitted; so far only the one a computed figure needs a demand of | nothing yet |
| `device-demands.yaml` | `device` (reference), `demand` (text), `figure` | each demand a fitted device places on whatever drives or reads it; so far only the coil resistance a computed figure needs | where a document states the demand, and the computed figures over it |

The configuration, parts, devices and device-demand tables were started by the computed figures, holding only the rows those figures needed as operands; the later increments that move the configuration, the devices and the parts extend them rather than create them.

### The figures table

`channel-figures.yaml` has one row for each figure, count or part designator that a channel's cell states and another document restates. Its `channel` column is a reference to the channel row (`channels:ROW`) and its `cell` column names the column of that row that states the figure (`signal`, `accuracy`, `standing` and so on). The figure itself is held in its `figure` column (a number with a unit), its `count` column (a whole number) or its `token` column (a part or designator such as `EM70025`, for a device increment to re-home later through a reference column), the other two written `none`.

The channel row's named cell must substitute the figure: write `{{row|channel-figures|ROW|figure}}` (or `count`, or `token`) in that cell where it states the figure. A figure row whose channel cell does not do so, because it holds the figure typed, substitutes another row, or substitutes it in a different cell, is refused as `figure-orphan`, naming the table, the row and the column `cell`. Fix it by writing the marker in the named cell, correcting `cell`, or deleting the row.

## Adding a figure

1. Choose the table of its kind, or add a new one: a file here with a `columns` head and a `rows` list.
2. Add the row, with its id, every declared column and its provenance (below).
3. Substitute it where a document states it: write `{{row|TABLE|ROW|COLUMN}}` in the template, or in a text cell of a table, in place of the figure, and remove any anchor into a cell that stated it.
4. Regenerate: `task docs:regenerate`.
5. Run the check: `task docs:check` (as JSON: `task docs:check -- --format json`).

Changing a row and regenerating changes every document at every marker that names it. Changing a row without regenerating fails the check, naming the row and each document it reaches. `task docs:reads` lists every path the check depends on, this folder's files among them, so a branch that changes one runs the check.

## The head

```yaml
columns:
  channel: text
  count: count
  rating:
    kind: figure
    none: Not applicable
rows:
  - id: some-row
    ...
```

Each column has one kind, written alone or as a mapping with `kind` and `none`, the text a cell written none renders as (it renders as `none` when the head says nothing). The names `id`, `provenance` and `criteria` belong to the row.

| Kind | A cell holds | Rendered as |
|---|---|---|
| `text` | prose, which may hold any marker of the template language except the quote-from-a-row marker (below) | the text, its markers read in the document that substitutes it |
| `count` | a whole number, written as a YAML integer | the digits |
| `figure` | a number held as text, written with a unit the generator knows (`7.77 A`, `1 111 W`, `123 kΩ`), or a range of two numbers sharing one unit (`0.7–2.7 V`) | exactly as written: trailing zeros, thousands spaces and dashes kept |
| `reference` | a row of another table, written `table:row` | as written |
| `computed` | nothing: the head states the computation, and no row writes the column (in `computed.yaml`, each row's `figure` cell states its own) | the figure worked out, in the record's number style |

A cell that does not apply to its row is written `none`. It is neither a value nor pending.

## Rows and provenance

Every row carries an `id`, unique in its table and kept when the row is edited, every declared column, and exactly one `provenance`. A row may also carry `criteria`, a list of the graph criteria that rely on it, each an active node. A row of the figures table is graded by how its own figure was established, which may differ from the grade of the channel row that states it. A figure cell may instead be a mapping `{value: ..., provenance: ...}`, whose provenance then governs that cell.

A provenance is one of three:

- **A shared evidence grade**, with its basis: `{grade: parts list, basis: where the figure was read, measured or worked from}`. The vocabulary of grades is owned by the shared evidence grades section of `../controller-board-design-constraints.md` (§ Evidence grades), which this folder reads and does not copy: use a name from its table, written as it is there. A grade with no basis is refused. For the grade `inferred`, add `inputs`, the rows it was worked from, each as `table:row`, never the row itself.
- **A decision**: `{decision: DEC-...}`, naming the active decision node that fixes the value. It carries no grade, as the shared section says.
- **Pending**, on a cell that holds no value: `{pending: words, node: SOL-...}`, naming in words and by an active graph node the work that will settle it. The cell has `provenance: {pending: ..., node: ...}` and no `value`; add `bold: true` to keep the bold of the mark. Whatever renders it shows ``pending (WORDS; `NODE-ID`)``, or ``**pending** (WORDS; `NODE-ID`)`` in bold, never a value, unless the row's own provenance is the grade `inferred` or `project assumption` with its basis, which states the value as a stand-in and renders it before the mark. The rules of a pending mark, in a table or in a template, are under § Pending marks below.

## Pending marks

A figure or input that cannot yet be read is marked pending in the one form ``pending (WORDS; `NODE-ID`)``. In a table row's provenance it is written `{pending: WORDS, node: ID}`; in a template or a text cell it is written `{{pending|WORDS|NODE-ID}}`, which renders the same. WORDS says in plain words what is awaited and where it will be read or measured, so that a builder holding only the repository can tell what ends the mark, and it holds no `|`. NODE-ID is the id of an active solution, of an active criterion of a solution, or of an active criterion of a requirement, obligation or journey, whose work will settle it; a task, an epic, a decision, an evidence node or a requirement named whole is refused. The generator reads the graph's node files and the evidence nodes under `specs/evidence/` itself and never asks the requirement engine.

A mark ends when its work lands, and a mark whose work has landed fails the check: the named criterion, or every active criterion of the named solution, has an active evidence node with a passing result that satisfies it, so the figure is derivable. End the mark with the figure and its source, or point it, with the reason, at work that has not landed.

In the controller I/O enumeration, the component specification and the purchase list, wording that states a figure is pending or not established, outside a mark, fails the check; the wording of a marker is set aside, so a mark's own words and a row id are not wording. A figure stands beside a mark only in a table row whose provenance is `inferred` or `project assumption` with its basis: in the same sentence or table cell as a mark, and in any other place, a figure fails, and a figure the mark's own words state is judged by the restatement rules where it stands. An owner's assertion (`not yet confirmed on the machine`) and a procurement input (`not yet chosen or bought`) are not marks.

## Markers a text cell may hold

A text cell is rendered in the context of the document that substitutes it, so each figure it states outside a marker is judged there, as the document's own wording is. It may hold `{{param|...}}`, `{{fw|...}}`, `{{part|...}}`, `{{count|...}}`, `{{device|...}}`, `{{section|...}}`, `{{path|...}}`, `{{external|...}}`, `{{pin|...}}`, `{{authored|...}}`, `{{quote|machine|...}}`, `{{quote|file|...}}` and `{{row|...}}`. It may not hold `{{quote|row|...}}`: write the figure as a row and substitute it. The generator's top-of-file marker reference states each marker.

In a template or a text cell:

- `{{row|TABLE|ROW|COLUMN}}` substitutes one cell as written.
- `{{row|TABLE|ROW|COLUMN|words}}` does the same for a `count` column and renders the whole number as its English number word (`three`), where the record writes the word. `Words` gives it a capital (`Three`) and `WORDS` all capitals (`THREE`). A count above `twenty` is refused as `words-range`, and the field on a column that is not a count as `words-column`, each naming the marker's template line. A fourth field other than `words`, `Words` or `WORDS` is no marker.
- `{{rows|TABLE|SELECT|COLUMNS}}` substitutes the selected rows as Markdown table lines. SELECT is `COLUMN=VALUE` pairs joined by `;`, with `,` between alternative values for one column. COLUMNS are column names joined by `;`, one table cell each, and a `+` inside one joins several columns into one cell, parted by a space and leaving out any that holds `none`.
- `{{count|ROW+ROW}}` substitutes the sum of the channel table's `count` cells of the rows named by id. A term of digits only is a literal and is refused (`count-addend`): hold the addend in a row and add it in a computed figure. `{{count|ROW+ROW|words}}` renders the sum as its number word, `|Words` with a capital, `|WORDS` in all capitals.
- `{{rests-on|TABLE|ROW|COLUMN}}` renders nothing. It marks the sentence it stands in as a judgement resting on that bounded figure (below).

## Computed figures

A figure that is arithmetic over rows is computed, never typed: change a row, regenerate, and every figure worked from it changes with it. A computed figure is a row of `computed.yaml`, worked out once, or a computed column of another table, worked out for each row. The arithmetic is closed: a sum, a product and the larger of its operands, and nothing else.

### Add a computed figure

1. Make sure every figure it is worked from is a row. A constant it needs (two half-cycles to a cycle, the pins of an amplifier) is a row of the table of its kind with its provenance, never a number written into the computation. A figure a firmware parameter declaration or firmware line already holds is not copied: write the row's figure cell as `{param: FILE|NAME, unit: UNIT}` or `{fw: FILE|SYMBOL, unit: UNIT}`, and the figure is read from there.
2. Add a row to `computed.yaml`, its `figure` cell stating the computation:

   ```yaml
   - id: some-total
     figure:
       operation: sum
       operands:
         - cell: some-table:first-row:rating
         - {cell: "some-table:second-row:rating", as: subtract}
         - {sum: "some-table:qty", rows: [first-row, second-row]}
       unit: W
       places: 1
       bounds:
         - at least: zero
   ```

   For a figure worked for each row of a table, declare a computed column in that table's head instead, with the same keys: `current: {kind: computed, operation: product, operands: [{column: volts, through: supply}, {column: resistance, as: divide}], unit: A, places: 2, none: not applicable}`.
3. Substitute it where a document states it: `{{row|computed|some-total|figure}}`, or `{{row|TABLE|ROW|COLUMN}}` for a computed column. A bare whole number takes the words field, `{{row|computed|ROW|figure|words}}`.
4. Run `task docs:regenerate`, then `task docs:check`. `task docs:check -- --report` lists each computed figure with its grade and its inputs.

The keys:

- `operation`: `sum` (each operand added, or subtracted with `as: subtract`), `product` (each multiplied, or divided with `as: divide`) or `larger-of`.
- `operands`, each one of: `cell: TABLE:ROW:COLUMN`, a count, a figure or another computed figure (`computed:ROW:figure`); in a computed column, `column: COLUMN`, a cell of the same row, or with `through: REFERENCE-COLUMN` a cell of the row that reference names; `sum: TABLE:COLUMN` with `rows: [ID, ...]` or `where: {TEXT-COLUMN: VALUE}` (a list of values selects any of them), the column summed over the rows selected; `count: TABLE` with the same selection, the number of rows selected. A cell holding a range names the end it takes, `end: low` or `end: high`.
- `unit`: the result's unit, written as the figures are (`A`, `milli-bar`, `%`, `USD`), two units parted by a slash (`K/Ω`), or `none` for a bare number. It must have the dimension the operation gives its operands: a current over a resistance is no voltage.
- `places`: the decimal places the result is rounded to, half away from zero.
- `bounds` (optional): a list of `at least: X` and `at most: X`, X being `zero` or an operand.

Each operand is converted to its unit's coherent base (milliamperes to amperes, milli-bar to pascals) and used at the value it renders, so a reader working from the rendered figures arrives at the rendered result. A temperature difference is written in kelvin: degrees Celsius is an offset scale and is refused as an operand or a unit.

A cell that does not apply to its row is `none`. A computed column over such a cell, directly or through its reference column, is `none` too: it renders as the head's `none` says, never as zero, and no bound is judged on it. A figure of `computed.yaml`, and a column summed over a selection, refuse a `none` cell: name out the rows it does not apply to by their ids or by a text column.

A computed figure's provenance is computed and never written: `inferred`, naming its inputs; `project assumption` where an input is one; the pending mark of each pending input, rendered in place of a value; and a decision that fixes an input is named among the inputs.

### The record's number style

A computed figure keeps its places, trailing zeros included (`4.80`, not `4.8`). An integer part of five digits or more is grouped in threes by a space (`12 500`); one of four digits or fewer is not grouped (`1004`). A count renders as its digits. This style is the style of rendered figures. Typed document text may predate it and keeps the grouping it was written with; it is brought to the style when its sentence is next edited, and the check does not read it.

### Mark a judgement that rests on a bounded figure

A sentence that judges a figure (a total inside a spend, a current over a rating, a reading inside a limit) keeps its words, and carries `{{rests-on|TABLE|ROW|COLUMN}}` naming the figure it rests on, which renders nothing. Give the figure the bound that guards the judgement: in its computation, or on a row's own figure cell written as `{value: ..., bounds: [...]}`. When the bound stops holding, the check fails (`bound-broken`), naming the figure, the bound and every line whose judgement marker names it, so each judgement is read again. A sentence with the same words and no marker is not named.

### Declare a stepped lookup

A figure read off a step (the price band an area falls in, the shipping step a weight falls in) is no sum, product or larger-of. Declare it on the operand it reads: a row's figure cell written `{value: ..., lookup: TABLE:ROW:COLUMN}`, or a figure of a document declared `{{authored|FIGURE|worked: stepped lookup of TABLE:ROW:COLUMN in ...}}`. The operand carries a bound at each end of the step the result was read for, each naming a row, `at least: {cell: ...}` and `at most: {cell: ...}`; when the operand leaves the step the check fails, naming the lookup.

The check does not judge whether a declared reason is true; inspection does. A stepped lookup must therefore be declared in this form, `worked: stepped lookup of TABLE:ROW:COLUMN`, with the bounds above on that operand. A step declared in any other words (a band, bracket or tier read off a quantity, with no operand named) is a defect that inspection finds and the producer corrects; the check cannot tell it from another working.

### Declare working outside the closed operations

A figure that is not a sum, product or larger-of over named operands (a root, a power that is not repeated multiplication, a margin or a worst case chosen, a judgement) stays authored: `{{authored|FIGURE|worked: WORKING}}`, WORKING naming what the working is. The reasons `derived` and `own-tally` are gone: a figure worked by the closed operations is a computed figure.

## One owner for each figure: the restatement net

A figure a row of a table holds (a `figure` cell, a `count` cell of three or more digits, or a computed figure) is written only by substituting the row. The check refuses it where it is typed, anchored or declared authored: in every template outside its markers, and in every Markdown note of this machine's folder that has no template and is not in the register. Files under `../controller-design/` are kept history and are not notes. The rule reads a note and a template whole: a figure in fenced code, an HTML comment or struck-through text is a match like any other, so a superseded or quoted figure there is declared a coincidence or marked a dated reading. A figure typed in a table cell is refused naming that table, row and column, where the fix is made. "The same figure" means the same number as written and the same unit once spelling and separators are set aside. A figure of a record document that is declared authored with the reason `rail` stays allowed; in a note or a note template a rail spelling a row holds is a match like any other.

Run the check as JSON with `task docs:check -- --format json`. Each failure names its file, line and row (`table`, `row`, `column`). Then take one of these steps.

### Declare a coincidence

Where the number is the same as a row's but the sentence is about another matter, declare it, naming a row that holds the number as `TABLE:ROW` (several, joined with `+`, when a range needs them):

- in a note template: `{{coincidence|7.7 V|channel-figures:some-row}}`;
- in a record document's template, which declares every figure, beside the authored reason and before any `FILE|SENTENCE` pairs the figure already names: `{{authored|7.7 V|datasheet|row|channel-figures:some-row}}`;
- on an anchor: `{{quote|coincidence|channel-figures:some-row|machine|HEADING|FIGURE|SENTENCE}}` (the same prefix before `file` or `row`).

A declaration naming a row that does not hold the number is refused.

### Mark a dated reading

A reading taken at a date, or one a later amendment supersedes, is kept as written and never substituted: `{{dated|2026-01-31|channel-figures:some-row|The passage as written.}}`, or `{{quote|dated|2026-01-31|channel-figures:some-row|...}}` on an anchor. The passage is the last field and may hold `|`; it may not hold a marker: any `{{` in it is refused, so close the reading before a substitution. It needs the date it was read and the row it was read against (several, joined with `+`). Nothing in it changes when the row does, and the report lists it against its row.

### Turn a note into a template

1. Copy the note, from this machine's folder itself, to `../templates/` as `NAME.md.tmpl`; it renders back to `../NAME.md`. A note below a subfolder (this README among them) has no template: write a figure no row holds, or register it.
2. In the template, substitute each match (`{{row|TABLE|ROW|COLUMN}}`, `{{count|ROW+ROW}}`), declare it a coincidence or mark it a dated reading. A note's other figures need no declaration, and a `{{authored|...}}` marker alone does not excuse a match.
3. Run `task docs:regenerate`, then `task docs:check`. From now on edit the template, never the rendered note: a note that differs from what its template renders fails the check, and `task docs:regenerate` rewrites it.

Note templates render before the record documents. An anchor may read a rendered note, such as `{{quote|file|NAME.md|HEADING|FIGURE|SENTENCE}}` or `{{quote|machine|...}}`, but never a record document. The check reads the table grades from the Evidence grades section of `../templates/controller-board-design-constraints.md.tmpl`: write that section as it stands, with no marker.

### Add a note to the register

`dated-records.yaml` is a table like the others, one row for each note, with an `id`, one provenance and the columns `file` (from the machine's folder), `kind`, `date`, `trail` and `tool` (`none` where the row has nothing to say).

- **A dated record** is a note whose whole content is a reading taken at a date or a trail of amendments: `kind: dated record`, with `date` (`"YYYY-MM-DD"`, quoted) or `trail` (where its amendments are).
- **A generated note** is written by another tool, which owns its content: `kind: generated`, with `tool`, the program that writes it.

A registered note is not held to the restatement rule; each match in it is listed by the report. A row worked from a dated record names it in an `inferred` grade's inputs as `{record: dated-records:ROW, section: ..., date: "YYYY-MM-DD"}`, with the section and the reading or amendment date it was taken at. The register does not judge how old a catalogue extract or manufacturer limits record is.

### Read the report

`task docs:check -- --report` (as JSON: `task docs:check -- --report --format json`) lists, for each note template, dated record and generated note, every figure it leaves outside a marker with its line, naming the rows that hold it verbatim; each generated note with its tool; what each note template substitutes; and every dated reading with its date and rows. It writes nothing and finding figures never fails it: it is for a reviewer.

## What the check refuses, and the fix

Each refusal prints the table, the row and the column, in text and in JSON (`task docs:check -- --format json`, with `table`, `row` and `column` in each error). Nothing is written until every source is right.

| Refusal | The fix |
|---|---|
| `table-head` | Give the table a `columns` mapping of kinds, a `rows` list, and no column named `id`, `provenance` or `criteria`. |
| `table-row` | Write each row as a mapping of its columns. |
| `table-row-id` | Give the row an `id` no other row of the table has. |
| `table-column` | Write every declared column, `none` where the row has nothing to say, and no column the head does not declare. |
| `table-cell` | Write the cell as the head's kind says (text as text, a figure as text, never a bare YAML number). |
| `table-count` | Write a whole number, as a YAML integer. |
| `table-figure` | Write one figure with a unit the generator knows, or a range of two numbers sharing one unit; the units are those of the generator's marker reference. |
| `table-reference` | Write `table:row` naming a row that exists. |
| `table-text` | Remove the quote-from-a-row marker from the text cell and substitute a row. |
| `table-cycle` | A cell cannot substitute itself, directly or through another cell. |
| `table-criteria` | Write `criteria` as a list of node ids. |
| `table-node` | Name a node that exists and is active (and a decision, for a decision provenance). |
| `table-provenance` | Give the row exactly one provenance of the three above, and a pending mark only on a cell. |
| `table-grade` | Use a grade the shared evidence grades section holds. |
| `table-basis` | Say where the figure was read, measured or worked from. |
| `table-inputs` | Name the rows an `inferred` grade was worked from, as `table:row`, other than the row itself, or a dated record as `{record: dated-records:ROW, section: ..., date: "YYYY-MM-DD"}`, and give inputs to no other grade. For a dated record: `names no dated record the register holds`, name a row of `dated-records.yaml` of the kind `dated record` (add it, or correct `record`); `names no section of the record`, add `section`; `names no reading or amendment date`, add `date` as `"YYYY-MM-DD"`; `has no key`, remove that key, as only `record`, `section` and `date` are read. |
| `table-pending` | Name the work in words and by an active node, and write no value in a pending cell unless its row is graded `inferred` or `project assumption` with its basis. |
| `pending-unmarked` | Wording in one of the three documents states a figure pending or not established outside a mark: write it as `{{pending|WORDS|NODE-ID}}`, or say what is known without the word. |
| `pending-figure` | A figure stands beside a pending mark: end the mark with the figure, state the figure in another sentence or cell, or hold it in a row graded `inferred` or `project assumption` with its basis. |
| `pending-settled` | The work a mark names has landed: end the mark with its value and source, or point it at work that has not landed. |
| `pending-words-empty` | A pending mark says in no words what is awaited: write what is awaited and where it is read. |
| `pending-node-missing` | A pending mark names no node: write the id of the node whose work will settle it. |
| `pending-node-malformed` | A pending mark's node id is not a node id: write it whole, as the graph does. |
| `pending-node-inactive` | A pending mark's node is not active: name an active node. |
| `pending-node-kind` | A pending mark's node is no solution, solution criterion or requirement, obligation or journey criterion: name one of those. |
| `table-missing` | A marker names a table with no file here: write the file or correct the name. |
| `row-missing` | A marker, or a count term, names a row the table does not have, or a selection that picks none: correct the id. |
| `column-missing` | The marker names a column the table does not declare: correct it. |
| `count-from-prose` | A count was read from a prose cell or by a channel's name: write `{{count|ROW}}` with the row id the message names. |
| `value-absent` | The count cell of the row holds no whole number: write one. |
| `figure-orphan` | A row of the figures table names a channel cell that does not substitute it: write `{{row|channel-figures|ROW|COLUMN}}` where that cell states the figure, correct `cell` or `channel`, or delete the row. |
| `words-range` | The `words` field names a count above `twenty`, which has no number word: write the marker without the field. |
| `words-column` | The `words` field is on a column that is not a count: remove the field. |
| `source-malformed` | The file is not YAML, holds no mapping, or a marker is malformed: correct what the message names. |
| `figure-undeclared` | A figure a text cell states outside a marker stands undeclared in the document: bind it to a source or declare it, or hold it in a row. |
| `source-missing` | A source the document reads is missing: restore the file or folder the message names, or correct the path that cites it. |
| `source-empty` | A source the document reads is empty: write what the message names into it, or correct the path that cites it. |
| `source-unreadable` | A source, or the committed document, cannot be read: fix the file's permissions or the path the message names. |
| `tool-missing` | PyYAML is needed to read a YAML source and is not installed: `pip install pyyaml`. |
| `heading-missing` | A cited heading is absent from the file or occurs more than once: write the heading once, or correct the citation to a heading the file has. |
| `symbol-absent` | A cited firmware symbol is absent from its file: correct the symbol or the path. |
| `path-missing` | A cited path does not exist: correct the path or restore the file. |
| `node-unresolved` | A cited node id resolves to no graph node, or is split across a line break: write the id whole on one line, or correct it. |
| `node-inactive` | A cited node is not active: cite an active node. |
| `device-not-fitted` | A device marker names no device under the declared configuration's fitted-parts heading: write the leading name of a bullet there. |
| `anchor-absent` | An anchored sentence is absent from its source: correct the sentence to one the source holds. |
| `anchor-ambiguous` | An anchored sentence occurs more than once in its source: anchor a sentence the source holds exactly once. |
| `anchor-unbounded` | An anchored sentence is only part of a sentence, bullet text or cell of its source: quote the whole sentence, bullet text or cell. |
| `anchor-figure` | An anchored sentence does not contain the figure: anchor a sentence that holds it. |
| `anchor-unit` | An anchored figure is read in a unit its sentence does not give: write the unit the sentence gives. |
| `coincidence-file` | A coincidence names a file that is no source stating the figure: name a source that states it. |
| `coincidence-absent` | A coincidence's sentence is absent from, or not once in, its file: name a sentence the file holds once. |
| `coincidence-figure` | A coincidence's sentence does not hold the figure: name a sentence that does. |
| `coincidence-unneeded` | A figure declared authored names a coincidence and no source it is held against states it: name none. |
| `figure-stated-by-source` | A figure declared authored is one a source states: anchor it to the source that states it, or, where what that source says is about another matter, name that sentence as a coincidence. |
| `reason-unknown` | An authored marker's reason is none the generator knows: write one of the reasons its message lists. |
| `rail-not-listed` | A figure declared a supply rail is not a listed rail spelling: write one of the spellings its message lists. |
| `pin-differs` | A pinned figure no longer holds in its source: read the source again, correct what the document works out from it, and write the figure it now gives. |
| `name-unresolved` | A name shaped like a declaration name or firmware symbol is none the generator knows: write it through its marker if it is the repository's, or with the external marker if it is not. |
| `unmarked-citation` | A declaration name or symbol stands outside a marker: write it through its marker. |
| `document-unwritable` | A generated document cannot be written: make the file or its folder writable. |
| `restated-figure` | A template or note types a figure a row holds: substitute the row the message names, declare it a coincidence or mark it a dated reading; in a note with no template, make it one, register it, or (below a subfolder) write a figure no row holds. |
| `anchored-figure` | An anchor takes a figure a row holds from a sentence: substitute the row, or put the coincidence or dated prefix the message gives on the anchor. |
| `coincidence-row` | A declared coincidence names a row that does not hold the number: name one that does, or remove the declaration. |
| `dated-date` | A dated reading has no date: write `YYYY-MM-DD` as its second field. |
| `dated-row` | A dated reading names no row that exists: write the row it was read against as `TABLE:ROW`. |
| `dated-marker` | A dated reading's passage holds a marker, which would be written out unexpanded: type what was read, or close the reading before the marker. |
| `grades-marker` | A marker stands in the Evidence grades section of the template the grades are read from: write that section as it stands. |
| `register-file` | A register row names a file the machine's folder does not have: correct `file` or delete the row. |
| `register-kind` | A register row is of neither kind: write `dated record` or `generated`. |
| `register-undated` | A dated record has neither a date nor an amendment trail: give it `date` as `"YYYY-MM-DD"` or `trail`. |
| `register-tool` | A generated note names no tool: name the program that writes it. |
| `computed-operation` | A computed figure states no computation, a key a computation has not, an operation other than `sum`, `product` and `larger-of`, an operand taken in a way its operation has not, or no operands: write one of the three operations with its operands, or declare the figure worked outside the closed operations. |
| `computed-missing` | An operand names a table, row or column there is none of, a selection that picks no row, or a reference column that is none: correct the name, or add the row. |
| `computed-literal` | An operand is a number written into the computation: hold the constant in a row of the table of its kind, with its provenance, and name its cell. |
| `computed-operand` | An operand is of no one form, names a cell that holds no number, or divides by zero: write exactly one of `cell`, `column`, `sum` or `count`, naming a count, a figure or a computed figure. |
| `computed-places` | A computed figure states no places: write `places`, a whole number. |
| `computed-unit` | A computed figure states no unit, or a unit, or an operand's unit, the generator does not convert: write a unit the figures are written in, two parted by a slash, or `none`. |
| `computed-result-unit` | The result's unit has a dimension the operation does not give its operands: state the unit the arithmetic gives, or correct the operands. |
| `computed-mixed` | A sum or larger-of adds operands of different dimensions: name operands of one dimension. |
| `computed-offset` | An operand or the result is on an offset scale, degrees Celsius: hold a temperature difference in kelvin. |
| `computed-currency` | A sum or larger-of adds two currencies: name a row holding the rate between them and multiply by it. |
| `computed-none` | A figure of `computed.yaml`, or a column summed over a selection, names a cell written none: name out the rows it does not apply to by their ids or by a text column. |
| `computed-range` | An operand names a cell holding a range and no end: write `end: low` or `end: high`. |
| `computed-cycle` | A computed figure is worked from itself through the figures it names: name no computed figure that names it back. |
| `computed-bound` | A bound is written as other than `at least:` or `at most:` with `zero` or an operand, or bounds a figure by one of another dimension: correct the bound. |
| `bound-broken` | A bound no longer holds: correct the figure or the bound, and read again each judgement the message names. |
| `rests-on-absent` | A judgement marker names no figure of a table: name the computed figure or the row's figure cell the judgement rests on. |
| `rests-on-unbound` | A judgement marker names a figure that carries no bound: give the figure the bound that guards the judgement. |
| `lookup-unbounded` | A stepped lookup's operand is no figure, or carries no bound naming a row at one end of its step: give it a bound at each end of the step, each naming a row. |
| `count-addend` | A count marker adds a literal: hold the addend in a row and add it in a row of `computed.yaml` or a computed column, or declare the figure worked outside the closed operations (above, Computed figures). |
| `reason-removed` | An authored figure gives the reason `derived` or `own-tally`: make a figure worked by sum, product or larger-of a row of `computed.yaml` or a computed column and substitute it, or declare other working `worked: WORKING` (above, Computed figures). |
| `reason-working` | An authored figure is declared worked outside the closed operations and names no working: write `worked: ` and what the working is. |
| `table-firmware` | A figure cell reading the firmware names neither or both of `param` and `fw`, writes a value beside them, names no file and name parted by a bar, gives no unit the generator knows, or names a declaration, value or line that cannot be read: write `param` or `fw` as the step above on adding a computed figure shows, naming one that exists, and its `unit`. |
