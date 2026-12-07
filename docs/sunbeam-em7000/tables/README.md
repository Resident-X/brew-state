# The machine's tables

The figures of this machine's record that a document states more than once are held here, one row each, and the documents substitute them rather than restating them. This folder is read by the component document generator (`firmware/tools/generate_component_docs.py`) along with the templates under `../templates/`. All you need is this repository, the task runner and Python with PyYAML.

A table is one YAML file in this folder, one file for each kind of fact: facts with different columns are different kinds and get different tables. Today there are two.

| Table | One row for | Rendered into |
|---|---|---|
| `channels.yaml` | each channel the controller must serve: the 24 enumerated, the 3 allocated a header and pins, and the 5 not enumerated | the four channel tables of `../controller-io.md`; the counts of `../controller-io-bom.csv` and `../control-board-electrical-requirements.csv` |
| `channel-figures.yaml` | each figure, part name or count a channel's cell states that another document restates | the cell of the channel that states it, and every document that restates it |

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
| `figure` | a number held as text, written with a unit the generator knows (`4.80 A`, `1 000 W`, `100 kΩ`), or a range of two numbers sharing one unit (`0.4–2.5 V`) | exactly as written: trailing zeros, thousands spaces and dashes kept |
| `reference` | a row of another table, written `table:row` | as written |

A cell that does not apply to its row is written `none`. It is neither a value nor pending.

## Rows and provenance

Every row carries an `id`, unique in its table and kept when the row is edited, every declared column, and exactly one `provenance`. A row may also carry `criteria`, a list of the graph criteria that rely on it, each an active node. A figure cell may instead be a mapping `{value: ..., provenance: ...}`, whose provenance then governs that cell.

A provenance is one of three:

- **A shared evidence grade**, with its basis: `{grade: parts list, basis: where the figure was read, measured or worked from}`. The vocabulary of grades is owned by the shared evidence grades section of `../controller-board-design-constraints.md` (§ Evidence grades), which this folder reads and does not copy: use a name from its table, written as it is there. A grade with no basis is refused. For the grade `inferred`, add `inputs`, the rows it was worked from, each as `table:row`.
- **A decision**: `{decision: DEC-...}`, naming the active decision node that fixes the value. It carries no grade, as the shared section says.
- **Pending**, on a cell that holds no value: `{pending: words, node: SOL-...}`, naming in words and by an active graph node the work that will settle it. The cell has `provenance: {pending: ..., node: ...}` and no `value`; add `bold: true` to keep the bold of the mark. Whatever renders it shows ``pending (WORDS; `NODE-ID`)``, or ``**pending** (WORDS; `NODE-ID`)`` in bold, never a value.

## Markers a text cell may hold

A text cell is rendered in the context of the document that substitutes it, so each figure it states outside a marker is judged there, as the document's own wording is. It may hold `{{param|...}}`, `{{fw|...}}`, `{{part|...}}`, `{{count|...}}`, `{{device|...}}`, `{{section|...}}`, `{{path|...}}`, `{{external|...}}`, `{{pin|...}}`, `{{authored|...}}`, `{{quote|machine|...}}`, `{{quote|file|...}}` and `{{row|...}}`. It may not hold `{{quote|row|...}}`: write the figure as a row and substitute it. The generator's top-of-file marker reference states each marker.

In a template or a text cell:

- `{{row|TABLE|ROW|COLUMN}}` substitutes one cell as written.
- `{{row|TABLE|ROW|COLUMN|words}}` does the same for a `count` column and renders the whole number as its English number word (`three`), where the record writes the word. `Words` gives it a capital (`Three`). A count above `twenty` is refused as `words-range`, and the field on a column that is not a count as `words-column`, each naming the marker's template line. A fourth field other than `words` or `Words` is no marker.
- `{{rows|TABLE|SELECT|COLUMNS}}` substitutes the selected rows as Markdown table lines. SELECT is `COLUMN=VALUE` pairs joined by `;`, with `,` between alternative values for one column. COLUMNS are column names joined by `;`, one table cell each, and a `+` inside one joins several columns into one cell, parted by a space and leaving out any that holds `none`.
- `{{count|ROW+ROW}}` substitutes the sum of the channel table's `count` cells of the rows named by id (a term of digits only is an authored addend). `{{count|ROW+ROW|words}}` renders the sum as its number word, `|Words` with a capital.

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
| `table-inputs` | Name the rows an `inferred` grade was worked from, as `table:row`, and give inputs to no other grade. |
| `table-pending` | Name the work in words and by an active node, and write no value in a pending cell. |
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
