#!/usr/bin/env python3
"""Regenerate the machine's component documents from the sources they draw on, and check them.

Four committed documents of a machine's record, the record documents, and its
prose notes that state a figure a row holds, are built from templates kept in
the machine's own folder, under templates/. The four are the component specification, the
controller I/O enumeration, and the two views cut from the enumeration, the
purchase list and the control-board electrical requirements sheet. A template
holds the authored wording. A marker in it binds what it renders to a source.

A figure held by a structured source is substituted where the document restates
it on its own:

    {{param|FILE|NAME|FIELD}}   a declared parameter: FIELD is value, unit, kind,
                                spread, number (the value in its shortest form),
                                scaled (a milli- unit's value in the unit) or
                                name (the declaration name, as cited)
    {{fw|FILE|SYMBOL|FIELD}}    a firmware line found by its symbol, a C #define
                                or `section:key` in an .ini file: FIELD is value,
                                number, hz (a period in milliseconds as a rate),
                                line, name (the symbol, as cited) or, for an .ini
                                file, section (the section's name). A definition
                                that is commented out, later `#undef`ined or under
                                a false condition is absent; a condition is false
                                only when it is a literal 0 (`0u` and `(0)`
                                included) or an `&&` of terms one of which is, and
                                any other condition that is no literal 0 or 1 is
                                read as active, as is an `#undef` inside it; a
                                definition continued over lines is read whole
    {{pending|WORDS|NODE-ID}}   a pending mark, rendered ``pending (WORDS; `NODE-ID`)``:
                                what is awaited and where it is read, and the
                                active solution, solution criterion or
                                requirement, obligation or journey criterion
                                whose work will settle it. It fails when the node
                                is missing, unresolved, inactive, of another
                                kind or malformed, or when its work has landed
    {{part|FIELD}}              the controller part record: part, lcsc or pins
                                (how many port pins it lists)
    {{count|ROW+ROW}}           the count column of the channel table's rows
                                (tables/channels.yaml), each named by its row id
                                and added up. A term that is only digits, a
                                literal no row counts, is refused (count-addend):
                                the addend is held in a row and added in a
                                computed figure. A channel named by its prefix is
                                refused, naming the row id to write, and so is a
                                quote of a Count cell
    {{count|ROW+ROW|words}}     the same sum as its English number word, with
                                Words for a capital and WORDS in all capitals; a sum above twenty is
                                refused (words-range)
    {{row|TABLE|ROW|COLUMN}}    a cell of a table of the machine's folder, as
                                written, its spelling kept: a text cell has the
                                markers it holds read in this document, a figure
                                cell its figure with its unit, a count cell its
                                whole number, a cell written none what the
                                column's head says a none renders as (none unless
                                declared), and a pending cell the pending mark,
                                pending (WORDS; `NODE-ID`), in bold where the cell
                                has it, never a value
    {{row|TABLE|ROW|COLUMN|words}}  a count cell as its English number word, with
                                Words for a capital and WORDS in all capitals; a count above twenty
                                (words-range) or a column that is no count
                                (words-column) is refused naming the template
                                line
    {{rows|TABLE|SELECT|COLUMNS}}  the rows of a table that SELECT picks, each as a
                                Markdown table line of the cells COLUMNS names:
                                SELECT is COLUMN=VALUE pairs joined by ";" (a
                                comma between the values one may hold), COLUMNS
                                the column names joined by ";" (a "+" joins cells
                                into one, parted by a space, a none among them
                                left out)

and pinned where the document's own arithmetic or argument uses it:

    {{pin|FIGURE|KIND|...}}     FIGURE is written as it stands, and the marker
                                fails when the source named by the rest, one of
                                the four markers above, gives a different value,
                                and when a table row holds FIGURE: that is
                                substituted, never pinned

A figure held in prose is anchored to the exact sentence it is taken from. The
FIGURE is written as it stands, and the marker fails unless SENTENCE occurs
exactly once where it is named, line wrapping aside, as a whole sentence, bullet text or cell
(or a run of them from a sentence's start to a sentence's end; the period of an
abbreviation such as "approx." ends none), and contains the figure, not as part
of a longer or signed number, a comma decimal or a fraction. A count from zero to
twenty is the same figure in digits and in words, in an anchor and in a pin. A
number word in an anchor holds a figure only as a count of its own: not joined to
another number word, scaled (hundred, dozen, and a half), negated or made an
ordinal or a fraction, and "one" not after "no", "any", "every", "some" or "the".
A number word hyphenated to any other word ("two-wire", "three-phase") is such a
count, held in words or in digits:

    {{quote|machine|HEADING|FIGURE|SENTENCE}}          a section of the declared
                                                       configuration
    {{quote|row|CHANNEL|COLUMN|FIGURE|SENTENCE}}       a cell of the enumeration
                                                       (never a text cell of a
                                                       table: a table's own
                                                       cells are substituted)
    {{quote|file|FILE|HEADING|FIGURE|SENTENCE}}        a section of another prose
                                                       file of the machine's
                                                       folder, such as the wiring
                                                       record: FILE is relative to
                                                       that folder, and is no
                                                       generated document or
                                                       template

A quote's FIGURE may instead be drawn from a firmware line, written in its place
as five fields:

    fw|FILE|SYMBOL|FIELD|UNIT   the figure is the value the {{fw|FILE|SYMBOL|FIELD}}
                                marker gives, FIELD being value, number or hz, a
                                space and UNIT; the quote fails, as a typed
                                figure's does, when its sentence does not
                                contain that figure, so the prose and the firmware
                                cannot come to state different figures

A unit the figure is written with, after the marker too, must be one its sentence
gives that number, where the sentence gives it any.

A section is the text under the one heading of that name, down to the next
heading of its level or above. The declared configuration, the enumeration and
any other quoted file are read, for every marker that draws on them, without
their struck-through text, HTML comments and fenced code: a heading, bullet,
section, row or sentence that stands only there is absent. A "<!--" inside an
inline code span opens no comment. The restatement rule sets none of the three
aside: it reads a note and a template whole.

Every figure of a template's own wording is declared. A figure, for the check,
is of class F: a number written with a unit, a decimal number, or a currency
amount. The units are the families of _FAMILIES (volts, amperes, watts and VA,
watt and ampere hours, joules, ohms, hertz, farads, henries, seconds, bar,
pascals, metres, grams, litres and kelvin), each with the SI prefixes listed
there, in symbols and names (a prefix's word against the name or hyphenated to
it, as in milli-bar), the compounds the parameter declarations write (milli-a,
milli-c, permille-per-s, milli-ml-s), a voltage or current also with AC, DC, rms, pk or pp
against it (read as the plain unit), and those of _PLAIN_UNITS (minutes, hours,
degrees, psi, per cent and permille, bits, bytes, beeps, bits per second, currency
names, codes and signs, and the like). A unit is written against the number, a
space (no-break, narrow no-break, figure and thin included, each of which also
parts thousands) or a hyphen between, or in the resistor and rail notations 4k7,
2R2, 10k, 10 k and 3V3; a
currency sign or code before a number makes it an amount too. A C alone is
degrees Celsius only with one space after its number and no letter, digit or
hyphenated word joined to it. A text is read without its emphasis marks,
backticks and inline HTML tags, a <br> as a line's end. A comma before exactly
three digits parts thousands (unless a lone 0 leads it) and before any other
count of digits is a decimal separator, so 0,5 V, .5 V and 0.5 V are one figure;
in a CSV record only a comma inside a quoted field is part of a number. A number
joined by a dash, "to" or a slash to one that has a unit after it shares that
unit. A bare number takes a unit only from the figure that follows it: in "10 mA
to 20" the 20 is a bare integer, not joined to the unit before it. Not figures: a
bare integer and a number word (read by inspection); a section, table, figure,
clause, appendix or chapter number, a numbered heading and what follows a section
sign; a date; a version or revision (the number after "version", "revision",
"rev" or "release", one written against a letter such as v1.2, and one of three or
more dotted parts); a catalogue or part identifier and a row id (a number written
against a letter, or following one in a word that already holds a digit, such as
STM32H743, 74LVC1G08, E6 or AMS1117-3.3, and one with a leading zero after a
word and a hyphen, as in SRD-05VDC); and a number inside a node id, a path,
a URL or a backticked name (a backtick span with no space that starts as a name
does, with a letter, an underscore or a dot and a letter, or that holds a /).

A figure of class F outside every marker fails. One that no source is bound to is
declared:

    {{authored|FIGURE|REASON}}  FIGURE is written as it stands and is one figure of
                                class F, a range of them, or a bare number that
                                shares the unit of the figure a range joins it
                                to; REASON is one of datasheet, assumption,
                                example and rail, or "worked: WORKING", working
                                outside the closed operations below, WORKING
                                naming what the working is (a root, a power, a
                                margin chosen, a judgement). The reasons derived
                                and own-tally are refused (reason-removed): a
                                figure that is a sum, product or larger-of over
                                rows is a computed figure
    {{authored|FIGURE|REASON|FILE|SENTENCE...}}
                                the same, where a source states the number about
                                another matter: each FILE and SENTENCE pair,
                                repeated as needed, names such a coincidence

A figure declared authored that a source of the machine states verbatim, the same
number as written and the same unit once the unit's spelling, spacing and number
separators are set aside, fails and is anchored instead, unless what the source
says is about another matter and it is declared a coincidence. Then every source
that states it is named by at least one pair: FILE is relative to the machine's
folder (a parameter declaration or the part record is reached from it with ".."),
and SENTENCE stands in that file exactly once, bounded as an anchor's is,
and holds a number and unit of FIGURE as the guard reads them. A range is two
numbers: for each FILE, every one of them that the file states is held by a
sentence named for that file, and the failure names the number left out and the
lines of the file that state it. A "|" in a
SENTENCE, as a table row's, is written "\\|". A pair whose FILE states no such
figure is refused, and so is any pair on a figure that no source states. Whether
the sentence really is about another matter is not checked.

The sources a collision is judged against are every prose (Markdown) file of the
machine's folder, its working folder included, the declared configuration among
them; the machine's parameter declarations, which are the .declaration and
.params files of firmware/params/; and the controller part record. The four
documents, their templates and the earlier copies of the documents, which are the
files of a document's name wherever they are nested under the machine's folder,
are not sources, and the tables of the machine's folder are read through the table
form below and not as prose, so what a table cell holds is the table's own. The
one exemption is a supply rail, declared with the reason rail and written in one
of the spellings of RAIL_SPELLINGS; that reason on any other figure is refused.
Whether a reason is true is not checked: the `authored` action prints every
declared figure of each document with its reason and the coincidences it names, to
be read.

What else a document cites resolves too:

    {{device|SHOWN|LEADING}}    a device the machine has fitted: SHOWN is written,
                                and LEADING (SHOWN when left out) must be the
                                leading name of a bullet under the declared
                                configuration's "Already fitted" heading, ended
                                there by punctuation or the end of the bullet
    {{section|HEADING}}         a section of the declared configuration, which must
                                be one of its headings
    {{path|SHOWN|TARGET}}       a cited path: SHOWN is written, and TARGET (SHOWN
                                when left out) must exist in the repository, from
                                its root or the document's folder; SHOWN is TARGET
                                or its trailing part; its content is not read
    {{external|NAME}}           a name that is not the repository's, such as a
                                vendor's header or a web host. Refused, whether
                                or not anything is there: a name holding a /, or
                                ending in an extension of the repository's own
                                files (a header or assembler source, .h or .s,
                                is the form a vendor's file takes and is not one
                                of those); and refused too, a name that is a path
                                of the repository or a known declaration name or
                                symbol, or one that holds a figure of class F

A figure a row of a table holds has one owner. The restatement rule holds every
template's text outside its markers, every figure an anchor writes and every
authored figure, and every Markdown note of the machine's folder that has no
template, is not in the register and is not under controller-design/, to this:
a figure of class F, or a bare integer of three or more digits, that a row's
figure cell (or count cell of three or more digits) or a computed figure holds
verbatim, the same number as written and the same unit once spelling and
separators are set aside, is refused. A supply rail declared authored with the reason rail stays allowed
in a record document, and only there. What excuses a match, ROWS being rows
written TABLE:ROW and joined with "+":

    {{coincidence|FIGURE|ROWS}}  FIGURE is written as it stands and is about another
                                matter than the rows, which must each hold one of
                                its numbers (coincidence-row). It declares no
                                reason, so a record document's figure still needs
                                the authored marker below
    {{authored|FIGURE|REASON|row|ROWS|FILE|SENTENCE...}}
                                the same on an authored figure: a "row" pair names
                                the rows beside the FILE and SENTENCE pairs, which
                                are judged as before
    {{dated|DATE|ROWS|PASSAGE}}   PASSAGE, the last field, is written as it stands:
                                a reading taken at DATE (YYYY-MM-DD) against ROWS,
                                never a substitution, outside the restatement rule
                                and listed against its row by the report; a marker
                                inside it is refused (dated-marker)
    {{quote|coincidence|ROWS|...}} and {{quote|dated|DATE|ROWS|...}}
                                the same on an anchor: the rest is a quote's fields
                                as above

A figure that is arithmetic over rows is computed, never typed. A computed figure
is a row of tables/computed.yaml, evaluated once, or a computed column of another
table, evaluated for each row; it is substituted as any cell is, with
{{row|computed|ROW|figure}} or {{row|TABLE|ROW|COLUMN}}, and a whole number with
no unit takes the words field. tables/computed.yaml has the head
`columns: {figure: computed}`, and each row an id, its figure cell and, if any,
the criteria relying on it, and no provenance; the figure cell, or the head of a
computed column (`{kind: computed, ...}`, with `none` as any column), states:

    operation                   sum (each operand added, or with `as: subtract`
                                subtracted), product (each multiplied, or with
                                `as: divide` divided) or larger-of; no other
                                operation, and no condition
    operands                    a list, each one of: `cell: TABLE:ROW:COLUMN`, a
                                count, a figure or another computed figure;
                                `column: COLUMN`, in a computed column, a cell of
                                the same row, or, with `through: REFERENCE`, of
                                the row that reference column names;
                                `sum: TABLE:COLUMN` with `rows: [ID, ...]` or
                                `where: {TEXT-COLUMN: VALUE or [VALUES]}`, the
                                column summed over the rows selected; and
                                `count: TABLE` with the same selection, the number
                                of rows selected. An operand holding a range
                                names its end, `end: low` or `end: high`. An
                                operand is always named: a literal is refused, and
                                a constant is a row with its provenance
    unit                        the result's unit, one the figures are written in
                                or two parted by "/" (K/Ω), or none for a bare
                                number; it must have the dimension the operation
                                gives its operands
    places                      the decimal places it is rounded to, half away
                                from zero
    bounds                      optional: a list of `at least: X` and `at most: X`,
                                X being zero or an operand

Each operand is converted to its unit's coherent base and used at its rendered
value. A sum or larger-of over operands of different dimensions, an operand or
result on an offset scale (a temperature difference is in K), two currencies with
no rate row between them, a cycle, and an absent table, row or column are
refused, each naming the figure. The result is rendered in the record's number
style: its places kept, trailing zeros included, and an integer part of five
digits or more grouped in threes by a space (12 500, 1004). A computed column over
a cell written none, directly or through its reference, is none too, rendered as
the head declares and never as zero, and no bound is judged on it; a figure of
tables/computed.yaml, and a column summed over a selection, refuse a none cell.
Its grade is computed: inferred, naming its inputs; a project assumption where an
input is one; the pending mark of each pending input in place of a value; and a
decision fixing an input is named among them. The report (--report) lists each
computed figure with its grade and inputs. A figure cell of a row may instead read
its figure from the firmware, `{param: FILE|NAME, unit: UNIT}` or
`{fw: FILE|SYMBOL, unit: UNIT}`, so the firmware stays its one owner.

A row's own figure cell may carry bounds too, as a mapping `{value: ...,
bounds: [...]}`. A sentence that states a judgement resting on a bounded figure
carries the judgement marker, which renders nothing:

    {{rests-on|TABLE|ROW|COLUMN}}  the figure the judgement rests on, which must be
                                a figure that carries a bound (rests-on-absent,
                                rests-on-unbound)

and when a bound stops holding the check fails (bound-broken), naming the figure,
the bound and every line whose judgement marker names it. A stepped lookup, the
price band an area falls in, is declared on the operand it reads: a figure cell
written `{value: ..., lookup: TABLE:ROW:COLUMN}`, or a figure declared
`{{authored|FIGURE|worked: stepped lookup of TABLE:ROW:COLUMN ...}}`; the operand
carries a bound at each end of the step, each naming a row, or the lookup is
refused (lookup-unbounded), and when the operand leaves its step the failure
names the lookup. tables/README.md, section "Computed figures", states the form.

A note of the machine's folder made a template, templates/NAME.md.tmpl, renders to
NAME.md in the folder, and is held to the restatement rule only: it declares no
other figure and names, paths and node ids in it are not checked. Note templates
render before the record documents. An anchor may read such a rendered note, as
`{{quote|file|NAME.md|HEADING|FIGURE|SENTENCE}}` or as a machine quote of the
declared configuration, and resolves against what the template renders; an anchor
naming a record document or a template is refused, and a note template anchors
into no enumeration cell. The evidence grades the tables use are read from that
section of the design constraints record's template, which may hold no marker.
tables/dated-records.yaml is the register of the notes read as files by no rule:
columns file, kind ("dated record" or "generated"), date, trail and tool. An
inferred provenance may name a dated record of it as
`{record: dated-records:ROW, section: NAME, date: "YYYY-MM-DD"}`.

A table is a YAML file under tables/ in the machine's folder, one file for each
kind of fact. Its head, `columns`, gives each column a kind (or a mapping of a
kind and `none`, the text a none renders as): text, which may hold any marker of
this language but a quote of a row, each read in the context of the document that
substitutes the cell, so that the figures it states are judged there; count, a
whole number; figure, a number held as text with a unit of the list above, or a
range of two numbers sharing one unit; reference, a row of a table, written
table:row; computed, a figure worked by the closed operations below. Its `rows`
each carry an id, unique in the table, every declared column (none where the row
has nothing to say; a computed column is not written), and exactly one
provenance: a
grade of the shared evidence-grade section of the board design constraints record
with its basis (and, for inferred, the rows it was worked from, none of them the
row itself), a decision naming an active decision node, or, on a cell that holds
no value, a pending mark naming the work in words and by an active node. A cell may be a mapping of its value and
a provenance of its own, which governs that cell; a row may list the graph
criteria that rely on it, each active. Every refusal names the table, the row and
the column. A table with a reference column `channel` and a text column `cell`
holds one row for each figure of a channel row's cell: it is refused, as
figure-orphan, when the cell named does not substitute the row. tables/README.md
states the procedure for adding a figure.

Note templates render first, then the enumeration, and the counts and row anchors of the other
documents read the rendered enumeration. Every node id a document names, a bare
`.Cn` after one included, must resolve to a node file under specs/ whose status
is active; an id with letters, digits, hyphens or underscores joined to it is read
as one longer id (a type prefix ending a word of capitals is one only when what
follows is numbered or names a node), and an id split over lines is refused. A section of the declared
configuration cited as its file name followed by a section sign is written with
the section marker.

In a template's own wording, the following are refused, each to be written with
its marker. A name with an extension (a URL, a number and a one-letter
abbreviation aside) or a path under the repository's folders. A known
declaration name or firmware symbol, backticked or not, as a whole token: known
are the keys of the .declaration and .params files under firmware/params/, and
the #defines and .ini section names of the firmware files the templates cite,
each when it holds an underscore, a hyphen or a dot or has six characters or
more (an .ini section name needs the punctuation or a colon). A backticked token
shaped like a declaration name or a symbol that is not known is refused as
unresolved: words joined by hyphens or underscores in one case, or a word of mixed
case that holds an underscore or is followed by (). Any other backticked word of
mixed case is not detected as shaped like a name unless it is known. A backtick
span may be wrapped over lines of one paragraph, bullet text, table row or CSV
record; where one of those holds an odd number of backticks, what stands between
each backtick and the next is read as backticked. An unbackticked name that is
not known cannot be told from prose and is not detected; nor, for the same reason, is an unbackticked symbol that a
cited firmware file only includes from a header no template cites.

The `reads` action lists what the check's verdict depends on, gathered from the
check itself: every file it reads and every path it asks after, a cited file as
itself and a cited folder as the folder, ending in a slash. The search of specs/
for a node by its name and a name written as external that is no path are not
listed; a change there that alters the verdict makes the listing fail instead.

With --report, regenerate and check write and compare nothing and print the
figures each note template, dated record and generated note leaves outside a
marker, marked with the rows that hold them, what each note template
substitutes, and every dated reading.

Nothing is cached and no hash of an input is recorded: the check renders every
document again and compares the bytes. The requirement engine is not called, so
a reader holding only the repository, the task runner, Python and PyYAML can run
this.

Usage: generate_component_docs.py {regenerate,check,reads,authored} [--root DIR]
                                  [--machine FOLDER] [--format {text,json}]
                                  [--report]
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import difflib
import json
import os
import posixpath
import re
import sys
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

#: The folder of the machine record, from the repository root, unless another is given.
DEFAULT_MACHINE = "docs/sunbeam-em7000"
SPECS = "specs"
GENERATOR = "firmware/tools/generate_component_docs.py"
TESTS = "firmware/tools/tests/test_component_docs.py"
#: The folder of the tests over the real machine record, which the component document check runs.
RECORD_TESTS = "firmware/tools/record_tests/"

REGENERATE = "task docs:regenerate"
FITTED_HEADING = "Already fitted"
#: The tables of a machine's record sit in this folder of it, one YAML file each.
TABLES = "tables"
#: The table the count marker reads, and the column of it that holds a count.
CHANNEL_TABLE = "channels"
COUNT_COLUMN = "count"
#: The shared vocabulary of evidence grades: its section of the board design constraints record.
GRADES_FILE = "controller-board-design-constraints.md"
GRADES_HEADING = "Evidence grades"
#: The register of the notes declared outside the restatement rule as files, a table.
REGISTER = "dated-records"
DATED_RECORD, GENERATED_NOTE = "dated record", "generated"
#: The folder of the machine's record that keeps history: no file under it is a note.
KEPT_HISTORY = "controller-design/"
#: A date, which a bare integer is never read out of.
_DATE = re.compile(r"(?<![\d\-])\d{4}-\d{2}-\d{2}(?![\d\-])")
#: What each column of a table's head may be, and the keys a row holds besides its columns.
#: The two columns that make a table one row per figure of a channel's cell.
FIGURE_CHANNEL, FIGURE_CELL = "channel", "cell"
COLUMN_KINDS = ("text", "count", "figure", "reference", "computed")
ROW_KEYS = ("id", "provenance", "criteria")
#: The machine's table of figures computed once, and its one column, which holds each row's computation.
COMPUTED_TABLE, COMPUTED_COLUMN = "computed", "figure"
#: The closed operations a computed figure takes, and how each operand of the first two is taken.
OPERATIONS = {"sum": ("add", "subtract"), "product": ("multiply", "divide"), "larger-of": ()}
#: What a computation states, and what a figure cell written as a mapping may hold.
COMPUTATION_KEYS = ("operation", "operands", "unit", "places", "bounds")
FIGURE_CELL_KEYS = ("value", "provenance", "bold", "bounds", "lookup", "param", "fw", "unit")
#: The unit a computed figure written as a bare number states.
NO_UNIT = "none"
#: The ends of a bound, and the bound that is no operand.
BOUND_ENDS = ("at least", "at most")
ZERO = "zero"
#: The section of the tables' readme that describes computed figures and the working declared outside them.
COMPUTED_SECTION = "Computed figures"
README = "README.md"
#: What a cell written none renders as, unless its column's head declares another.
NONE_WORD = "none"

#: What a line on standard error begins with when a tool is missing, as the
#: board tools write it.
MISSING_TOOL = "CANNOT RUN |"

#: A marker, to its own closing braces: a complete marker written inside it is
#: taken whole, so that its braces do not end the one holding it and the holder
#: is judged on everything written in it.
MARKER = re.compile(r"\{\{((?:\{\{(?:(?!\{\{|\}\}).)*\}\}|.)*?)\}\}(?!\})", re.DOTALL)
#: A node id as the graph writes one: a type prefix, hyphenated words, and for a criterion its parent's id and .Cn.
NODE_ID = re.compile(r"[A-Z][A-Z0-9]*(?:-[A-Za-z0-9]+)+(?:\.C[0-9]+)?")
#: Wording that states a figure is pending or not established, which only a pending mark may.
UNMARKED_PENDING = re.compile(r"\b(?:pending|not\s+(?:yet\s+)?established)\b", re.IGNORECASE)
#: The grades under which a figure may stand beside a pending mark, the figure being then a stated stand-in.
PROVISIONAL_GRADES = ("inferred", "project assumption")
#: Where a sentence ends or a cell of a table or record is cut, for the figure a mark may not stand beside.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z*`(0-9])|\n|\|")
#: The folder of the graph that holds the evidence nodes.
EVIDENCE_FOLDER = SPECS + "/evidence/"
#: Where a node id starts: its type's prefix and hyphen, then the id's body or the
#: end of a line; or the prefix at a line's end with the hyphen on the next.
ID_START = re.compile(
    r"(?:DEL|SOL|REQ|OBL|DEC|DEF|JRN|OUT|PER|MS|TSK|RM|EVD|EV)"
    r"(?:-(?=[A-Z0-9]|[ \t]*\r?\n)|(?=[ \t]*\r?\n[ \t>]*-[A-Z0-9]))"
)
#: What belongs to the token an id starts: anything joined to it, so that an
#: extension of an id is looked up as the id it makes.
JOINED = r"(?:[A-Za-z0-9_]|-(?=[A-Za-z0-9_-]))*"
ID_BODY = re.compile(rf"{JOINED}(?:\.C\d+{JOINED})?")
#: A criterion cited bare after an id of its parent.
SHORT_ID = re.compile(rf"(?<![A-Za-z0-9])\.C\d+{JOINED}")
#: What follows a token that is cut over a line's end.
SPLIT_AFTER = re.compile(
    r"(?:-?(?<=-)|-)[ \t]*\r?\n[ \t>]*(?=[A-Za-z0-9])|[ \t]*\r?\n[ \t>]*-(?=[A-Z0-9])"
    r"|\.[ \t]*\r?\n[ \t>]*(?=C\d+\b)"
)
#: What follows the declared configuration's file name where a section of it is cited.
CITED_SECTION = r"[`\"')\]]*(?:\([^()]*\))?(?:'s)?,?\s*§\s*"
CHAINED_SECTION = re.compile(r"(?:\s*\([^()]*\))?\s*[,;]?\s*(?:and\s+)?§\s*")
SECTION = "section "
#: How many fields each marker takes after its kind. A quote's sentence may
#: itself hold the field separator, so a quote's count has no upper end.
FIELDS = {"coincidence": (2,), "param": (3,), "fw": (3,), "part": (1,), "count": (1, 2), "device": (1, 2), "section": (1,),
          "path": (1, 2), "external": (1,), "row": (3, 4), "rows": (3,), "rests-on": (3,)}
QUOTED = {"machine": 3, "row": 4, "file": 4}
#: A quote's figure drawn from a firmware line takes this many fields more, after
#: the "fw" written where a typed figure stands: the file, symbol, field and unit.
DRAWN = 4
#: The fields of a firmware line that give a figure a quote may be drawn from.
DRAWABLE = ("value", "number", "hz")
#: The extensions of files the repository keeps: a name that ends in one is a
#: path, there or not, and no external name. The header and assembler extensions
#: are left out, being how a vendor's file is named.
FILE_EXTENSIONS = frozenset(
    "3mf c cfg cir cpp csv declaration gif html in inc ini jpeg jpg json jsonl kicad_dru kicad_mod "
    "kicad_pcb kicad_pro kicad_sch kicad_sym limits log map md out params pdf png py sh step stl svg "
    "tmpl toml tsv txt yaml yml".split()
)
PINNABLE = ("param", "fw", "part", "count")
#: The folders of the repository: a path under one is the repository's.
REPOSITORY_FOLDERS = ("docs/", "firmware/", "hardware/", "specs/", ".github/")
#: A name with an extension, or a path under the repository's folders, standing in
#: a template's own wording.
UNMARKED_PATH = re.compile(
    r"(?<![\w./\-])(?:(?:docs|firmware|hardware|specs|\.github)/[\w./\-]*"
    r"|(?:[\w.\-]+/)*[\w\-]+(?:\.[\w\-]+)*\.\w+(?![\w/\-]))"
    r"|(?<=`)(?:[\w.\-]+/)+(?=`)"
)
#: What has the look of a name with an extension and is none: a number, with or
#: without a unit; an abbreviation of single letters; a criterion's number.
NOT_A_FILE = re.compile(r"(?:[\d.\-]*\d\.\d+[A-Za-z]*|(?:[A-Za-z]\.)+[A-Za-z]|.*\.(?:\d+|C\d+[\w\-]*))")
URL = re.compile(r"https?://[^\s)`|\"]+")
#: A token inside backticks, and the shapes of one that cites a declaration name
#: or a symbol: words joined by hyphens or underscores, or capitals joined by
#: underscores. A dotted one has the look of a name with an extension, and is
#: refused as that.
TOKEN = re.compile(r"\w+(?:[.\-]\w+)*")
NAME_SHAPE = re.compile(
    r"[a-z0-9]+(?:-[a-z0-9]+)+|[a-z][a-z0-9]*(?:_[a-z0-9]+)+|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+"
)
#: A word of both cases, which is shaped like a symbol when it holds an
#: underscore or is written as a call.
MIXED_CASE = re.compile(r"(?=\w*[a-z])(?=\w*[A-Z])\w+")
BACKTICKS = re.compile(r"`+")
#: A line of Markdown that opens a block of its own, and one that is a block alone.
OPENS_BLOCK = re.compile(r"\s*(?:[-*+]|\d{1,2}[.)])\s")
STANDS_ALONE = re.compile(r"\s*(?:\||#{1,6}\s)")
PARAMETER_FOLDER = "firmware/params/"
PARAMETER_FILES = (".declaration", ".params")
#: The fourth field of a row marker that renders a count cell as its number word.
WORDS_FIELD = "words"
#: The forms of the words field: lower case, a capital, all capitals.
WORDS_FORMS = (WORDS_FIELD, WORDS_FIELD.capitalize(), WORDS_FIELD.upper())
WORDS_FORMS_TEXT = f"{WORDS_FORMS[0]!r}, {WORDS_FORMS[1]!r} and {WORDS_FORMS[2]!r}"


def _cased(word: str, form: str) -> str:
    """A number word in the case its words field form asks for."""
    return word.capitalize() if form == WORDS_FORMS[1] else word.upper() if form == WORDS_FORMS[2] else word


#: The counts that are the same figure in digits and in words.
NUMBER_WORDS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty"
).split()
#: Why a figure may stand declared with no source bound to it; besides these, working outside the
#: closed operations, written WORKED and what the working is.
REASONS = ("datasheet", "assumption", "example", "rail")
WORKED = "worked: "
#: The working of a stepped lookup, followed by the figure it is read on, written TABLE:ROW:COLUMN.
LOOKUP = "stepped lookup of "
#: The reasons that computed figures and the worked-outside reason replaced.
REMOVED_REASONS = ("derived", "own-tally")
#: The spellings a supply rail is declared in: only these are exempt from being
#: anchored where a source states them.
RAIL_SPELLINGS = ("5 V", "5V", "3.3 V", "3V3")
#: The prefixes a base unit takes, each with its spellings and the word it is in
#: front of a unit's name.
_PREFIXES = {
    "p": (("p",), "pico"), "n": (("n",), "nano"), "u": (("u", "\u00b5", "\u03bc"), "micro"),
    "m": (("m",), "milli"), "c": (("c",), "centi"), "": (("",), ""), "k": (("k",), "kilo"),
    "M": (("M",), "mega"), "G": (("G",), "giga"),
}
_SCALED = ("p", "n", "u", "m", "", "k", "M", "G")
#: What may be written against a voltage or a current and leaves it that unit.
_SUPPLY_SUFFIXES = (
    "", "AC", "DC", "Ac", "Dc", "ac", "dc", "rms", "RMS", "ACrms", "ACRMS", "DCrms", "DCRMS", "pk", "pp", "p-p",
)
#: Each family of units a prefix applies to: the base unit, the prefixes it
#: takes, its symbols and its names.
_FAMILIES = (
    ("V", _SCALED, ("V",), ("volt", "volts")),
    ("A", _SCALED, ("A",), ("amp", "amps", "ampere", "amperes")),
    ("W", _SCALED, ("W",), ("watt", "watts")),
    ("VA", _SCALED, ("VA",), ()),
    ("Wh", ("m", "", "k", "M", "G"), ("Wh",), ("watthour", "watthours", "watt-hour", "watt-hours")),
    ("Ah", ("m", ""), ("Ah",), ("amp-hour", "amp-hours", "ampere-hour", "ampere-hours")),
    ("J", ("u", "m", "", "k", "M"), ("J",), ("joule", "joules")),
    ("ohm", _SCALED, ("ohm", "ohms", "Ohm", "Ohms", "\u03a9", "\u2126"), ("ohm", "ohms")),
    ("Hz", _SCALED, ("Hz", "HZ"), ("hertz",)),
    ("F", _SCALED, ("F",), ("farad", "farads")),
    ("H", _SCALED, ("H",), ("henry", "henries")),
    ("s", ("p", "n", "u", "m", ""), ("s", "sec"), ("second", "seconds")),
    ("bar", ("m", ""), ("bar",), ("bar", "bars")),
    ("Pa", ("m", "", "k", "M", "G"), ("Pa",), ("pascal", "pascals")),
    ("m", ("n", "u", "m", "c", "", "k"), ("m",), ("metre", "metres", "meter", "meters")),
    ("g", ("u", "m", "", "k"), ("g",), ("gram", "grams")),
    ("L", ("u", "m", ""), ("L", "l"), ("litre", "litres", "liter", "liters")),
    ("K", ("m", ""), ("K",), ("kelvin", "kelvins")),
)
#: The units no prefix is applied to, and their spellings.
_PLAIN_UNITS = {
    "s": "secs", "min": "min mins minute minutes", "h": "h hr hrs hour hours",
    "degC": "degC \u00b0C \u2103", "degF": "degF \u00b0F \u2109", "deg": "deg degree degrees \u00b0",
    "psi": "psi PSI", "A2s": "A2s A\u00b2s", "mm2": "mm2 mm\u00b2", "mil2": "mil2", "in2": "in2 in\u00b2",
    "Nm": "Nm N\u00b7m N.m", "day": "day days", "week": "week weeks", "month": "month months",
    "year": "year years", "dpi": "dpi", "px": "px", "DMIPS": "DMIPS", "AWG": "AWG", "baud": "baud",
    "%": "% percent", "permille": "permille \u2030", "ppm": "ppm", "dB": "dB", "rpm": "rpm",
    "byte": "byte bytes", "kbyte": "kbyte kbytes Kbyte Kbytes kB KB KiB", "Mbyte": "Mbyte Mbytes MB MiB",
    "bit": "bit bits", "beep": "beep beeps", "bit/s": "bit/s bps", "kbit/s": "kbit/s kbps", "Mbit/s": "Mbit/s Mbps",
    "oz": "oz", "mil": "mil", "inch": "inch inches",
    "USD": "USD $", "AUD": "AUD", "EUR": "EUR \u20ac euro euros", "GBP": "GBP \u00a3",
    "dollar": "dollar dollars", "cent": "cent cents",
}


def _unit_spellings() -> dict[str, str]:
    """Each spelling of a unit, with the unit it is. A prefix's word is written
    against a unit's name or parted from it by a hyphen."""
    found: dict[str, str] = {}
    for base, prefixes, symbols, names in _FAMILIES:
        suffixes = _SUPPLY_SUFFIXES if base in ("V", "A") else ("",)
        for prefix in prefixes:
            letters, word = _PREFIXES[prefix]
            spelt = [letter + symbol + suffix for letter in letters for symbol in symbols for suffix in suffixes]
            joints = ("", "-") if word else ("",)
            for spelling in spelt + [word + joint + name for joint in joints for name in names]:
                found[spelling] = prefix + base
            if base == "ohm" and prefix in ("k", "M"):
                found.update(dict.fromkeys((word[:-1] + "ohm", word[:-1] + "ohms"), prefix + base))
    for unit, spellings in _PLAIN_UNITS.items():
        found.update(dict.fromkeys(spellings.split(), unit))
    found["per cent"] = "%"
    return found


_UNIT_NAMES = _unit_spellings()
#: What a unit is spelt as only after a prefix's word and a hyphen, or as a later
#: part of a compound unit, as the parameter declarations write it.
_PART_NAMES = {**_UNIT_NAMES, "a": "A", "c": "degC", "C": "degC", "k": "K"}
#: A prefix's word, with the letters it puts before a unit.
_PREFIX_WORDS = {word: letters[0] for letters, word in _PREFIXES.values() if word}
_CURRENCIES = {"US$": "USD", "AU$": "AUD", "A$": "AUD", "$": "USD", "\u20ac": "EUR", "\u00a3": "GBP",
               "USD": "USD", "AUD": "AUD", "EUR": "EUR", "GBP": "GBP"}


def _one_of(spellings) -> str:
    """A pattern for one of some spellings, ended where it stands."""
    return "(?:" + "|".join(re.escape(u) for u in sorted(spellings, key=len, reverse=True)) + r")(?![A-Za-z0-9_])"


#: A unit: one spelling, or a compound the parameter declarations write. A
#: compound opens with a prefix's word and a hyphen before a unit, or a unit and
#: "-per-"; each part after that follows a hyphen, "-per-" where it divides.
_PREFIXED = "(?:" + "|".join(_PREFIX_WORDS) + ")-" + _one_of(_PART_NAMES)
_PARTS_AFTER = "(?:-(?:per-)?" + _one_of(_PART_NAMES) + ")*"
_UNIT = (
    "(?:" + _PREFIXED + _PARTS_AFTER + "|" + _one_of(_UNIT_NAMES)
    + "(?:-per-" + _one_of(_PART_NAMES) + _PARTS_AFTER + ")?)"
)


def _unit_of(written: str) -> str | None:
    """The unit a text spells, in one spelling, and None when it spells none."""
    if written in _UNIT_NAMES:
        return _UNIT_NAMES[written]
    if not re.fullmatch(_UNIT, written):
        return None
    prefixed = re.match("(" + "|".join(_PREFIX_WORDS) + ")-", written)
    letters = _PREFIX_WORDS[prefixed.group(1)] if prefixed else ""
    rest = written[prefixed.end():] if prefixed else written
    # The longest part first at each place, "per" being no unit.
    part = re.compile(r"(?P<joint>-per-|-)?(?P<part>" + _one_of(_PART_NAMES) + ")")
    pieces = [letters]
    for match in part.finditer(rest):
        joint = {None: "", "-per-": "/", "-": "\u00b7"}[match.group("joint")]
        pieces.append(joint + _PART_NAMES[match.group("part")])
    return "".join(pieces)


#: The coherent base of each unit a computed figure converts: its dimension, as the powers of the
#: base quantities (kilogram, metre, second, ampere, kelvin, bit and each currency), and its factor.
_VOLT = {"kg": 1, "m": 2, "s": -3, "A": -1}
_WATT = {"kg": 1, "m": 2, "s": -3}
_JOULE = {"kg": 1, "m": 2, "s": -2}
_PASCAL = {"kg": 1, "m": -1, "s": -2}
_BASES = {
    "V": (_VOLT, "1"), "A": ({"A": 1}, "1"), "W": (_WATT, "1"), "VA": (_WATT, "1"), "Wh": (_JOULE, "3600"),
    "Ah": ({"A": 1, "s": 1}, "3600"), "J": (_JOULE, "1"), "ohm": ({"kg": 1, "m": 2, "s": -3, "A": -2}, "1"),
    "Hz": ({"s": -1}, "1"), "F": ({"kg": -1, "m": -2, "s": 4, "A": 2}, "1"),
    "H": ({"kg": 1, "m": 2, "s": -2, "A": -2}, "1"), "s": ({"s": 1}, "1"), "bar": (_PASCAL, "100000"),
    "Pa": (_PASCAL, "1"), "m": ({"m": 1}, "1"), "g": ({"kg": 1}, "0.001"), "L": ({"m": 3}, "0.001"),
    "K": ({"K": 1}, "1"),
}
_PREFIX_FACTORS = {"p": "1e-12", "n": "1e-9", "u": "1e-6", "m": "0.001", "c": "0.01", "": "1", "k": "1000",
                   "M": "1000000", "G": "1000000000"}
_PLAIN_BASES = {
    "min": ({"s": 1}, "60"), "h": ({"s": 1}, "3600"), "day": ({"s": 1}, "86400"), "week": ({"s": 1}, "604800"),
    "%": ({}, "0.01"), "permille": ({}, "0.001"), "ppm": ({}, "0.000001"), "bit": ({"bit": 1}, "1"),
    "byte": ({"bit": 1}, "8"), "bit/s": ({"bit": 1, "s": -1}, "1"), "kbit/s": ({"bit": 1, "s": -1}, "1000"),
    "Mbit/s": ({"bit": 1, "s": -1}, "1000000"), "psi": (_PASCAL, "6894.757293168"), "mm2": ({"m": 2}, "0.000001"),
    "A2s": ({"A": 2, "s": 1}, "1"), "Nm": (_JOULE, "1"), "inch": ({"m": 1}, "0.0254"), "mil": ({"m": 1}, "0.0000254"),
    **{currency: ({currency: 1}, "1") for currency in ("USD", "AUD", "EUR", "GBP")},
}
#: The units whose zero is not the quantity's zero: an interval of temperature is written in kelvin.
OFFSET_UNITS = ("degC", "degF")


def _scales() -> dict[str, tuple[tuple, Decimal]]:
    found = {}
    for base, prefixes, _, _ in _FAMILIES:
        dimension, factor = _BASES[base]
        for prefix in prefixes:
            found[prefix + base] = (dimension, Decimal(factor) * Decimal(_PREFIX_FACTORS[prefix]))
    for unit, (dimension, factor) in _PLAIN_BASES.items():
        found[unit] = (dimension, Decimal(factor))
    return {unit: (tuple(sorted(d.items())), factor) for unit, (d, factor) in found.items()}


_UNIT_SCALES = _scales()


def _combined(left: tuple, right: tuple, sign: int) -> tuple:
    """The dimension of a product (sign 1) or quotient (sign -1) of two dimensions."""
    powers = dict(left)
    for quantity, power in right:
        powers[quantity] = powers.get(quantity, 0) + sign * power
    return tuple(sorted((quantity, power) for quantity, power in powers.items() if power))


def scale(unit: str) -> tuple[tuple, Decimal] | None:
    """The dimension and coherent-base factor of a unit in its one spelling, a compound written with
    "/" and "\u00b7" among them, and None when the generator converts no such unit."""
    if unit in _UNIT_SCALES:
        return _UNIT_SCALES[unit]
    for joint, sign in (("/", -1), ("\u00b7", 1)):
        if joint in unit:
            left, _, right = unit.rpartition(joint)
            first, second = scale(left), scale(right)
            if first is None or second is None:
                return None
            return _combined(first[0], second[0], sign), first[1] * (second[1] if sign == 1 else 1 / second[1])
    return None


def unit_spelt(written: str) -> str | None:
    """The one spelling of a unit a computation states: a unit the figures are written in, or two of
    them parted by "/" (K/\u03a9). None when it is neither."""
    unit = _unit_of(written)
    if unit is not None:
        return unit
    left, slash, right = written.partition("/")
    if slash and _unit_of(left) is not None and _unit_of(right) is not None:
        return f"{_unit_of(left)}/{_unit_of(right)}"
    return None


def styled(number: Decimal, places: int) -> str:
    """A number rounded half away from zero to its places, in the record's number style: its places kept,
    trailing zeros included, and an integer part of five digits or more grouped in threes by a space."""
    rounded = number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    sign, digits = ("-", f"{-rounded:f}") if rounded < 0 else ("", f"{rounded:f}")
    whole, point, fraction = digits.partition(".")
    if len(whole) >= 5:
        whole = " ".join(whole[max(0, end - 3):end] for end in range(len(whole) % 3 or 3, len(whole) + 1, 3))
    return sign + whole + point + fraction


#: The spaces a number is written with besides the plain one: no-break, narrow
#: no-break, figure and thin.
_SPACES = "\u00a0\u202f\u2007\u2009"
_GAP = "[ \t\r\n" + _SPACES + "]"
#: A number: its thousands parted by spaces or commas, its decimals by a point
#: or a comma, or nothing before its point.
_NUMBER = (
    r"(?:(?:\d{1,3}(?:[ " + _SPACES + r"]\d{3})+(?!\d)|\d+(?:,\d{3}(?!\d))*)(?:[.,]\d+)?"
    r"|(?<![A-Za-z_])\.\d+)(?:/\d+(?:[.,]\d+)?)?"
)


def _figure_pattern() -> re.Pattern:
    currency = "|".join(re.escape(c) for c in sorted(_CURRENCIES, key=len, reverse=True))
    return re.compile(
        rf"(?<![A-Za-z0-9_])(?P<currency>{currency}){_GAP}*(?P<amount>{_NUMBER})(?!\d)"
        rf"|(?P<split>(?<![A-Za-z0-9_.])\d+[VkRM]\d+)(?![A-Za-z0-9_])"
        rf"|(?<![\d.])(?P<number>{_NUMBER})"
        rf"(?:(?:{_GAP}{{0,3}}|-)(?P<unit>{_UNIT})|(?P<short>[kM])(?![A-Za-z0-9_])"
        # A spaced k is kilohms, as a resistor is named in passing.
        rf"|[ {_SPACES}](?P<spaced>k)(?![A-Za-z0-9_\-/\u03a9\u2126])"
        # A bare C is degrees only apart from its number and joined to nothing.
        rf"|(?P<celsius>[ {_SPACES}]C(?![A-Za-z0-9_]|-[A-Za-z0-9])))?"
    )


_FIGURE = _figure_pattern()
#: The markup that is not read where it stands in a text: a line break tag, which
#: parts as a line's end does, other inline tags, emphasis and backticks.
_MARKUP = re.compile(
    r"(?P<break><br[ \t]*/?>)|</?[A-Za-z][A-Za-z0-9\-]*(?:[ \t][^<>\n]*)?/?>"
    r"|\*{2,}|_{2,}|~~|(?<![A-Za-z0-9])[*_]|[*_](?![A-Za-z0-9])|`+",
    re.IGNORECASE,
)


def _normal(number: str) -> str:
    """A number with its separators set aside: thousands joined, a decimal comma
    written as a point and a digit before a leading point. A comma parts
    thousands when exactly three digits follow it, unless a lone 0 leads it."""
    number = re.sub("[ " + _SPACES + "]", "", number)
    number = re.sub(r"(?<![\d.,])0,(?=\d)", "0.", number)
    number = re.sub(r",(?=\d{3}(?!\d))", "", number).replace(",", ".")
    return re.sub(r"(?<!\d)\.(?=\d)", "0.", number)


#: What joins a number to a following one whose unit it shares.
_RANGE = re.compile(rf"{_GAP}*(?:[-–—‒/]|to(?={_GAP})){_GAP}*")
#: Numbers that are references, not figures.
_REFERENCES = re.compile(
    r"§\s*\d+(?:\.\d+)*(?:\s*[-–]\s*\d+(?:\.\d+)*)?"
    r"|(?i:\b(?:section|table|figure|clause|appendix|chapter)s?\s+\d+(?:\.\d+)*)"
    r"|(?m:^#{1,6}\s+\d+(?:\.\d+)*\.?(?=\s+[A-Z][a-z]))"
    r"|(?i:\b(?:version|revision|release|rev\.?)\s+v?\d+(?:\.\d+)*)"
    r"|(?<![\d.])\d+(?:\.\d+){2,}"
)
_NAME_IN_BACKTICKS = re.compile(r"(?=\.?[A-Za-z_]|\S*/)\S+")
#: The characters of a word a number may be a part of.
_WORD_BEFORE = re.compile(r"[A-Za-z0-9_.\-]*\Z")


class Figure:
    """One figure of class F where it stands, with its number and its unit each in
    one spelling."""

    def __init__(self, start: int, end: int, number: str, unit: str, held: tuple[int, int]):
        self.start, self.end, self.unit = start, end, unit
        #: Where the number itself stands: what a marker must hold to bind the figure.
        self.held = held
        #: The number's digits as written, its separators set aside.
        self.number = _normal(number)
        #: Whether it is written with separators, thousands parted among them.
        self.grouped = not number.isdigit()

    @property
    def key(self) -> tuple[str, str]:
        return self.number, self.unit


def _blank(match: re.Match) -> str:
    return re.sub(r"[^\n]", "\1", match.group(0))


def _masked(text: str, records: bool) -> str:
    """A text with its URLs and backticked names blanked, and, in a CSV record, the
    commas that part its fields; every position kept."""
    text = URL.sub(_blank, text)
    for low, high in list(_backticked(text, records)):
        inside = text[low:high]
        if _NAME_IN_BACKTICKS.fullmatch(inside) and _unit_of(inside) is None:
            text = text[:low] + "\1" * (high - low) + text[high:]
    if records:
        parts = text.split('"')
        parts[::2] = [part.replace(",", "\2") for part in parts[::2]]
        text = '"'.join(parts)
    return text


def _read(text: str, records: bool) -> tuple[str, list[int]]:
    """A text as it reads: masked, without its markup, references blanked, and where
    in the text each of its characters stands."""
    text = _masked(text, records)
    pieces: list[str] = []
    places: list[int] = []
    taken = 0
    for match in _MARKUP.finditer(text):
        pieces.append(text[taken:match.start()])
        places.extend(range(taken, match.start()))
        if match.group("break"):
            pieces.append("\n")
            places.append(match.start())
        taken = match.end()
    pieces.append(text[taken:])
    places.extend(range(taken, len(text)))
    return _REFERENCES.sub(_blank, "".join(pieces)), places


def figures(text: str, records: bool = False, integers: bool = False) -> list[Figure]:
    """The figures of class F of a text, in order, and, with `integers`, the bare
    integers of three or more digits too, thousands parted or not, which carry no
    unit (None)."""
    read, places = _read(text, records)
    dates = [match.span() for match in _DATE.finditer(read)] if integers else []

    def figure(match: re.Match, number: str, unit: str, held: str) -> Figure:
        low, high = match.span(held)
        return Figure(places[match.start()], places[match.end() - 1] + 1, number, unit,
                      (places[low], places[high - 1] + 1))

    found: list[tuple[int, Figure]] = []
    bare: list[re.Match] = []
    for match in _FIGURE.finditer(read):
        start = match.start()
        word = _WORD_BEFORE.search(read, max(0, start - 60), start).group(0)
        named = word[-1:].isalpha() or word[-1:] == "_" or (
            word[:1].isalpha() and word[-1:] in ("-", ".") and (
                any(c.isdigit() for c in word) or re.match(r"0\d", read[start:start + 2]) is not None
            )
        )
        if match.group("currency"):
            unit = _CURRENCIES[match.group("currency")]
            found.append((start, figure(match, match.group("amount"), unit, "amount")))
        elif named:
            continue
        elif match.group("split"):
            whole, letter, part = re.match(r"(\d+)(\D)(\d+)", match.group("split")).groups()
            unit = {"V": "V", "k": "kohm", "R": "ohm", "M": "Mohm"}[letter]
            found.append((start, figure(match, f"{whole}.{part}", unit, "split")))
        elif match.group("unit") or match.group("short") or match.group("spaced") or match.group("celsius"):
            if match.group("unit"):
                unit = _unit_of(match.group("unit"))
            else:
                unit = {"k": "kohm", "M": "Mohm"}.get(match.group("short") or match.group("spaced"), "degC")
            found.append((start, figure(match, match.group("number"), unit, "number")))
        else:
            bare.append(match)
    # A bare number joined to a following figure shares its unit; the nearest first.
    for match in reversed(bare):
        joined = _RANGE.match(read, match.end())
        following = joined and next((f for at, f in found if at == joined.end() and f.unit), None)
        if following:
            found.append((match.start(), figure(match, match.group("number"), following.unit, "number")))
        elif integers and re.fullmatch(r"\d{3,}", _normal(match.group("number"))):
            # A whole number, its thousands parted or not, is a bare integer.
            if not any(low <= match.start() < high for low, high in dates):
                found.append((match.start(), figure(match, match.group("number"), None, "number")))
        elif re.search(r"[.,]", match.group("number")):
            found.append((match.start(), figure(match, match.group("number"), "", "number")))
    return [f for _, f in sorted(found, key=lambda entry: entry[0])]


def whole_figures(written: str) -> list[Figure]:
    """The figures a text is made of when it is one figure or a range of them, and
    none when it is anything else."""
    found = figures(written)
    if not found or found[0].start != 0 or found[-1].end != len(written):
        return []
    if any(not _RANGE.fullmatch(written, a.end, b.start) for a, b in zip(found, found[1:])):
        return []
    return found


DECLARATION = re.compile(
    r"^(?P<name>[^\s=@]+)(?:\s*=\s*(?P<value>\S+)(?:\s*~\s*(?P<spread>\S+))?"
    r"(?:\s+(?![@~])(?P<unit>\S+))?)?\s+@(?P<kind>\w+)(?:\s.*)?$"
)


class Problem(Exception):
    """A source that cannot give what a document draws from it.

    `kind` tells one failure from another for a reader of the JSON, `source` is
    the file or node it lies in, and the message names that source. `written` is
    the figure an anchor or a pin writes whether or not it holds.
    """

    def __init__(self, kind: str, source: str, message: str, written: str | None = None,
                 table: str | None = None, row: str | None = None, column: str | None = None,
                 node: str | None = None):
        super().__init__(message)
        self.kind = kind
        self.source = source
        self.message = message
        self.written = written
        #: Where in a table of the machine's record the failure lies, when it lies in one.
        self.table = table
        self.row = row
        self.column = column
        #: The graph node a pending mark names, when the failure is the mark's.
        self.node = node


@contextlib.contextmanager
def _parsing(source: str, what: str):
    """Whatever reading a source's content raises, reported as that source being malformed."""
    try:
        yield
    except Problem:
        raise
    except RecursionError:
        raise Problem(
            "source-malformed", source, f"{what} {source} is malformed: it is nested too deeply to be read"
        ) from None
    except Exception as error:
        said = " ".join(str(error).split())[:200]
        raise Problem(
            "source-malformed", source,
            f"{what} {source} is malformed: it cannot be read ({type(error).__name__}: {said})",
        ) from None


class Machine:
    """Where one machine's record lies. Another machine's folder brings its own
    templates, documents, declared configuration and controller part record."""

    def __init__(self, folder: str = DEFAULT_MACHINE):
        self.folder = posixpath.normpath(folder)
        name = posixpath.basename(self.folder)
        self.enumeration = f"{self.folder}/controller-io.md"
        #: Every generated document, the enumeration first because the others read it.
        self.documents = (
            self.enumeration,
            f"{self.folder}/component-specification.md",
            f"{self.folder}/controller-io-bom.csv",
            f"{self.folder}/control-board-electrical-requirements.csv",
        )
        #: The documents whose pending figures are held to the mark form: the enumeration, the specification
        #: and the purchase list.
        self.marked = (self.enumeration, f"{self.folder}/component-specification.md",
                       f"{self.folder}/controller-io-bom.csv")
        self.templates = f"{self.folder}/templates/"
        self.tables = f"{self.folder}/{TABLES}/"
        self.grades = f"{self.folder}/{GRADES_FILE}"
        self.reference = f"{self.folder}/reference-machine.md"
        self.part_record = f"hardware/{name}/controller-part.yaml"
        self.command = REGENERATE
        if self.folder != DEFAULT_MACHINE:
            self.command += f" -- --machine {self.folder}"
        self.register = f"{self.tables}{REGISTER}.yaml"
        self.history = f"{self.folder}/{KEPT_HISTORY}"

    def template(self, document: str) -> str:
        return self.templates + posixpath.basename(document) + ".tmpl"


class Computed:
    """A computed figure as worked out: its state (value, none or pending), what it renders as, its value in its
    unit's coherent base at its rendered value, its dimension, its grade and the inputs it names."""

    def __init__(self, state: str, text: str, base: Decimal | None = None, dims: tuple = (),
                 grade: str = "inferred", inputs: list | None = None, unit: str = "", places: int = 0):
        self.state, self.text, self.base, self.dims = state, text, base, dims
        self.grade, self.inputs, self.unit, self.places = grade, inputs or [], unit, places

    @property
    def whole(self) -> bool:
        """Whether it is a bare whole number, which may be written as its number word."""
        return self.state == "value" and not self.unit and self.places == 0


class Operand:
    """One operand of a computation at its rendered value: its state, its value in its unit's coherent base,
    its dimension, the grades and inputs it carries, any pending marks, and how it is taken."""

    def __init__(self, state: str, base: Decimal = Decimal(0), dims: tuple = (), name: str = "",
                 grades: set | None = None, inputs: list | None = None, marks: list | None = None,
                 way: str | None = None):
        self.state, self.base, self.dims, self.name = state, base, dims, name
        self.grades, self.inputs, self.marks, self.way = grades or set(), inputs or [], marks or [], way


def _dimension_text(dims: tuple) -> str:
    return " ".join(f"{quantity}^{power}" if power != 1 else quantity for quantity, power in dims) or "a bare number"


#: The currencies, each a dimension of its own.
_CURRENCY_CODES = ("USD", "AUD", "EUR", "GBP")


class Table:
    """One table of a machine's record: its head and its rows, as read."""

    def __init__(self, name: str, path: str, columns: dict[str, dict], rows: list):
        self.name = name
        self.path = path
        #: Each column's name with its kind and what it renders as when it is none.
        self.columns = columns
        self.rows = rows
        self.by_id = {}
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                self.by_id.setdefault(row["id"], row)


class Tables:
    """Every table under the machine's tables folder, read and held to the table form.

    A table that fails the form is still held, so that what draws on it reports
    its own failure; the failures of the form itself are `problems`, each naming
    the table, the row and the column.
    """

    def __init__(self, sources: "Sources"):
        self.sources = sources
        self.machine = sources.machine
        self.found: dict[str, Table] = {}
        self.problems: list[Problem] = []
        self._grades: set[str] | Problem | None = None
        self._checked: dict[str, Problem | None] = {}
        self.references: list[tuple[Table, str, str, str]] = []
        #: The inputs of inferred figures that name a dated record, to be held to the register.
        self.records: list[tuple[Table, str, str, dict]] = []
        #: The bounds a row's own figure cell states, the stepped lookups a figure cell declares, each figure
        #: read from the firmware as it renders, each computed figure or why it cannot be, the computed
        #: figures being worked out, innermost last, and each bound that no longer holds.
        self.bounds_on: dict[tuple[str, str, str], object] = {}
        self.lookups: list[tuple[tuple[str, str, str], object]] = []
        self.firmware: dict[tuple[str, str, str], str] = {}
        self.results: dict[tuple[str, str, str], "Computed | Problem"] = {}
        self._computing: list[tuple[str, str, str]] = []
        self.broken: list[dict] = []
        if self.machine.grades in sources.note_templates():
            known = self.grades()
            if isinstance(known, Problem):
                self._checked[self.machine.grades] = known
                self.problems.append(known)
        names = sources.listing(self.machine.tables, "the folder of the machine's tables")
        for name in names:
            path = self.machine.tables + name
            if name.endswith(".yaml") and not os.path.isdir(sources.full(path)):
                self.read(name[: -len(".yaml")], path)
        for table in self.found.values():
            self.check_rows(table)
        for table, row, column, reference in self.references:
            self.check_reference(table, row, column, reference)
        if REGISTER in self.found:
            self.check_register(self.found[REGISTER])
        for table, row, column, given in self.records:
            self.check_record(table, row, column, given)
        for table in self.found.values():
            self.check_orphans(table)
        self.evaluate()

    def check_orphans(self, table: Table) -> None:
        """A table that names, for each row, a channel row and the column of it that states
        the row's figure holds a row only while that cell substitutes it."""
        if table.columns.get(FIGURE_CHANNEL, {}).get("kind") != "reference" or \
                table.columns.get(FIGURE_CELL, {}).get("kind") != "text":
            return
        for row in table.rows:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                continue
            label, reference, named = row["id"], row.get(FIGURE_CHANNEL), row.get(FIGURE_CELL)
            if not isinstance(reference, str) or not isinstance(named, str):
                continue
            target_name, _, target_id = reference.partition(":")
            target = self.found.get(target_name)
            held = target.by_id.get(target_id) if target else None
            if held is None:
                continue
            if named not in target.columns:
                self.fail(table, "figure-orphan", f"it names the column {named!r}, which the table "
                          f"{target.path} does not declare for row {target_id!r}", row=label, column=FIGURE_CELL)
                continue
            cell = held.get(named)
            cell = cell.get("value") if isinstance(cell, dict) else cell
            fields = [m.group(1).split("|") for m in MARKER.finditer(cell)] if isinstance(cell, str) else []
            if not any(f[0] == "row" and f[1:3] == [table.name, label] for f in fields):
                self.fail(table, "figure-orphan", f"the {named!r} cell of row {target_id!r} of {target.path} "
                          f"does not substitute it: write {{{{row|{table.name}|{label}|COLUMN}}}} where the "
                          "cell states the figure, or delete the row", row=label, column=FIGURE_CELL)

    def fail(self, table: "Table | str", kind: str, said: str, row: str | None = None,
             column: str | None = None) -> None:
        path = table.path if isinstance(table, Table) else table
        name = table.name if isinstance(table, Table) else posixpath.basename(path).removesuffix(".yaml")
        where = f"the table {path}" + (f", row {row!r}" if row else "") + (f", column {column!r}" if column else "")
        self.problems.append(Problem(kind, path, f"{where}: {said}", table=name, row=row, column=column))

    def read(self, name: str, path: str) -> None:
        try:
            data = self.sources.mapping(path, "the table")
        except Problem as problem:
            self.problems.append(problem)
            return
        head, rows = data.get("columns"), data.get("rows")
        columns: dict[str, dict] = {}
        broken = False
        if not isinstance(head, dict) or not head:
            self.fail(path, "table-head", "its head declares no columns: it holds no `columns` mapping")
            broken = True
        else:
            for column, declared in head.items():
                spec = {"kind": declared} if isinstance(declared, str) else declared
                if column in ROW_KEYS:
                    self.fail(path, "table-head", f"the column name {column!r} is a row's own key", column=column)
                    broken = True
                elif (not isinstance(spec, dict) or spec.get("kind") not in COLUMN_KINDS
                        or not set(spec) <= {"kind", "none"} | (
                            set(COMPUTATION_KEYS) if spec.get("kind") == "computed" else set())
                        or not isinstance(spec.get("none", ""), str)):
                    self.fail(path, "table-head", f"it declares no column kind among {', '.join(COLUMN_KINDS)} "
                              "(a kind, or a mapping of a kind and the text a none renders as, and for a "
                              f"computed column its {', '.join(COMPUTATION_KEYS)})", column=str(column))
                    broken = True
                else:
                    columns[str(column)] = {"kind": spec["kind"], "none": spec.get("none", NONE_WORD)}
                    if spec["kind"] == "computed":
                        computation = {key: spec[key] for key in COMPUTATION_KEYS if key in spec}
                        columns[str(column)]["computation"] = computation or None
            broken = broken or self.computed_head(name, path, columns)
        if not isinstance(rows, list):
            self.fail(path, "table-head", "it holds no `rows` list")
            broken = True
        if broken:
            return
        self.found[name] = Table(name, path, columns, rows)

    def computed_head(self, name: str, path: str, columns: dict) -> bool:
        """The computed table's head is its one computed column, whose rows state their computations; any
        other table's computed column states its computation in the head. Whether the head fails."""
        if name == COMPUTED_TABLE:
            if list(columns) != [COMPUTED_COLUMN] or columns[COMPUTED_COLUMN]["kind"] != "computed" \
                    or columns[COMPUTED_COLUMN]["computation"]:
                self.fail(path, "table-head", f"the computed table's head is `columns: {{{COMPUTED_COLUMN}: "
                          f"computed}}`: each row states its computation in its {COMPUTED_COLUMN} cell")
                return True
            return False
        failed = False
        for column, spec in columns.items():
            if spec["kind"] == "computed" and not spec["computation"]:
                self.fail(path, "table-head", "a computed column of a table other than the computed table states "
                          "its computation in the head: operation, operands, unit and places", column=column)
                failed = True
        return failed

    def grades(self) -> "set[str] | Problem":
        """The grade names of the shared evidence-grade vocabulary, or why they cannot be read."""
        if self._grades is None:
            template = self.sources.note_templates().get(self.machine.grades)
            origin = template or self.machine.grades
            try:
                if origin == template:
                    section = self.template_grades(template)
                else:
                    section = self.sources.section(GRADES_HEADING, self.machine.grades)
            except Problem as problem:
                self._grades = problem
            else:
                names = set()
                for line in section.split("\n"):
                    if line.startswith("|"):
                        first = line.strip().strip("|").split("|")[0].strip().strip("*").strip()
                        if first and first != "Grade" and not set(first) <= set("-: "):
                            names.add(first)
                self._grades = names or Problem(
                    "source-malformed", origin,
                    f'the evidence grades section of {origin} holds no grade')
        return self._grades

    def template_grades(self, template: str) -> str:
        """The evidence grades section as the note's template holds it, so that the
        table check never depends on its own rendering: no marker may stand there."""
        written = self.sources.text(template, "the template")
        text = _live(written, keep_lines=True)
        start, section = _section(text.split("\n"), GRADES_HEADING, template, "the template")
        # The renderer expands a marker wherever it stands, so the lines are searched as written.
        for offset, line in enumerate(written.split("\n")[start:start + len(section)]):
            if "{{" in line or "}}" in line:
                raise Problem(
                    "grades-marker", template,
                    f"the template {template} holds a marker at line {start + offset + 1}, inside its "
                    f"{GRADES_HEADING} section, which the table check reads as written: write the "
                    "words and figures of that section as they stand",
                )
        return "\n".join(section)

    def check_register(self, table: Table) -> None:
        """Each row of the register declares one note outside the restatement rule: a
        dated record with its date or amendment trail, or a note another tool generates."""
        for number, row in enumerate(table.rows, 1):
            if not isinstance(row, dict):
                continue
            label = row["id"] if isinstance(row.get("id"), str) else f"#{number}"
            given = {key: row.get(key) for key in ("file", "kind", "date", "trail", "tool")}
            given = {key: value.get("value") if isinstance(value, dict) else value for key, value in given.items()}
            given = {key: value if isinstance(value, str) and value != NONE_WORD and value.strip() else None
                     for key, value in given.items()}
            written = given["file"]
            path = posixpath.normpath(posixpath.join(self.machine.folder, written)) if written else ""
            if not written or not path.startswith(self.machine.folder + "/") \
                    or not self.sources.cited(path) or not os.path.isfile(self.sources.full(path)):
                self.fail(table, "register-file", f"it names {written or 'no file'!s}, which is no file of the "
                          "machine's folder: write the note's path from that folder, or delete the row",
                          row=label, column="file")
            kind = given["kind"]
            if kind == DATED_RECORD:
                if given["date"] is None and given["trail"] is None:
                    self.fail(table, "register-undated", "a dated record carries neither a date nor an amendment "
                              "trail: write its date as YYYY-MM-DD, or say where its amendment trail is",
                              row=label, column="date")
                elif given["date"] is not None and not _is_date(given["date"]):
                    self.fail(table, "register-undated", f"its date {given['date']!r} is no date: write it as "
                              "YYYY-MM-DD", row=label, column="date")
            elif kind == GENERATED_NOTE:
                if given["tool"] is None:
                    self.fail(table, "register-tool", "a generated note names no tool: name the program that "
                              "writes it", row=label, column="tool")
            else:
                self.fail(table, "register-kind", f"its kind {kind!r} is neither {DATED_RECORD!r} nor "
                          f"{GENERATED_NOTE!r}", row=label, column="kind")

    def check_record(self, table: Table, label: str, column: str, given: dict) -> None:
        """An inferred input that is a dated record names a record of the register, with
        the section and the reading or amendment date it was taken at."""
        record = given.get("record")
        name, _, identifier = str(record).partition(":")
        register = self.found.get(REGISTER)
        held = register.by_id.get(identifier) if register and name == REGISTER else None
        kind = held.get("kind") if held else None
        if (kind.get("value") if isinstance(kind, dict) else kind) != DATED_RECORD:
            self.fail(table, "table-inputs", f"the input {record!r} names no dated record the register holds: "
                      f"write it as {REGISTER}:ROW, a row of {self.machine.register} of the kind "
                      f"{DATED_RECORD!r}", row=label, column=column)
        section = given.get("section")
        if not isinstance(section, str) or not section.strip():
            self.fail(table, "table-inputs", f"the input {record!r} names no section of the record: add "
                      "section", row=label, column=column)
        if not _is_date(given.get("date")):
            self.fail(table, "table-inputs", f"the input {record!r} names no reading or amendment date: add "
                      'date as "YYYY-MM-DD"', row=label, column=column)
        for key in sorted(set(given) - {"record", "section", "date"}, key=str):
            self.fail(table, "table-inputs", f"an input naming a dated record has no key {key!r}",
                      row=label, column=column)

    def check_rows(self, table: Table) -> None:
        seen: set[str] = set()
        for number, row in enumerate(table.rows, 1):
            if not isinstance(row, dict):
                self.fail(table, "table-row", "it is no mapping of columns", row=f"#{number}")
                continue
            identifier = row.get("id")
            label = identifier if isinstance(identifier, str) and identifier.strip() else f"#{number}"
            if not isinstance(identifier, str) or not identifier.strip():
                self.fail(table, "table-row-id", "it has no id", row=label, column="id")
            elif identifier in seen:
                self.fail(table, "table-row-id", f"it repeats the id {identifier!r}, which another row of the "
                          "table already has", row=label, column="id")
            else:
                seen.add(identifier)
            computed_table = table.name == COMPUTED_TABLE
            for column, spec in table.columns.items():
                per_row = spec["kind"] == "computed" and not computed_table
                if column not in row and not per_row:
                    self.fail(table, "table-column", "it omits a column the table declares: write none where "
                              "the row has nothing to say", row=label, column=column)
                elif column in row and per_row:
                    self.fail(table, "table-column", "it writes a computed column, which is computed from the "
                              "operands the head states: write nothing for it", row=label, column=column)
            for key in row:
                if key not in table.columns and key not in ROW_KEYS:
                    self.fail(table, "table-column", "it carries a column the table does not declare",
                              row=label, column=str(key))
            if not computed_table:
                self.check_row_provenance(table, row, label)
            elif "provenance" in row:
                self.fail(table, "table-provenance", "a computed figure's provenance is computed from its inputs, "
                          "never written: remove it", row=label, column="provenance")
            self.check_criteria(table, row, label)
            for column, spec in table.columns.items():
                if column in row and spec["kind"] != "computed":
                    self.check_cell(table, row, label, column, spec, row[column])

    def check_row_provenance(self, table: Table, row: dict, label: str) -> None:
        if "provenance" not in row:
            self.fail(table, "table-provenance", "it carries no provenance: give it one of a grade with its "
                      "basis, a decision, or a pending mark", row=label, column="provenance")
            return
        kind = self.provenance(table, label, "provenance", row["provenance"])
        if kind == "pending":
            self.fail(table, "table-provenance", "a row's provenance is a grade or a decision: a pending mark "
                      "belongs to the cell that holds no value", row=label, column="provenance")

    def check_criteria(self, table: Table, row: dict, label: str) -> None:
        if "criteria" not in row:
            return
        listed = row["criteria"]
        if not isinstance(listed, list) or not all(isinstance(item, str) for item in listed):
            self.fail(table, "table-criteria", "it lists its criteria as something other than a list of ids",
                      row=label, column="criteria")
            return
        for identifier in listed:
            self.active(table, label, "criteria", identifier, "the graph criterion")

    def active(self, table: Table, label: str, column: str, identifier: str, what: str,
               kind: str | None = None) -> None:
        try:
            data = self.sources.node(identifier)
        except Problem as problem:
            self.fail(table, "table-node", f"{what} {identifier} cannot be used: {problem.message}",
                      row=label, column=column)
            return
        if data.get("status") != "active":
            self.fail(table, "table-node", f"{what} {identifier} is not active: its status is "
                      f"{data.get('status')}", row=label, column=column)
        elif kind and data.get("type") != kind:
            self.fail(table, "table-node", f"{what} {identifier} is no {kind}: its type is {data.get('type')}",
                      row=label, column=column)

    def provenance(self, table: Table, label: str, column: str, given) -> str | None:
        """The kind of provenance a mapping states, once it states exactly one in full."""
        if isinstance(given, list):
            self.fail(table, "table-provenance", f"it carries {len(given)} provenances, and must carry exactly "
                      "one", row=label, column=column)
            return None
        if not isinstance(given, dict) or not given:
            self.fail(table, "table-provenance", "it carries no provenance: give it one of a grade with its "
                      "basis, a decision, or a pending mark", row=label, column=column)
            return None
        kinds = [kind for kind in ("grade", "decision", "pending") if kind in given]
        if len(kinds) != 1:
            self.fail(table, "table-provenance", "it carries " + ("no provenance kind" if not kinds else
                      f"more than one provenance ({', '.join(kinds)})") + ": it must carry exactly one of grade, "
                      "decision or pending", row=label, column=column)
            return None
        kind = kinds[0]
        allowed = {"grade": {"grade", "basis", "inputs"}, "decision": {"decision"}, "pending": {"pending", "node"}}
        for key in sorted(set(given) - allowed[kind]):
            self.fail(table, "table-provenance", f"a {kind} provenance has no key {key!r}",
                      row=label, column=column)
        if kind == "grade":
            self.check_grade(table, label, column, given)
        elif kind == "decision":
            named = given["decision"]
            if not isinstance(named, str) or not named.strip():
                self.fail(table, "table-provenance", "a decision provenance names no decision node",
                          row=label, column=column)
            else:
                self.active(table, label, column, named, "the decision", kind="decision")
        else:
            words, node = given["pending"], given.get("node")
            if not isinstance(words, str) or not words.strip():
                self.fail(table, "table-pending", "a pending provenance says in no words what will settle it",
                          row=label, column=column)
            if not isinstance(node, str) or not node.strip():
                self.fail(table, "table-pending", "a pending provenance names no graph node for the work",
                          row=label, column=column)
            else:
                problem = self.sources.mark_problem(node)
                if problem is not None:
                    found, said = problem
                    self.problems.append(Problem(
                        found if found == "pending-settled" else "table-node", table.path,
                        f"the table {table.path}, row {label!r}, column {column!r}: {said}",
                        table=table.name, row=label, column=column, node=node))
        return kind

    def check_grade(self, table: Table, label: str, column: str, given: dict) -> None:
        grade = given["grade"]
        known = self.grades()
        if isinstance(known, Problem):
            if self.machine.grades not in self._checked:
                self._checked[self.machine.grades] = known
                self.problems.append(known)
        elif not isinstance(grade, str) or grade not in known:
            self.fail(table, "table-grade", f"the grade {grade!r} is none of the shared evidence grades "
                      f"({', '.join(sorted(known))}) of {self.machine.grades}", row=label, column=column)
        basis = given.get("basis")
        if not isinstance(basis, str) or not basis.strip():
            self.fail(table, "table-basis", "a grade carries no basis: say where the figure was read, measured "
                      "or worked from", row=label, column=column)
        inputs = given.get("inputs")
        if grade == "inferred":
            if not isinstance(inputs, list) or not inputs or not all(
                    isinstance(item, (str, dict)) for item in inputs):
                self.fail(table, "table-inputs", "an inferred grade names no inputs: list the rows it was worked "
                          "from, each as table:row, or a dated record with its section and date",
                          row=label, column=column)
            else:
                for item in inputs:
                    if isinstance(item, dict):
                        self.records.append((table, label, column, item))
                    elif item.startswith(REGISTER + ":"):
                        self.records.append((table, label, column, {"record": item}))
                    elif item == f"{table.name}:{label}":
                        self.fail(table, "table-inputs", "an inferred grade names its own row as an input: list "
                                  "the other rows it was worked from", row=label, column=column)
                    else:
                        self.references.append((table, label, column, item))
        elif inputs is not None:
            self.fail(table, "table-inputs", "only an inferred grade names inputs", row=label, column=column)

    def check_cell(self, table: Table, row: dict, label: str, column: str, spec: dict, written) -> None:
        pending = False
        if isinstance(written, dict):
            mapping = written
            allowed = FIGURE_CELL_KEYS if spec["kind"] == "figure" else ("value", "provenance", "bold")
            for key in sorted(set(written) - set(allowed), key=str):
                self.fail(table, "table-cell", f"a cell mapping has no key {key!r}", row=label, column=column)
            if "unit" in written and not ("param" in written or "fw" in written):
                self.fail(table, "table-cell", "a cell mapping has no key 'unit' but beside param or fw, for a "
                          "figure read from the firmware: write the unit in the value", row=label, column=column)
            governed = set(written) & {"bounds", "lookup", "param", "fw"}
            if "provenance" not in written and not governed:
                self.fail(table, "table-provenance", "a cell mapping carries no provenance; a cell with none "
                          "of its own is written as its value alone", row=label, column=column)
                return
            if "provenance" in written:
                kind = self.provenance(table, label, column, written["provenance"])
                pending = kind == "pending"
                if pending:
                    if "value" in written and not self.provisional(row, written["value"]):
                        self.fail(table, "table-pending", "a pending cell holds a value: it holds none until the "
                                  "work that settles it records one, unless the row's provenance is the grade "
                                  + " or ".join(PROVISIONAL_GRADES) + " with its basis, which states the figure "
                                  "as a stand-in", row=label, column=column)
                    return
            place = (table.name, label, column)
            if "bounds" in written:
                self.bounds_on[place] = written["bounds"]
            if "lookup" in written:
                self.lookups.append((place, written["lookup"]))
            if "param" in written or "fw" in written:
                self.check_firmware_cell(table, label, column, written)
                return
            if "value" not in written:
                self.fail(table, "table-cell", "a cell mapping holds no value", row=label, column=column)
                return
            written = mapping["value"]
        if written == NONE_WORD:
            return
        kind = spec["kind"]
        if kind == "count":
            if isinstance(written, bool) or not isinstance(written, int) or written < 0:
                self.fail(table, "table-count", f"{written!r} is not a whole number", row=label, column=column)
        elif not isinstance(written, str) or not written.strip():
            self.fail(table, "table-cell", f"{written!r} is not written as text", row=label, column=column)
        elif kind == "figure":
            found = whole_figures(written)
            if not found or len(found) > 2 or not all(f.unit for f in found) or len({f.unit for f in found}) != 1:
                self.fail(table, "table-figure", f"{written!r} is not one figure with a unit the generator "
                          "knows, nor a range of two numbers sharing one unit", row=label, column=column)
        elif kind == "reference":
            self.references.append((table, label, column, written))
        elif kind == "text":
            for match in MARKER.finditer(written):
                fields = _unprefixed(match.group(1))
                if fields[0] == "quote" and fields[1:2] == ["row"]:
                    self.fail(table, "table-text", "a text cell holds a quote-from-a-row marker, which a text "
                              "cell may not: write the figure as a row substitution", row=label, column=column)

    @staticmethod
    def provisional(row: dict, value) -> bool:
        """Whether a figure may stand beside a pending mark: a text value, in a row whose provenance is an
        inferred or project-assumption grade with its basis."""
        given = row.get("provenance")
        return (isinstance(value, str) and bool(value.strip()) and isinstance(given, dict)
                and given.get("grade") in PROVISIONAL_GRADES
                and isinstance(given.get("basis"), str) and bool(given["basis"].strip()))

    def check_firmware_cell(self, table: Table, label: str, column: str, written: dict) -> None:
        """A figure a firmware parameter declaration or a firmware line already holds is read from there, so the
        firmware stays its one owner: the cell names the declaration's value or the line, and the figure's unit."""
        named = [key for key in ("param", "fw") if key in written]
        if len(named) != 1 or "value" in written:
            self.fail(table, "table-firmware", "a figure read from the firmware names one of param or fw, and no "
                      "value", row=label, column=column)
            return
        kind = named[0]
        path, bar, name = str(written[kind]).partition("|")
        unit = written.get("unit")
        if not bar or not path.strip() or not name.strip():
            self.fail(table, "table-firmware", f"its {kind} names {written[kind]!r}: write it as FILE|"
                      + ("NAME, a declaration of firmware/params/" if kind == "param" else "SYMBOL, as the fw marker "
                         "names a firmware line"), row=label, column=column)
            return
        if not isinstance(unit, str) or _unit_of(unit) is None:
            self.fail(table, "table-firmware", f"it names no unit the generator knows ({unit!r}): write the "
                      "figure's unit as unit", row=label, column=column)
            return
        try:
            if kind == "param":
                text = self.sources.declaration(path, name)["value"]
                if text is None:
                    raise Problem("value-absent", path, f"the parameter declaration {path} gives {name} no value")
            else:
                text, _ = self.sources.symbol(path, name)
            with _parsing(path, f"{name} in the firmware"):
                number = _number(text, path, name)
        except Problem as problem:
            self.fail(table, problem.kind, f"the figure it reads from {path} cannot be read: {problem.message}",
                      row=label, column=column)
            return
        self.firmware[(table.name, label, column)] = f"{_plain(number)} {unit}"

    def figure_text(self, name: str, label: str, column: str) -> str | None:
        """What a figure cell renders as: its value, or the figure it reads from the firmware."""
        row = self.found[name].by_id.get(label) if name in self.found else None
        written = row.get(column) if row else None
        if isinstance(written, dict):
            if "param" in written or "fw" in written:
                return self.firmware.get((name, label, column))
            written = written.get("value")
        return written if isinstance(written, str) else None

    def computed_places(self) -> list[tuple[str, str, str]]:
        """Every computed figure: each row of the computed table, and each row of a table with a computed column."""
        found = []
        for name, table in self.found.items():
            for column, spec in table.columns.items():
                if spec["kind"] == "computed":
                    found += [(name, row["id"], column) for row in table.rows
                              if isinstance(row, dict) and isinstance(row.get("id"), str)]
        return found

    def evaluate(self) -> None:
        """Work out every computed figure, then judge every bound and hold every stepped lookup to its step."""
        for place in self.computed_places():
            with contextlib.suppress(Problem):
                self.result(place)
        for place in self.computed_places():
            computation = self.computation_of(place)
            if isinstance(computation, dict) and "bounds" in computation:
                self.judge(place, computation["bounds"])
        for place, bounds in self.bounds_on.items():
            self.judge(place, bounds)
        for place, reference in self.lookups:
            problem = self.lookup_problem(reference, f"the stepped lookup {':'.join(place)}")
            if problem:
                self.problems.append(Problem(problem.kind, self.found[place[0]].path, problem.message,
                                             table=place[0], row=place[1], column=place[2]))

    def computation_of(self, place: tuple[str, str, str]):
        name, label, column = place
        table = self.found[name]
        if name == COMPUTED_TABLE:
            return table.by_id[label].get(column)
        return table.columns[column]["computation"]

    def refusal(self, place: tuple[str, str, str], kind: str, said: str) -> Problem:
        """A computed figure that cannot be worked out, named by its table, row and column."""
        name, label, column = place
        table = self.found[name]
        problem = Problem(kind, table.path, f"the table {table.path}, row {label!r}, column {column!r}: the computed "
                          f"figure {':'.join(place)} {said}", table=name, row=label, column=column)
        self.problems.append(problem)
        return problem

    def result(self, place: tuple[str, str, str]) -> "Computed":
        """A computed figure, worked out once; the failure that stops it, raised wherever it is asked for."""
        if place not in self.results:
            if place in self._computing:
                cycle = self._computing[self._computing.index(place):] + [place]
                raise self.refusal(place, "computed-cycle", "is worked from itself: " + " -> ".join(
                    ":".join(step) for step in cycle) + "; name no computed figure that names it back")
            self._computing.append(place)
            try:
                self.results[place] = self.compute(place)
            except Problem as problem:
                self.results[place] = problem
            finally:
                self._computing.pop()
        found = self.results[place]
        if isinstance(found, Problem):
            raise found
        return found

    def compute(self, place: tuple[str, str, str]) -> "Computed":
        name, label, column = place
        table = self.found[name]

        def refuse(kind: str, said: str) -> Problem:
            return self.refusal(place, kind, said)

        computation = self.computation_of(place)
        if not isinstance(computation, dict) or not computation:
            raise refuse("computed-operation", "states no computation: write its operation, operands, unit and places")
        for key in sorted(set(computation) - set(COMPUTATION_KEYS), key=str):
            raise refuse("computed-operation", f"has no key {key!r}: a computation states "
                         f"{', '.join(COMPUTATION_KEYS)}")
        operation = computation.get("operation")
        if operation not in OPERATIONS:
            raise refuse("computed-operation", f"takes the operation {operation!r}, which is none of the closed "
                         f"operations ({', '.join(OPERATIONS)}): work it outside them and declare it so")
        places = computation.get("places")
        if isinstance(places, bool) or not isinstance(places, int) or places < 0:
            raise refuse("computed-places", "states no places: write places, the decimal places its result is "
                         "rounded to, as a whole number")
        written = computation.get("unit")
        if not isinstance(written, str) or not written.strip():
            raise refuse("computed-unit", f"states no unit: write its unit, or {NO_UNIT} for a bare number")
        unit = "" if written == NO_UNIT else unit_spelt(written)
        if unit in OFFSET_UNITS:
            raise refuse("computed-offset", f"is stated in {written}, an offset scale: state a temperature "
                         "difference in K")
        scaled = ((), Decimal(1)) if written == NO_UNIT else scale(unit) if unit else None
        if scaled is None:
            raise refuse("computed-unit", f"is stated in {written!r}, which is no unit the generator converts")
        operands = computation.get("operands")
        if not isinstance(operands, list) or not operands:
            raise refuse("computed-operation", "names no operands: list them under operands")
        context = None if name == COMPUTED_TABLE else (table, table.by_id[label])
        values = [self.operand(operand, context, refuse) for operand in operands]
        ways = OPERATIONS[operation]
        for value in values:
            if value.way is not None and value.way not in ways:
                raise refuse("computed-operation", f"takes an operand as {value.way!r}, and a {operation} takes "
                             + (f"each as {' or '.join(ways)}" if ways else "its operands as they are"))
        if any(value.state == NONE_WORD for value in values):
            return Computed(NONE_WORD, table.columns[column]["none"])
        marks = [mark for value in values for mark in value.marks]
        if marks:
            return Computed("pending", " and ".join(dict.fromkeys(marks)))
        dimensions = [value.dims for value in values]
        if operation == "product":
            dims, total = (), Decimal(1)
            for value in values:
                if value.way == "divide":
                    if value.base == 0:
                        raise refuse("computed-operand", f"divides by {value.name}, which is zero")
                    dims, total = _combined(dims, value.dims, -1), total / value.base
                else:
                    dims, total = _combined(dims, value.dims, 1), total * value.base
        else:
            if len(set(dimensions)) > 1:
                currencies = {quantity for dims in dimensions for quantity, _ in dims if quantity in _CURRENCY_CODES}
                if len(currencies) > 1:
                    raise refuse("computed-currency", f"takes the {operation} of {' and '.join(sorted(currencies))}, "
                                 "two currencies with no rate row between them: name a row holding the rate and "
                                 "multiply by it")
                raise refuse("computed-mixed", f"takes the {operation} of operands of different dimensions ("
                             + ", ".join(value.name for value in values) + "): each must be of one dimension")
            dims = dimensions[0]
            if operation == "sum":
                total = sum((-value.base if value.way == "subtract" else value.base for value in values), Decimal(0))
            else:
                total = max(value.base for value in values)
        if dims != scaled[0]:
            raise refuse("computed-result-unit", f"is stated in {written}, and its {operation} gives a figure of "
                         f"another dimension ({_dimension_text(dims)})")
        text = styled(total / scaled[1], places)
        rounded = Decimal(text.replace(" ", ""))
        grades = {grade for value in values for grade in value.grades}
        inputs = list(dict.fromkeys(item for value in values for item in value.inputs))
        return Computed("value", text + ("" if written == NO_UNIT else f" {written}"), rounded * scaled[1], dims,
                        "project assumption" if "project assumption" in grades else "inferred", inputs,
                        unit="" if written == NO_UNIT else written, places=places)

    def operand(self, operand, context, refuse) -> "Operand":
        """One operand of a computation, at its rendered value in its unit's coherent base."""
        forms = [key for key in ("cell", "column", "sum", "count") if isinstance(operand, dict) and key in operand]
        if not isinstance(operand, dict) or (not forms and set(operand) & {"value", "number", "figure"}):
            raise refuse("computed-literal", f"names {operand!r} as an operand, a literal: name a cell, a computed "
                         "figure, a column summed over a selection or the number of rows selected, and hold a "
                         "constant in a row with its provenance")
        if len(forms) != 1:
            raise refuse("computed-operand", f"names an operand of no one form ({operand!r}): write exactly one of "
                         "cell, column, sum or count")
        form = forms[0]
        allowed = {form, "as", "end"} | ({"through"} if form == "column" else set()) | (
            {"rows", "where"} if form in ("sum", "count") else set())
        for key in sorted(set(operand) - allowed, key=str):
            raise refuse("computed-operand", f"names an operand with the key {key!r}, which a {form} operand has not")
        end = operand.get("end")
        if end not in (None, "low", "high"):
            raise refuse("computed-operand", f"names the end {end!r} of a range: write low or high")
        if form == "cell":
            parts = str(operand["cell"]).split(":")
            if len(parts) != 3 or not all(parts):
                raise refuse("computed-missing", f"names the cell {operand['cell']!r}: write it as TABLE:ROW:COLUMN")
            value = self.cell_value(*parts, end, refuse, refuse_none=context is None)
        elif form == "column":
            if context is None:
                raise refuse("computed-operand", "names a column of its own row, and a figure of the computed table "
                             "has no row of its own: name a cell as TABLE:ROW:COLUMN")
            table, row = context
            through = operand.get("through")
            target = (table.name, row["id"])
            if through is not None:
                if table.columns.get(through, {}).get("kind") != "reference":
                    raise refuse("computed-missing", f"reaches a column through {through!r}, which is no reference "
                                 f"column of {table.path}")
                reference = row.get(through)
                if reference == NONE_WORD:
                    return Operand(NONE_WORD, name=f"{through} (none)", way=operand.get("as"))
                target = tuple(str(reference).partition(":")[::2])
            value = self.cell_value(*target, str(operand["column"]), end, refuse, refuse_none=False)
        else:
            value = self.selected(operand, form, end, refuse)
        value.way = operand.get("as")
        return value

    def selected(self, operand: dict, form: str, end, refuse) -> "Operand":
        """A column summed over a selection of a table's rows, or the number of rows selected."""
        named = str(operand[form])
        name, _, column = named.partition(":") if form == "sum" else (named, "", "")
        table = self.found.get(name)
        if table is None:
            raise refuse("computed-missing", f"names the table {name!r}, which the machine's tables folder does not "
                         "hold")
        if form == "sum" and column not in table.columns:
            raise refuse("computed-missing", f"sums the column {column!r} of {table.path}, which it does not declare")
        rows, where = operand.get("rows"), operand.get("where")
        if (rows is None) == (where is None):
            raise refuse("computed-operand", f"names no one selection of the rows of {table.path}: write rows, a "
                         "list of ids, or where, a mapping of a text column to the value it holds")
        if rows is not None:
            if not isinstance(rows, list) or not rows:
                raise refuse("computed-operand", "selects by rows written as no list of ids")
            for identifier in rows:
                if identifier not in table.by_id:
                    raise refuse("computed-missing", f"selects the row {identifier!r} of {table.path}, which it "
                                 "does not hold")
            chosen = [table.by_id[identifier] for identifier in dict.fromkeys(rows)]
        else:
            if not isinstance(where, dict) or not where:
                raise refuse("computed-operand", "selects by where written as no mapping of a column to a value")
            for key in where:
                if table.columns.get(key, {}).get("kind") != "text":
                    raise refuse("computed-missing", f"selects by the column {key!r}, which is no text column of "
                                 f"{table.path}")
            wanted = {key: [str(v) for v in (value if isinstance(value, list) else [value])]
                      for key, value in where.items()}
            chosen = [row for row in table.rows if isinstance(row, dict) and all(
                str(row.get(key)) in values for key, values in wanted.items())]
        if not chosen:
            raise refuse("computed-missing", f"selects no row of {table.path}")
        inputs = [f"{name}:{row['id']}" for row in chosen]
        if form == "count":
            return Operand("value", Decimal(len(chosen)), (), name=f"the number of rows selected of {table.path}",
                           inputs=inputs)
        values = [self.cell_value(name, row["id"], column, end, refuse, refuse_none=True, selection=True)
                  for row in chosen]
        marks = [mark for value in values for mark in value.marks]
        if marks:
            return Operand("pending", marks=marks, name=named)
        if len({value.dims for value in values}) > 1:
            raise refuse("computed-mixed", f"sums {named} over rows of different dimensions")
        return Operand("value", sum((value.base for value in values), Decimal(0)), values[0].dims,
                       name=f"the sum of {named}", grades={g for value in values for g in value.grades},
                       inputs=list(dict.fromkeys(item for value in values for item in value.inputs)))

    def cell_value(self, name: str, label: str, column: str, end, refuse, refuse_none: bool,
                   selection: bool = False) -> "Operand":
        """A cell named as an operand, at its rendered value: a count, a figure or a computed figure."""
        table = self.found.get(name)
        if table is None:
            raise refuse("computed-missing", f"names the table {name!r}, which the machine's tables folder does not "
                         "hold")
        row = table.by_id.get(label)
        if row is None:
            raise refuse("computed-missing", f"names the row {label!r} of {table.path}, which it does not hold")
        if column not in table.columns:
            raise refuse("computed-missing", f"names the column {column!r} of {table.path}, which it does not "
                         "declare")
        reference, named = f"{name}:{label}", f"{name}:{label}:{column}"
        kind = table.columns[column]["kind"]
        if kind == "computed":
            inner = self.result((name, label, column))
            if inner.state == NONE_WORD:
                return self.none(named, refuse, refuse_none, selection)
            if inner.state == "pending":
                return Operand("pending", marks=[inner.text], name=named)
            return Operand("value", inner.base, inner.dims, name=named, grades={inner.grade},
                           inputs=[reference] + [item for item in inner.inputs if not ":" in item])
        written = row.get(column)
        provenance = row.get("provenance")
        if isinstance(written, dict):
            given = written.get("provenance")
            if isinstance(given, dict) and "pending" in given:
                return Operand("pending", marks=[f"pending ({given.get('pending')}; `{given.get('node')}`)"],
                               name=named)
            provenance = given if isinstance(given, dict) else provenance
            written = self.figure_text(name, label, column) if kind == "figure" else written.get("value")
            if written is None:
                raise refuse("computed-operand", f"names {named}, whose figure cannot be read")
        if written == NONE_WORD:
            return self.none(named, refuse, refuse_none, selection)
        grade = provenance.get("grade") if isinstance(provenance, dict) else None
        decision = provenance.get("decision") if isinstance(provenance, dict) else None
        inputs = [reference] + ([decision] if isinstance(decision, str) else [])
        if kind == "count" and isinstance(written, int) and not isinstance(written, bool):
            return Operand("value", Decimal(written), (), name=named, grades={grade}, inputs=inputs)
        found = whole_figures(written) if kind == "figure" and isinstance(written, str) else []
        if not found:
            raise refuse("computed-operand", f"names {named}, a {kind} cell, which holds no number")
        if len(found) == 2 and end is None:
            raise refuse("computed-range", f"names {named}, which holds the range {written!r}: state the end it "
                         "takes, end: low or end: high")
        figure = found[-1] if end == "high" else found[0]
        if figure.unit in OFFSET_UNITS:
            raise refuse("computed-offset", f"names {named}, {written!r}, on an offset scale ({figure.unit}): "
                         "an operand of temperature is a difference, held in K")
        scaled = scale(figure.unit) if figure.unit else ((), Decimal(1))
        if scaled is None:
            raise refuse("computed-unit", f"names {named}, {written!r}, in a unit the generator does not convert")
        return Operand("value", Decimal(figure.number) * scaled[1], scaled[0], name=named, grades={grade},
                       inputs=inputs)

    def none(self, named: str, refuse, refuse_none: bool, selection: bool) -> "Operand":
        if refuse_none:
            raise refuse("computed-none", f"names {named}, whose cell is none: "
                         + ("a column summed over a selection" if selection else "a figure of the computed table")
                         + " refuses a cell that does not apply, so name out the rows it does not apply to by "
                         "their ids or a text column")
        return Operand(NONE_WORD, name=named)

    def bounds_of(self, place: tuple[str, str, str]):
        """The bounds a figure states, a computed figure's or a row's own figure cell's, or None."""
        if place in self.bounds_on:
            return self.bounds_on[place]
        name, label, column = place
        table = self.found.get(name)
        if table and table.columns.get(column, {}).get("kind") == "computed" and label in table.by_id:
            computation = self.computation_of(place)
            if isinstance(computation, dict):
                return computation.get("bounds")
        return None

    def exists(self, place: tuple[str, str, str]) -> bool:
        name, label, column = place
        table = self.found.get(name)
        return bool(table and label in table.by_id and table.columns.get(column, {}).get("kind")
                    in ("figure", "computed"))

    def reaches(self, start: tuple[str, str, str], goal: tuple[str, str, str], seen: set | None = None) -> bool:
        """Whether a cell is the goal, or a computed figure worked from it through its cell operands."""
        seen = seen if seen is not None else set()
        if start == goal:
            return True
        if start in seen or not self.exists(start):
            return False
        seen.add(start)
        table = self.found[start[0]]
        if table.columns.get(start[2], {}).get("kind") != "computed":
            return False
        computation = self.computation_of(start)
        operands = computation.get("operands") if isinstance(computation, dict) else None
        for operand in operands if isinstance(operands, list) else []:
            parts = tuple(str(operand["cell"]).split(":")) if isinstance(operand, dict) and "cell" in operand else ()
            if len(parts) == 3 and self.reaches(parts, goal, seen):
                return True
        return False

    def lookup_problem(self, reference, what: str) -> Problem | None:
        """Why a stepped lookup on a figure is refused: the figure is absent, or lacks a bound naming a row at an
        end of its step. None when it holds both."""
        place = tuple(str(reference).split(":"))
        if len(place) != 3 or not self.exists(place):
            return Problem("lookup-unbounded", str(reference), f"{what} is read on {reference!r}, which is no figure "
                           "of a table: write the figure it falls on as TABLE:ROW:COLUMN")
        bounds = self.bounds_of(place)
        ends = {}
        for bound in bounds if isinstance(bounds, list) else []:
            for end, target in (bound.items() if isinstance(bound, dict) else ()):
                if isinstance(target, dict) and "cell" in target:
                    ends.setdefault(end, str(target["cell"]))
        missing = [end for end in BOUND_ENDS if end not in ends]
        if missing:
            return Problem("lookup-unbounded", str(reference), f"{what} is read on {reference}, which carries no bound "
                           f"{' and no bound '.join(missing)} a row at that end of the step: give it a bound at "
                           "each end of the step the result was read for, each naming a row")
        if ends["at least"] == ends["at most"] or any(
                self.reaches(tuple(cell.split(":")), place) for cell in ends.values()
                if len(cell.split(":")) == 3):
            return Problem("lookup-unbounded", str(reference), f"{what} is read on {reference}, whose bounds do not "
                           "mark the two ends of a step: its at least and at most name two distinct rows other than "
                           "the figure itself")
        low, high = (self.end_value(ends[end]) for end in BOUND_ENDS)
        if low is not None and high is not None and low > high:
            return Problem("lookup-unbounded", str(reference), f"{what} is read on {reference}, whose at least "
                           f"({ends['at least']}) lies above its at most ({ends['at most']}): the step has no inside")
        return None

    def end_value(self, cell: str):
        """The value of a cell named as an end of a step, or None when it cannot be worked out."""
        parts = cell.split(":")
        if len(parts) != 3:
            return None
        try:
            found = self.cell_value(*parts, None, lambda kind, said: Problem(kind, "", said), refuse_none=False)
        except Problem:
            return None
        return found.base if found.state == "value" else None

    def judge(self, place: tuple[str, str, str], bounds) -> None:
        """Each bound a figure states, held against it: one that no longer holds is recorded with the figure."""
        name, label, column = place
        table = self.found[name]

        def refuse(kind: str, said: str) -> Problem:
            return self.refusal(place, kind, said)

        if not isinstance(bounds, list) or not bounds:
            refuse("computed-bound", "states its bounds as no list: write each as at least: or at most:, then zero "
                   "or an operand")
            return
        try:
            if table.columns[column]["kind"] == "computed":
                own = self.result(place)
                if own.state != "value":
                    return  # A figure that does not apply, or is pending, is not judged.
                figure = Operand("value", own.base, own.dims, name=own.text)
            else:
                figure = self.cell_value(name, label, column, None, refuse, refuse_none=False)
                if figure.state != "value":
                    return
                figure.name = self.figure_text(name, label, column) or figure.name
        except Problem:
            return  # Reported where the figure itself fails.
        context = None if name == COMPUTED_TABLE or table.columns[column]["kind"] != "computed" else (
            table, table.by_id[label])
        for bound in bounds:
            if not isinstance(bound, dict) or len(bound) != 1 or next(iter(bound)) not in BOUND_ENDS:
                refuse("computed-bound", f"states the bound {bound!r}: write each as at least: or at most:, then "
                       "zero or an operand")
                continue
            (end, target), = bound.items()
            if isinstance(target, dict) and isinstance(target.get("cell"), str) and \
                    len(target["cell"].split(":")) == 3 and self.reaches(tuple(target["cell"].split(":")), place):
                refuse("computed-bound", f"is bounded {end} {target['cell']}, which is the figure itself or is worked "
                       "from it: a bound names a figure other than the one it bounds, or it never fails")
                continue
            try:
                other = Operand("value", Decimal(0), figure.dims, name=ZERO) if target == ZERO else \
                    self.operand(target, context, refuse)
            except Problem:
                continue
            if other.state != "value":
                continue
            if other.dims != figure.dims:
                refuse("computed-bound", f"is bounded {end} {other.name}, a figure of another dimension")
                continue
            if (figure.base >= other.base) if end == "at least" else (figure.base <= other.base):
                continue
            against = ZERO if target == ZERO else other.name
            shown = self.shown(target, other)
            self.broken.append({"figure": ":".join(place), "table": name, "row": label, "column": column,
                                "value": figure.name, "bound": f"{end} {against}", "against": shown})

    def shown(self, target, other: "Operand") -> str:
        """What a bound's operand renders as, for the message that names it."""
        if isinstance(target, dict) and "cell" in target:
            parts = str(target["cell"]).split(":")
            if len(parts) == 3:
                table = self.found.get(parts[0])
                if table and table.columns.get(parts[2], {}).get("kind") == "computed":
                    with contextlib.suppress(Problem):
                        return self.result(tuple(parts)).text
                return self.figure_text(*parts) or other.name
        return ZERO if target == ZERO else other.name

    def check_reference(self, table: Table, label: str, column: str, reference: str) -> None:
        name, _, identifier = str(reference).partition(":")
        target = self.found.get(name)
        if not identifier or target is None or identifier not in target.by_id:
            self.fail(table, "table-reference", f"{reference!r} names no row of a table: write it as table:row "
                      "of a row that exists", row=label, column=column)


class Sources:
    """The files under a repository root that the documents are drawn from.

    This is the only way to the filesystem: every path whose content or existence
    is asked after is remembered in `consulted`, a folder ending in a slash, and
    that is what the listing of what the generator reads is made of.
    """

    def __init__(self, root: str, machine: Machine):
        self.root = root
        self.machine = machine
        self.consulted: set[str] = set()
        self._texts: dict[str, str] = {}
        self._nodes: dict[str, list[str]] | None = None
        self._known: set[str] | None = None
        self._passing: set[str] | None = None
        self._stated: dict[tuple[str, str], list[str]] | None = None
        self._tables: Tables | None = None
        self._note_templates: dict[str, str] | None = None
        #: Each note template as rendered, and the notes being rendered, innermost last.
        self.notes: dict[str, "Renderer"] = {}
        self._rendering: list[str] = []
        self._held: dict[tuple[str, str | None], list[tuple[str, str, str]]] | None = None

    def tables(self) -> "Tables":
        """Every table of the machine's record, read and held to the table form."""
        if self._tables is None:
            self._tables = Tables(self)
        return self._tables

    def full(self, path: str) -> str:
        return os.path.join(self.root, *path.split("/"))

    def consult(self, path: str) -> None:
        """Remember that the verdict depends on a path: a folder is remembered as
        one, so that a change to anything under it counts."""
        plain = posixpath.normpath(path).lstrip("/")
        folder = path.endswith("/") or os.path.isdir(self.full(plain))
        self.consulted.add(plain + "/" if folder else plain)

    def content(self, path: str) -> bytes:
        self.consult(path)
        with open(self.full(path), "rb") as handle:
            return handle.read()

    def folder_names(self, path: str) -> list[str]:
        """The names in a folder, none when it is not there."""
        self.consult(path)
        if not os.path.isdir(self.full(path)):
            return []
        return sorted(os.listdir(self.full(path)))

    def cited(self, path: str) -> bool:
        """Whether a path a document cites is there in the repository; one that
        leaves the repository is not, as no change to it could be told. Asking is
        remembered whether or not it is there."""
        plain = posixpath.normpath(path)
        if plain == ".." or plain.startswith(("../", "/")):
            return False
        self.consult(path)
        return os.path.exists(self.full(path))

    def occupied(self, path: str) -> bool:
        """Whether a name that is meant to be outside the repository is a path in
        it. Only one that is there is remembered: a name that is none, such as a
        vendor's, is no file of the repository, and one that appears fails the
        listing itself."""
        if not os.path.exists(self.full(path)):
            return False
        self.consult(path)
        return True

    def note_templates(self) -> dict[str, str]:
        """Each note of the machine's folder that has a template, with the template: a
        Markdown template that is no record document's renders to its own file name."""
        if self._note_templates is None:
            documents = {posixpath.basename(d) for d in self.machine.documents}
            self._note_templates = {
                f"{self.machine.folder}/{name[:-len('.tmpl')]}": self.machine.templates + name
                for name in self.listing(self.machine.templates, "the folder of the templates")
                if name.endswith(".md.tmpl") and name[:-len(".tmpl")] not in documents
            }
        return self._note_templates

    def note(self, path: str) -> "Renderer":
        """A note template rendered, once, whoever asks first."""
        if path not in self.notes:
            if path in self._rendering:
                template = self.note_templates()[path]
                raise Problem("source-malformed", template,
                              f"the template {template} is malformed: its anchors lead back to its own note")
            self._rendering.append(path)
            try:
                self.notes[path] = Renderer(self, path, None, note=True).render()
            finally:
                self._rendering.pop()
        return self.notes[path]

    def said(self, path: str) -> str:
        """What a file of the record says: a note with a template as it renders."""
        if path in self.note_templates():
            output = self.note(path).output
            if output is not None:
                return output
        return self.content(path).decode("utf-8")

    def register(self) -> dict[str, tuple[str, str | None]]:
        """Each note the register declares, with its kind and, for a generated one, its tool."""
        table = self.tables().found.get(REGISTER)
        found: dict[str, tuple[str, str | None]] = {}
        for row in table.rows if table else ():
            if not isinstance(row, dict):
                continue
            values = {key: row.get(key) for key in ("file", "kind", "tool")}
            values = {key: value.get("value") if isinstance(value, dict) else value for key, value in values.items()}
            if isinstance(values["file"], str) and values["kind"] in (DATED_RECORD, GENERATED_NOTE):
                path = posixpath.normpath(posixpath.join(self.machine.folder, values["file"]))
                found[path] = (values["kind"], values["tool"])
        return found

    def notes_on_file(self) -> list[str]:
        """Every Markdown note of the machine's folder, templated ones and any beside the
        templates included: no record document and nothing under the kept-history folder."""
        return [path for path in self.prose_files(self.machine.folder, copies=True)
                if path not in self.machine.documents and not path.startswith(self.machine.history)]

    def held(self) -> dict[tuple[str, str | None], list[tuple[str, str, str]]]:
        """Every figure a row of a table holds, with each table, row and column that holds
        it: the figures of figure cells, and the counts of three or more digits."""
        if self._held is None:
            found: dict[tuple[str, str | None], list[tuple[str, str, str]]] = {}
            for name, table in sorted(self.tables().found.items()):
                for row in table.rows:
                    if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                        continue
                    for column, spec in table.columns.items():
                        cell = row.get(column)
                        cell = cell.get("value") if isinstance(cell, dict) else cell
                        keys = []
                        if spec["kind"] == "figure":
                            cell = self.tables().figure_text(name, row["id"], column)
                        if spec["kind"] == "figure" and isinstance(cell, str) and cell != NONE_WORD:
                            keys = [figure.key for figure in figures(cell)]
                        elif spec["kind"] == "count" and type(cell) is int and cell >= 100:
                            keys = [(str(cell), None)]
                        elif spec["kind"] == "computed":
                            result = self.tables().results.get((name, row["id"], column))
                            if isinstance(result, Computed) and result.state == "value":
                                keys = [figure.key for figure in figures(result.text, integers=True)]
                        for key in dict.fromkeys(keys):
                            found.setdefault(key, []).append((name, row["id"], column))
            self._held = found
        return self._held

    def row_keys(self, reference: str) -> set[tuple[str, str | None]]:
        """The figures one row, written table:row, holds."""
        name, _, identifier = reference.partition(":")
        return {key for key, places in self.held().items() if any(p[:2] == (name, identifier) for p in places)}

    def text(self, path: str, what: str) -> str:
        """The text of a source, which must be there, readable, text and not empty. A note
        with a template is what the template renders."""
        if path.startswith(self.machine.folder + "/") and path.endswith(".md") and path in self.note_templates():
            output = self.note(path).output
            self.consult(path)
            if output is not None:
                return output
        if path not in self._texts:
            with _parsing(path, what):
                try:
                    content = self.content(path)
                except FileNotFoundError:
                    raise Problem("source-missing", path, f"{what} {path} is missing") from None
                except OSError as error:
                    raise Problem(
                        "source-unreadable", path,
                        f"{what} {path} cannot be read ({error.strerror or error})",
                    ) from None
            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError as error:
                raise Problem(
                    "source-malformed", path, f"{what} {path} is malformed: it is not UTF-8 ({error.reason})"
                ) from None
            if not text.strip():
                raise Problem("source-empty", path, f"{what} {path} is empty")
            self._texts[path] = text
        return self._texts[path]

    def mapping(self, path: str, what: str) -> dict:
        """A YAML source that holds a mapping."""
        text = self.text(path, what)
        try:
            import yaml
        except ImportError:
            raise Problem(
                "tool-missing", path,
                f"PyYAML is needed to read {what} {path} and is not installed (pip install pyyaml)",
            ) from None
        with _parsing(path, what):
            try:
                data = yaml.safe_load(text)
            except yaml.YAMLError as error:
                line = getattr(getattr(error, "problem_mark", None), "line", None)
                where = "" if line is None else f" at line {line + 1}"
                raise Problem(
                    "source-malformed", path, f"{what} {path} is malformed: it is not YAML{where}"
                ) from None
        if not isinstance(data, dict):
            raise Problem("source-malformed", path, f"{what} {path} is malformed: it holds no mapping")
        return data

    def known(self) -> set[str]:
        """Every declaration name and firmware symbol that can be cited: the keys of
        the parameter descriptions and declarations, and the #defines and .ini
        section names of the firmware files the templates cite."""
        if self._known is None:
            names: set[str] = set()
            listing = self.listing(PARAMETER_FOLDER, "the parameter folder")
            for name in listing:
                if not name.endswith(PARAMETER_FILES):
                    continue
                for line in self.text(PARAMETER_FOLDER + name, "the parameter declaration").split("\n"):
                    match = None if line.startswith("#") else DECLARATION.match(line.rstrip())
                    if match:
                        names.add(match.group("name"))
            found = {name for name in names if _distinct(name, "_-.") or len(name) >= 6}
            for path in sorted(self.cited_firmware()):
                try:
                    text = self.text(path, "the firmware source")
                except Problem:
                    continue  # The marker that cites it reports the failure.
                if path.endswith(".ini"):
                    sections = re.findall(r"(?m)^\[(.+)\]\s*$", text)
                    found.update(name for name in sections if _distinct(name, "_-.:"))
                    continue
                defined: set[str] = set()
                for _, line, _ in _active_lines(text):
                    match = re.match(r"\s*#\s*(define|undef)\s+([A-Za-z_]\w*)", line)
                    if match is None:
                        continue
                    if match.group(1) == "undef":
                        defined.discard(match.group(2))
                    elif _distinct(match.group(2), "_") or len(match.group(2)) >= 6:
                        defined.add(match.group(2))
                found.update(defined)
            self._known = found
        return self._known

    def cited_firmware(self) -> set[str]:
        """The firmware files the templates' markers cite."""
        found = set()
        texts = []
        for document in self.machine.documents:
            try:
                texts.append(self.text(self.machine.template(document), "the template"))
            except Problem:
                continue
        try:
            tables = self.tables().found.values()
        except Problem:
            tables = ()
        for table in tables:
            for row in table.rows:
                for column, spec in table.columns.items():
                    cell = row.get(column) if isinstance(row, dict) else None
                    cell = cell.get("value") if isinstance(cell, dict) else cell
                    if spec["kind"] == "text" and isinstance(cell, str):
                        texts.append(cell)
        for template in texts:
            for match in MARKER.finditer(template):
                fields = _unprefixed(match.group(1))
                if fields[0] == "pin":
                    fields = fields[2:]
                elif fields[0] == "quote" and fields[1:2] and fields[1] in QUOTED:
                    figure = QUOTED[fields[1]]
                    fields = fields[figure:figure + 4] if fields[figure:figure + 1] == ["fw"] else []
                if len(fields) == 4 and fields[0] == "fw":
                    found.add(fields[1])
        return found

    def reads_as_id(self, token: str) -> bool:
        """Whether a token that starts inside a word of capitals is an id after all:
        it is numbered, or a node has its name."""
        if re.search(r"-\d{3}(?!\d)", token):
            return True
        try:
            self.node_path(token.split(".")[0])
        except Problem:
            return False
        return True

    def prose_files(self, folder: str, copies: bool = False) -> list[str]:
        """The Markdown files under a folder of the machine's record that are
        sources: none of a generated document's name, wherever it sits, which is
        the document or an earlier copy of it, and nothing in the templates folder.
        With `copies`, every Markdown file is listed, those too."""
        machine = self.machine
        documents = {posixpath.basename(d) for d in machine.documents}
        found = []
        for name in self.listing(folder + "/", "the folder of the machine's record"):
            path = f"{folder}/{name}"
            if os.path.isdir(self.full(path)):
                if copies or path + "/" != machine.templates:
                    found.extend(self.prose_files(path, copies))
            elif name.endswith(".md") and (copies or name not in documents):
                found.append(path)
        return found

    def listing(self, folder: str, what: str) -> list[str]:
        """The names in a folder that is a source."""
        try:
            return self.folder_names(folder)
        except OSError as error:
            raise Problem(
                "source-unreadable", folder, f"{what} {folder} cannot be read ({error.strerror or error})",
            ) from None

    def stated(self) -> dict[tuple[str, str], list[str]]:
        """Every figure the machine's sources state, and each source that states
        it, the declared configuration before others."""
        if self._stated is None:
            reference = self.machine.reference
            paths = sorted(self.prose_files(self.machine.folder), key=lambda path: (path != reference, path))
            paths += [PARAMETER_FOLDER + name for name in self.listing(PARAMETER_FOLDER, "the parameter folder")
                      if name.endswith(PARAMETER_FILES)]
            paths.append(self.machine.part_record)
            found: dict[tuple[str, str], list[str]] = {}
            for path in paths:
                with _parsing(path, "the source"):
                    try:
                        text = self.said(path)
                    except FileNotFoundError:
                        continue
                    if path.endswith(".md"):
                        text = _live(text)
                    for key in {figure.key for figure in figures(text)}:
                        found.setdefault(key, []).append(path)
            self._stated = found
        return self._stated

    def node_path(self, identifier: str) -> str:
        """Where the node of an id lives, found by its file name wherever it sits.

        The search goes by name through the whole graph, which is not remembered
        as consulted: the node file it finds is, when read, and a node that is
        gone or doubled fails the listing itself."""
        if self._nodes is None:
            if not os.path.isdir(self.full(SPECS)):
                raise Problem("source-missing", SPECS, f"the requirement graph folder {SPECS} is missing")
            found: dict[str, list[str]] = {}
            for directory, folders, names in os.walk(self.full(SPECS)):
                folders.sort()
                for name in sorted(names):
                    if name.endswith(".req.yaml"):
                        relative = os.path.relpath(os.path.join(directory, name), self.root)
                        found.setdefault(name[: -len(".req.yaml")], []).append(
                            relative.replace(os.sep, "/")
                        )
            self._nodes = found
        paths = self._nodes.get(identifier, [])
        if not paths:
            raise Problem(
                "node-unresolved", identifier,
                f"the cited node id {identifier} does not resolve: no {identifier}.req.yaml under {SPECS}/",
            )
        if len(paths) > 1:
            raise Problem(
                "source-malformed", identifier,
                f"the cited node id {identifier} is malformed: it names {len(paths)} files, {', '.join(paths)}",
            )
        return paths[0]

    def node(self, identifier: str) -> dict:
        path = self.node_path(identifier)
        data = self.mapping(path, "the graph node file")
        if data.get("id") != identifier:
            raise Problem(
                "source-malformed", path,
                f"the graph node file {path} is malformed: its id is not {identifier}",
            )
        return data

    def criteria(self, identifier: str) -> list[str]:
        """The active criteria of a node: the nodes named for it with a criterion number whose own
        file says it is a criterion of it."""
        self.node_path(identifier)
        pattern = re.compile(re.escape(identifier) + r"\.C[0-9]+")
        found = []
        for name in sorted(self._nodes):
            if pattern.fullmatch(name):
                data = self.node(name)
                if data.get("type") == "criterion" and data.get("status") == "active" and any(
                        isinstance(link, dict) and link.get("type") == "criterion-of"
                        and link.get("target") == identifier for link in data.get("links") or []):
                    found.append(name)
        return found

    def passing(self) -> set[str]:
        """Every criterion that an active evidence node with a passing result satisfies, read from
        the evidence nodes' files and never from the engine."""
        if self._passing is None:
            self.consult(EVIDENCE_FOLDER)
            found: set[str] = set()
            folder = self.full(EVIDENCE_FOLDER)
            names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
            for name in names:
                if not name.endswith(".req.yaml"):
                    continue
                path = EVIDENCE_FOLDER + name
                with open(self.full(path), "rb") as handle:
                    text = handle.read().decode("utf-8", "replace")
                if "satisfies" not in text or "pass" not in text:
                    continue
                with _parsing(path, "the evidence node file"):
                    import yaml
                    try:
                        data = yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
                    except yaml.YAMLError:
                        raise Problem("source-malformed", path,
                                      f"the evidence node file {path} is malformed: it is not YAML") from None
                if not isinstance(data, dict) or data.get("status") != "active" or data.get("result") != "pass":
                    continue
                for link in data.get("links") or []:
                    if isinstance(link, dict) and link.get("type") == "satisfies" and isinstance(
                            link.get("target"), str):
                        found.add(link["target"])
            self._passing = found
        return self._passing

    def mark_problem(self, identifier: str, what: str = "the node of the work that will settle it"):
        """Why a node a pending mark names cannot stand, as its failure kind and message, or None
        when the node is an active solution, a criterion of a solution, or a criterion of a
        requirement, obligation or journey, whose work has not landed."""
        if not NODE_ID.fullmatch(identifier):
            return ("pending-node-malformed",
                    f"{what} {identifier!r} is malformed: a node id is its type's prefix, hyphenated words and, for "
                    "a criterion, .Cn")
        try:
            data = self.node(identifier)
            if data.get("status") != "active":
                return ("pending-node-inactive", f"{what} {identifier} is not active: its status is "
                        f"{data.get('status')}")
            kind = data.get("type")
            if kind == "deliverable" and data.get("category") == "solution":
                criteria = self.criteria(identifier)
                named = "solution"
            elif kind == "criterion":
                parents = [link.get("target") for link in data.get("links") or []
                           if isinstance(link, dict) and link.get("type") == "criterion-of"]
                parent = self.node(parents[0]) if parents and isinstance(parents[0], str) else {}
                if not (parent.get("type") == "deliverable" and parent.get("category") == "solution") \
                        and parent.get("type") != "requirement":
                    return ("pending-node-kind",
                            f"{what} {identifier} is a criterion of "
                            f"{parents[0] if parents else 'no node'}, which is no solution, requirement, obligation "
                            "or journey: a mark names a solution, a criterion of a solution, or a criterion of a "
                            "requirement, obligation or journey")
                criteria = [identifier]
                named = "criterion"
            else:
                return ("pending-node-kind",
                        f"{what} {identifier} is no solution and no criterion: its type is {kind}"
                        + (f" and its category {data.get('category')}" if data.get("category") else "")
                        + "; a mark names a solution, a criterion of a solution, or a criterion of a "
                        "requirement, obligation or journey")
            if criteria and all(name in self.passing() for name in criteria):
                return ("pending-settled",
                        f"{what} {identifier} has landed: " + ("its criterion has" if named == "criterion" else
                        "every active criterion of it has") + " an active evidence node with a passing result that "
                        "satisfies it, so the figure is derivable and the mark is to be ended with its value or "
                        "re-pointed, with its reason, to work that has not landed")
        except Problem as problem:
            return (problem.kind, f"{what} {identifier} cannot be used: {problem.message}")
        return None

    def declaration(self, path: str, name: str) -> dict:
        """The account of one name in a parameter description or declaration."""
        found = []
        for number, line in enumerate(self.text(path, "the parameter declaration").split("\n"), 1):
            if not line.strip() or line.startswith("#"):
                continue
            match = DECLARATION.match(line.rstrip())
            if match is None:
                raise Problem(
                    "source-malformed", path,
                    f"the parameter declaration {path} is malformed at line {number}",
                )
            if match.group("name") == name:
                found.append(match.groupdict())
        if not found:
            raise Problem("value-absent", path, f"the parameter declaration {path} declares no {name}")
        if len(found) > 1:
            raise Problem(
                "source-malformed", path,
                f"the parameter declaration {path} is malformed: it declares {name} {len(found)} times",
            )
        return found[0]

    def symbol(self, path: str, symbol: str) -> tuple[str, int]:
        """The value written for a symbol in a firmware file, and the line it is on."""
        text = self.text(path, "the firmware source")
        found: list[tuple[str, int]] = []
        if path.endswith(".ini"):
            section, _, key = symbol.rpartition(":")
            current = ""
            for number, line in enumerate(text.split("\n"), 1):
                header = re.match(r"^\[(.+)\]\s*$", line)
                if header:
                    current = header.group(1)
                    continue
                match = re.match(rf"^{re.escape(key)}\s*=\s*(.*?)\s*$", line)
                if match and current == section:
                    found.append((match.group(1), number))
        else:
            definition = re.compile(rf"^\s*#\s*define\s+{re.escape(symbol)}(?:\s+(.*?))?\s*$")
            undefinition = re.compile(rf"^\s*#\s*undef\s+{re.escape(symbol)}(?!\w)")
            for number, line, continued in _active_lines(text):
                if undefinition.match(line):
                    found.clear()
                match = definition.match(line)
                if match:
                    value = match.group(1) or ""
                    found.append((" ".join(value.split()) if continued else value, number))
        if not found or not found[0][0]:
            raise Problem("symbol-absent", path, f"the cited firmware symbol {symbol} is absent from {path}")
        if len(found) > 1:
            raise Problem(
                "source-malformed", path,
                f"the firmware source {path} is malformed for a citation: it defines {symbol} "
                f"{len(found)} times",
            )
        return found[0]

    def configuration(self) -> str:
        """The declared configuration as it now says: every reading of it starts here."""
        return _live(self.text(self.machine.reference, "the declared configuration"))

    def prose(self, path: str) -> str:
        """A prose file of the machine's record other than the declared
        configuration, as it now says."""
        return _live(self.text(path, "the prose source"))

    def section(self, name: str, path: str | None = None) -> str:
        """The text under one heading of a prose file, the declared configuration
        unless another is given, down to the next heading of its level or above."""
        if path is None or path == self.machine.reference:
            path, what = self.machine.reference, "the declared configuration"
            lines = self.configuration().split("\n")
        else:
            what = "the prose source"
            lines = self.prose(path).split("\n")
        return "\n".join(_section(lines, name, path, what)[1])

    def headings(self) -> list[str]:
        text = self.configuration()
        found = [match.strip() for match in re.findall(r"(?m)^#{1,6}\s+(.*)$", text)]
        if not found:
            raise Problem(
                "source-malformed", self.machine.reference,
                f"the declared configuration {self.machine.reference} is malformed: it holds no heading",
            )
        return found

    def fitted(self) -> list[str]:
        """The text of each bullet under the declared configuration's fitted heading."""
        text = self.configuration()
        inside = False
        found = None
        for line in text.split("\n"):
            heading = re.match(r"^(#{1,6})\s+(.*?)\s*$", line)
            if heading:
                if len(heading.group(1)) <= 2:
                    inside = heading.group(2) == FITTED_HEADING
                    if inside:
                        found = []
            elif inside and line.startswith("- "):
                found.append(line[2:])
        if found is None:
            raise Problem(
                "heading-missing", self.machine.reference,
                f'the declared configuration {self.machine.reference} has no "{FITTED_HEADING}" heading',
            )
        return found

    def part(self) -> dict:
        path = self.machine.part_record
        record = self.mapping(path, "the controller part record")
        pins = record.get("pins")

        def malformed() -> Problem:
            return Problem(
                "source-malformed", path,
                f"the controller part record {path} is malformed: it must state part, lcsc and "
                "a list of pins, each as text",
            )

        if not ({"part", "lcsc", "pins"} <= set(record) and isinstance(pins, (list, type(None)))):
            raise malformed()
        entries = [("part", record["part"]), ("lcsc", record["lcsc"])]
        entries += [(f"pins, entry {number}", pin) for number, pin in enumerate(pins or [], 1)]
        if not pins:
            entries.append(("pins", None))
        for field, value in entries:
            if value is None or (isinstance(value, str) and not value.strip()):
                raise Problem(
                    "source-empty", path,
                    f"the controller part record {path} is empty in its field {field}",
                )
            if not isinstance(value, str):
                raise malformed()
        return {"part": record["part"], "lcsc": record["lcsc"], "pins": str(len(pins))}


def _section(lines: list[str], name: str, path: str, what: str) -> tuple[int, list[str]]:
    """The lines under the one heading of a name, with the number of lines before them."""
    found: list[tuple[int, list[str]]] = []
    level = 0
    for number, line in enumerate(lines):
        heading = re.match(r"^(#{1,6})\s+(.*?)\s*$", line)
        if heading and level and len(heading.group(1)) <= level:
            level = 0
        if heading and heading.group(2) == name:
            level = len(heading.group(1))
            found.append((number + 1, []))
        elif level:
            found[-1][1].append(line)
    if len(found) != 1:
        raise Problem(
            "heading-missing", path, f'{what} {path} has {len(found)} headings "{name}", not one',
        )
    return found[0]


def _is_date(written) -> bool:
    if not isinstance(written, str) or not _DATE.fullmatch(written):
        return False
    try:
        datetime.date.fromisoformat(written)
    except ValueError:
        return False
    return True


def _distinct(name: str, punctuation: str) -> bool:
    """Whether a name is told from a word of prose by its punctuation."""
    return any(character in name for character in punctuation)


def _uncommented(line: str, inside: bool) -> tuple[str, bool]:
    """A line of C with its comments blanked, and whether a block comment is still
    open at its end."""
    kept: list[str] = []
    position = 0
    while position < len(line):
        if inside:
            end = line.find("*/", position)
            if end < 0:
                break
            position, inside = end + 2, False
            kept.append(" ")
            continue
        literal = re.compile(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'").match(line, position)
        if literal:
            kept.append(literal.group(0))
            position = literal.end()
        elif line.startswith("//", position):
            break
        elif line.startswith("/*", position):
            position, inside = position + 2, True
        else:
            kept.append(line[position])
            position += 1
    return "".join(kept), inside


def _truth(condition: str) -> bool | None:
    """Whether a condition is known: a literal 0 or 1, or an `&&` with a literal 0
    among its terms. Anything else is None, taken as possibly true."""
    terms, depth, start = [], 0, 0
    for match in re.finditer(r"[()]|&&|\|\|", condition):
        token = match.group(0)
        if token in "()":
            depth += 1 if token == "(" else -1
        elif depth == 0:
            if token == "||":
                return None
            terms.append(condition[start:match.start()])
            start = match.end()
    terms.append(condition[start:])
    literals = [re.fullmatch(r"[\s(]*([01])[uUlL]*[\s)]*", term) for term in terms]
    if any(literal and literal.group(1) == "0" for literal in literals):
        return False
    if len(terms) == 1 and literals[0]:
        return True
    return None


def _active_lines(text: str):
    """The logical lines of a C file that the preprocessor could compile, each with
    the number of the line it starts on and whether it was continued: comments
    blanked, and what a condition known to be false, or the other branch of one
    known to be true, disables left out. Any other condition is taken as possibly
    true."""
    physical = [line.rstrip("\r") for line in text.split("\n")]
    inside = False
    #: One entry per open conditional: whether what holds it is active, whether a
    #: branch known to be true has been taken, whether this branch is active.
    stack: list[list[bool]] = []
    index = 0
    while index < len(physical):
        number = index + 1
        line = physical[index]
        index += 1
        continued = False
        while line.endswith("\\") and index < len(physical):
            line = line[:-1] + physical[index]
            index += 1
            continued = True
        line, inside = _uncommented(line, inside)
        active = stack[-1][2] if stack else True
        directive = re.match(r"\s*#\s*(if|ifdef|ifndef|elif|else|endif)\b\s*(.*)", line)
        if directive is None:
            if active:
                yield number, line, continued
            continue
        word = directive.group(1)
        known = _truth(directive.group(2)) if word in ("if", "elif") else None
        if word in ("if", "ifdef", "ifndef"):
            stack.append([active, known is True, active and known is not False])
        elif stack and word == "endif":
            stack.pop()
        elif stack:
            parent, taken, _ = stack[-1]
            if word == "else":
                known = None
            stack[-1] = [parent, taken or known is True, parent and not taken and known is not False]


def _plain(number: Decimal) -> str:
    if number == number.to_integral_value():
        return str(number.quantize(Decimal(1)))
    return format(number.normalize(), "f")


def _number(text: str, source: str, what: str) -> Decimal:
    try:
        number = Decimal(re.sub(r"(?<=[\d.])[fFuUlL]+$", "", text))
    except InvalidOperation:
        number = None
    if number is None or not number.is_finite():
        raise Problem("source-malformed", source, f"{what} in {source} is malformed: {text!r} is no number")
    return number


def table_rows(document: str) -> list[dict]:
    """The rows of every table of the enumeration whose first column is Channel."""
    rows: list[dict] = []
    header: list[str] | None = None
    for line in document.split("\n"):
        if not line.startswith("|"):
            header = None
            continue
        cells = [cell.strip() for cell in line.strip()[1:-1].split("|")]
        if header is None:
            header = cells
        elif not all(set(cell) <= set("-: ") for cell in cells) and header[0] == "Channel":
            rows.append(dict(zip(header, cells)))
    return rows


def _same(written: str, value: str) -> bool:
    """Whether a pinned figure still says what its source says: the same text, or
    the same number."""
    if written == value:
        return True
    if written.lower() in NUMBER_WORDS:
        written = str(NUMBER_WORDS.index(written.lower()))
    if re.fullmatch(r"-?[\d., " + _SPACES + r"]*\d", written):
        written = _normal(written)
    try:
        return Decimal(written) == Decimal(value)
    except InvalidOperation:
        return False


_ALTERNATIVES = "|".join(NUMBER_WORDS + "thirty forty fifty sixty seventy eighty ninety".split())
_SCALES = r"(?:hundred|thousand|million|billion|dozen|score|half|halve|quarter)(?:th)?s?"
_ORDINALS = "first|second|third|fourth|fifth|sixth|seventh|eighth|ninth"
#: What makes a number word before it a fraction: hyphenated, an ordinal from the
#: third on ("one-third"; "one-second" is a count of seconds); apart, its plural.
_PARTS = r"(?:third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|[a-z]+teenth|[a-z]+tieth)"


def _counts_alone(before: str, word: str, after: str) -> bool:
    """Whether a number word between two stretches of text is a count of its own:
    not part of a longer number, scaled, negated or made an ordinal or a
    fraction, and not the "one" of "no one" and its like."""
    word = word.lower()
    if re.match(
        rf"(?:[\s\-]+(?:{_ALTERNATIVES}|{_SCALES})"
        rf"|-{_PARTS}s?|\s+{_PARTS}s"
        r"|[\s\-]+and[\s\-]+(?:a|one)[\s\-]+(?:half|quarter|third))(?![A-Za-z])",
        after, re.IGNORECASE,
    ):
        return False
    if word.endswith("ty") and re.match(rf"[\s\-]+(?:{_ORDINALS})(?![A-Za-z])", after, re.IGNORECASE):
        return False
    opening = (
        rf"(?<![A-Za-z])(?:(?:{_ALTERNATIVES}|{_SCALES})[\s\-]+|{_SCALES}[\s\-]+and[\s\-]+"
        r"|(?:minus|negative)[\s\-]+"
    )
    if word == "one":
        opening += r"|(?:no|any|every|some|the)[\s\-]*"
    return re.search(opening + r")$", before, re.IGNORECASE) is None


def _stands(text: str, figure: str, ignore_case: bool = False) -> bool:
    """Whether a figure stands in a text on its own: not part of a longer number,
    its digit groups, comma decimals, fractions and sign included, nor of a longer
    word; a number word only as a count of its own."""
    for match in re.finditer(re.escape(figure), text, re.IGNORECASE if ignore_case else 0):
        before, after = text[:match.start()], text[match.end():]
        if (figure[0].isdigit() or figure[0] == ".") and (
            re.search(r"[A-Za-z\d.]$|\d[,/\u2044]$", before)
            or re.search(r"(?<!\w)[-\u2212]$", before)
            or (re.match(r"\d{3}(?!\d)", figure)
                and re.search(r"(?<![\w.])\d{1,3}(?:[, " + _SPACES + r"]\d{3})*[, " + _SPACES + r"]$", before))
        ):
            continue
        if figure[-1].isdigit() and (
            re.match(r"[.,/\u2044]?\d|(?:st|nd|rd|th)(?![A-Za-z])", after)
            or (re.search(r"(?<![\d.])\d{1,3}$", figure) and re.match(r"[, " + _SPACES + r"]\d{3}(?!\d)", after))
        ):
            continue
        if figure[0].isalpha() and re.search(r"[A-Za-z]$", before):
            continue
        if figure[-1].isalpha() and re.match(r"[A-Za-z]", after):
            continue
        if figure.lower() in NUMBER_WORDS and not _counts_alone(before, figure, after):
            continue
        return True
    return False


def _pointed(text: str) -> str:
    """A text with each decimal comma written as a point."""
    return re.sub(r"(?<=\d),(?=\d{1,2}(?!\d))|(?:(?<![\d.,])(?<=0)),(?=\d)", ".", text)


def _holds(sentence: str, figure: str) -> bool:
    """Whether a sentence contains a figure, a count from zero to twenty in digits
    or in words."""
    if _stands(sentence, figure) or _stands(_pointed(sentence), _pointed(figure)):
        return True
    if figure.lower() in NUMBER_WORDS:
        value = str(NUMBER_WORDS.index(figure.lower()))
        return _stands(sentence, value) or _stands(sentence, figure, ignore_case=True)
    digits = [str(value) for value in range(len(NUMBER_WORDS))]
    if figure in digits:
        return _stands(sentence, NUMBER_WORDS[int(figure)], ignore_case=True)
    return False


def _blocks(text: str) -> list[str]:
    """The paragraphs, bullet texts, table rows and headings of a piece of
    Markdown, each on one line."""
    blocks: list[list[str]] = [[]]
    for line in text.split("\n"):
        item = re.match(r"\s*(?:[-*+]|\d+\.)\s+(.*)", line)
        alone = re.match(r"\s*(?:\||#{1,6}\s)", line)
        if item or alone or not line.strip():
            blocks.append([item.group(1) if item else line])
            if alone:
                blocks.append([])
        else:
            blocks[-1].append(line)
    return [" ".join(" ".join(block).split()) for block in blocks if " ".join(block).strip()]


#: Markup that may stand between a boundary and the words it opens or closes.
OPENING = r"[*_`\"'(\[]*"
CLOSING = r"[*_~`\"')\]]*"
#: What ends in a period that ends no sentence.
ABBREVIATION = r"(?<![A-Za-z])(?:approx|e\.g|i\.e|vs|cf|ca|fig|incl|resp|viz)"


#: An inline code span, within its line, or an HTML comment, whichever opens
#: first: a "<!--" a code span holds opens no comment. A backslash-escaped
#: backtick neither opens nor closes a span; it and an escaped backslash are
#: kept as they stand.
_CODE_OR_COMMENT = re.compile(
    r"(?P<code>\\[\\`]|(?:(?<!`)|(?<=\\`))(?P<run>`+)(?!`)(?:\\.|[^\\\n])*?(?<!`)(?P=run)(?!`))"
    r"|<!--[\s\S]*?(?:-->|\Z)"
)


def _live(text: str, keep_lines: bool = False) -> str:
    """A piece of Markdown without what it no longer says or never said as prose:
    fenced code, HTML comments and struck-through text, across paragraphs too.
    With keep_lines, each line of what is left stands at its number in the text."""
    def gone(replaced: str):
        return lambda match: "\n" * match.group(0).count("\n") if keep_lines else replaced

    text = re.sub(r"(?ms)^[ \t]*(`{3,}|~{3,}).*?(?:^[ \t]*\1[`~]*[ \t]*$|\Z)", gone("\n"), text)
    comment = gone("")
    text = _CODE_OR_COMMENT.sub(lambda match: match.group(0) if match.group("code") else comment(match), text)
    return re.sub(r"(?s)~~(?=\S).*?(?<=\S)~~", gone(""), text)


def _abbreviated(text: str) -> bool:
    return re.search(rf"{ABBREVIATION}$", text, re.IGNORECASE) is not None


def _occurrences(blocks: list[str], sentence: str) -> list[bool]:
    """Each place a sentence stands, and whether it is bounded there: from the start
    of a sentence, bullet text or cell to the end of one."""
    found = []
    for block in blocks:
        start = block.find(sentence)
        while start >= 0:
            before, after = block[:start], block[start + len(sentence):]
            opens = re.search(rf"(?:^|\|\s|(?P<stop>[.!?]){CLOSING}\s+){OPENING}$", before)
            if opens and opens.group("stop") == "." and _abbreviated(before[:opens.start("stop")]):
                opens = None
            closes = re.match(rf"{CLOSING}(?:$|\s*\|)", after)
            if not closes:
                stop = re.match(rf"{CLOSING}(?P<stop>[.!?]){CLOSING}(?:\s|$)", after)
                closes = stop and not (stop.group("stop") == "." and _abbreviated(sentence))
            if not closes:
                last = re.search(rf"(?:(?P<stop>[.!?]){CLOSING}|\|)$", sentence)
                closes = (
                    last and re.match(rf"{CLOSING}(?:\s|$)", after)
                    and not (last.group("stop") == "." and _abbreviated(sentence[:last.start("stop")]))
                )
            found.append(bool(opens and closes))
            start = block.find(sentence, start + 1)
    return found


def _spans_of_blocks(text: str, records: bool):
    """Where each stretch starts and ends that a backtick span cannot leave: a
    record of CSV, or a paragraph, bullet text, table row or heading of Markdown."""
    start = position = quotes = 0
    alone = False
    for line in text.splitlines(True):
        if records:
            quotes += line.count('"')
            position += len(line)
            if quotes % 2 == 0:
                yield start, position
                start = position
            continue
        blank = not line.strip(" \t\r\n>")
        if position > start and (blank or alone or OPENS_BLOCK.match(line) or STANDS_ALONE.match(line)):
            yield start, position
            start = position
        alone = bool(STANDS_ALONE.match(line))
        position += len(line)
        if blank:
            start = position
    if position > start:
        yield start, position


def _backticked(text: str, records: bool):
    """The stretches of a template read as backticked: each pair of backtick runs
    in a block, and, where a block holds an odd number of them, which pairs with
    which cannot be told, so what stands between each and the next."""
    for start, end in _spans_of_blocks(text, records):
        runs = [match.span() for match in BACKTICKS.finditer(text, start, end)]
        step = 1 if len(runs) % 2 else 2
        for opening in range(0, len(runs) - 1, step):
            yield runs[opening][1], runs[opening + 1][0]


def _unprefixed(marker: str) -> list[str]:
    """The fields of a marker as split, a quote's declaration of a coincidence or dated
    reading left out."""
    fields = marker.split("|")
    if fields[0] == "quote" and fields[1:2] in (["coincidence"], ["dated"]):
        fields = ["quote", *fields[3 if fields[1] == "coincidence" else 4:]]
    return fields


def _fields(marker: str) -> list[str]:
    """The fields of a marker, its kind first. A quote's sentence is its last
    field and keeps every "|" it holds. A coincidence's sentence is followed by
    further pairs, so a "|" it holds, as a table row's does, is written "\\|"."""
    parts = marker.split("|")
    if parts[0] == "dated":
        # The passage is the last field and keeps every "|" it holds.
        return marker.split("|", 3)
    if parts[0] == "quote" and parts[1:2] in (["coincidence"], ["dated"]):
        taken = 3 if parts[1] == "coincidence" else 4
        if len(parts) <= taken:
            return parts
        return parts[:taken] + _fields("|".join(["quote", *parts[taken:]]))[1:]
    if parts[0] == "quote":
        wanted = QUOTED.get(parts[1]) if len(parts) > 1 else None
        if wanted is not None and len(parts) > wanted + DRAWN + 1 and parts[wanted] == "fw":
            wanted += DRAWN
        if wanted is not None and len(parts) > wanted + 2:
            return parts[:wanted + 1] + ["|".join(parts[wanted + 1:])]
        return parts
    if parts[0] == "authored":
        return [part.replace("\\|", "|") for part in re.split(r"(?<!\\)\|", marker)]
    return parts


class Renderer:
    """One document rendered from its template.

    `spans` holds, for every substitution, where its value landed in the output
    and what it was drawn from; `problems` every source that failed, with the
    place in the output that relies on it where there is one. A failing anchor or
    pin leaves its figure in the output; another failing marker leaves its own
    text.
    """

    def __init__(self, sources: Sources, document: str, enumeration: str | None, note: bool = False):
        #: A prose note made a template is held to the restatement rule only.
        self.note = note
        #: Where each stretch of the output came from in the template: its start and end in
        #: the output, where it starts in the template and whether it is the template's own text.
        self.places: list[tuple[int, int, int, bool]] = []
        #: The rows each declared coincidence names, and the dated readings, by where each starts in the output.
        self.excused: dict[int, list[str]] = {}
        self.dated: dict[int, dict] = {}
        #: The failures of the restatement rule, as the report holds them.
        self.net: list[dict] = []
        self.sources = sources
        self.machine = sources.machine
        self.document = document
        self.template = self.machine.template(document)
        self.enumeration = enumeration
        self.spans: list[tuple[int, int, str, str]] = []
        #: Where a cell of a table that is text landed: what it was drawn from, but no
        #: figure it holds is bound by that, the figures inside it being judged where they stand.
        self.regions: list[tuple[int, int, str, str]] = []
        #: The text cells this document substitutes, each by its table, row and column.
        self.cells: dict[tuple[str, str, str], str] = {}
        #: Where each cell that binds no figure landed, with the cell it is.
        self.cell_places: list[tuple[int, int, dict]] = []
        #: The cells being expanded, innermost last, so that a cell naming itself is refused.
        self.stack: list[tuple[str, str, str]] = []
        #: The line of the template the marker being rendered stands on.
        self.line_at = 0
        self.problems: list[tuple[Problem, int | None]] = []
        self.output: str | None = None
        #: The sentence each figure anchored in prose is taken from, by where it
        #: starts in the output.
        self.anchors: dict[int, str] = {}
        #: Where each pinned figure starts in the output: it stands as typed.
        self.pinned: set[int] = set()
        #: The coincidences each declared figure names, by where it starts in the output.
        self.coincidences: dict[int, list[tuple[str, str]]] = {}
        #: Each judgement marker's figure with its template line, and each stepped lookup declared worked
        #: outside the closed operations, with its operand, its figure and its template line.
        self.judgements: list[tuple[tuple[str, str, str], int]] = []
        self.worked_lookups: list[tuple[tuple, str, int]] = []
        #: Where each pending mark landed in the output: its start and end.
        self.mark_places: list[tuple[int, int]] = []

    def malformed(self, said: str, kind: str = "source-malformed") -> Problem:
        return Problem(kind, self.template, f"the template {self.template} is malformed: {said}")

    def render(self) -> "Renderer":
        try:
            template = self.sources.text(self.template, "the template")
        except Problem as problem:
            self.problems.append((problem, None))
            return self
        try:
            tables = self.sources.tables()
        except Problem as problem:
            self.problems.append((problem, None))
            return self
        self.template_text = template
        self.output = self.expand(template, 0, top=True)
        self.braces(template, self.malformed)
        try:
            self.verify_restatement()
        except Problem as problem:
            self.problems.append((problem, None))
        if self.note:
            self.verify_anchored_units()
            return self
        try:
            self.verify_wording(template)
        except Problem as problem:
            self.problems.append((problem, None))
        marked = self.document in self.machine.marked
        if marked:
            self.verify_unmarked(template, self.template, f"the template {self.template}", {})
        for (table, row, column), written in self.cells.items():
            what = f"the cell of {tables.found[table].path}, row {row!r}, column {column!r}"
            try:
                self.verify_wording(written, tables.found[table].path, what)
            except Problem as problem:
                self.problems.append((problem, None))
            if marked:
                self.verify_unmarked(written, tables.found[table].path, what,
                                     {"table": table, "row": row, "column": column})
        if marked:
            self.verify_beside()
        self.verify_ids()
        self.verify_sections()
        self.verify_figures()
        self.verify_anchored_units()
        self.verify_authored()
        return self

    def braces(self, text: str, malformed) -> None:
        authored = MARKER.sub("\0", text)
        for braces, said in (("{{", "opened and not closed"), ("}}", "closed and not opened")):
            if braces in authored:
                self.problems.append((malformed(f"a marker is {said}"), None))

    def expand(self, template: str, base: int, top: bool = False) -> str:
        """Template text with every marker in it replaced by what it stands for,
        written at a place in the output that begins at `base`. A cell of a table
        is expanded the same way, in the context of the document that substitutes it."""
        pieces: list[str] = []
        length = base
        end = 0
        for match in MARKER.finditer(template):
            before = template[end:match.start()]
            pieces.append(before)
            if top:
                self.places.append((length, length + len(before), end, True))
            length += len(before)
            end = match.end()
            if top:
                self.line_at = template.count("\n", 0, match.start()) + 1
            marker = match.group(1)
            how = "span"
            try:
                if marker.split("|", 1)[0] in ("row", "rows"):
                    value, source, locator, how = self.table_marker(marker, length)
                elif marker.split("|", 1)[0] == "pending":
                    value, source, locator = self.marker_pending(marker)
                    how = "region"
                    self.mark_places.append((length, length + len(value)))
                else:
                    value, source, locator = self.substitute(marker)
                if marker.startswith("quote|"):
                    self.anchors[length] = " ".join(_fields(marker)[-1].split())
                self.declare(marker, length, len(value))
                if marker.startswith("pin|"):
                    self.pinned.add(length)
            except Problem as problem:
                self.problems.append((problem, length))
                value = match.group(0) if problem.written is None else problem.written
                source, locator = problem.source, marker
                how = "span"
            if marker.startswith("device|"):
                locator = marker
            if locator.startswith("authored "):
                named = _fields(marker)[3:]
                self.coincidences[length] = [
                    (file, " ".join(sentence.split())) for file, sentence in zip(named[::2], named[1::2])
                    if file != "row"
                ]
            if how == "span":
                self.spans.append((length, length + len(value), source, locator))
            elif how == "region":
                self.regions.append((length, length + len(value), source, locator))
            if top:
                self.places.append((length, length + len(value), match.start(), False))
            pieces.append(value)
            length += len(value)
        pieces.append(template[end:])
        if top:
            self.places.append((length, length + len(template) - end, end, True))
        return "".join(pieces)

    def declare(self, marker: str, start: int, length: int) -> None:
        """What a marker declares of the restatement rule: a coincidence with the rows it
        names, or a dated reading with its date and rows."""
        fields = _fields(marker)
        within = {"cell": self.cell(*self.stack[-1])} if self.stack else {}
        if fields[0] == "coincidence":
            self.excused[start] = fields[2].split("+")
        elif fields[0] == "authored":
            rows = [row for key, row in zip(fields[3::2], fields[4::2]) if key == "row"]
            if rows:
                self.excused[start] = [one for named in rows for one in named.split("+")]
        elif fields[0] == "quote" and fields[1] == "coincidence":
            self.excused[start] = fields[2].split("+")
        elif fields[0] == "quote" and fields[1] == "dated":
            self.dated[start] = {"line": self.line_at, "date": fields[2], "rows": fields[3].split("+"),
                                 "passage": fields[-1], "end": start + length, **within}
        elif fields[0] == "dated":
            self.dated[start] = {"line": self.line_at, "date": fields[1], "rows": fields[2].split("+"),
                                 "passage": fields[3], "end": start + length, **within}

    def cell(self, table: str, row: str, column: str) -> dict:
        return {"file": f"{self.machine.tables}{table}.yaml", "row": row, "column": column}

    def cell_at(self, position: int) -> dict | None:
        """The innermost table cell whose wording stands at a place in the output."""
        holding = [(end - start, cell) for start, end, cell in self.cell_places if start <= position < end]
        return min(holding, key=lambda entry: entry[0])[1] if holding else None

    def template_line(self, position: int) -> int:
        """The line of the template that what stands at a place in the output came from."""
        for start, end, origin, own in self.places:
            if start <= position < end:
                return self.template_text.count("\n", 0, origin + (position - start if own else 0)) + 1
        return self.template_text.count("\n") + 1

    def verify_wording(self, template: str, source: str | None = None, what: str | None = None) -> None:
        """Nothing in the template's own wording, or in the wording of a table cell it
        substitutes, cites a name or a path outside a marker."""
        source = source or self.template
        what = what or f"the template {self.template}"

        def malformed(said: str, kind: str = "source-malformed") -> Problem:
            return Problem(kind, source, f"{what} is malformed: {said}")

        def own(match: re.Match) -> str:
            kind, *fields = match.group(1).split("|")
            shown = fields[0] if kind == "device" and fields else "\0"
            # No line a marker covered reads as blank.
            return shown + "\n\0" * (match.group(0).count("\n") - shown.count("\n"))

        wording = URL.sub(lambda match: " " * len(match.group(0)), MARKER.sub(own, template))

        def line(position: int) -> int:
            return wording.count("\n", 0, position) + 1

        known = self.sources.known()
        named: list[tuple[int, int]] = []
        if known:
            longest_first = "|".join(re.escape(name) for name in sorted(known, key=lambda n: (-len(n), n)))
            for match in re.finditer(rf"(?<![A-Za-z0-9])(?:{longest_first})(?![A-Za-z0-9])", wording):
                named.append(match.span())
                self.problems.append((Problem(
                    "unmarked-citation", source,
                    f"unmarked citation in {what}: the declaration name or "
                    f"symbol {match.group(0)} stands outside a marker at line {line(match.start())}",
                ), None))

        def overlaps(start: int, end: int) -> bool:
            return any(start < high and low < end for low, high in named)

        for low, high in _backticked(wording, self.document.endswith(".csv")):
            for match in TOKEN.finditer(wording, low, high):
                shaped = NAME_SHAPE.fullmatch(match.group(0)) or (
                    MIXED_CASE.fullmatch(match.group(0))
                    and ("_" in match.group(0) or wording.startswith("()", match.end()))
                )
                if shaped and not overlaps(*match.span()):
                    named.append(match.span())
                    self.problems.append((malformed(
                        f"`{match.group(0)}` at template line {line(match.start())} is unresolved: it is "
                        "no known declaration name or firmware symbol, and a name that is not the "
                        "repository's is written with the external marker", "name-unresolved",
                    ), None))
        for match in UNMARKED_PATH.finditer(wording):
            cited = match.group(0)
            folder = cited.startswith(REPOSITORY_FOLDERS) or cited.endswith("/")
            if overlaps(*match.span()) or (not folder and NOT_A_FILE.fullmatch(cited)):
                continue
            self.problems.append((malformed(
                f"it cites {cited} without a path marker at template line {line(match.start())}"
            ), None))

    def line(self, position: int) -> int:
        return self.output.count("\n", 0, position) + 1

    def failures(self) -> list[dict]:
        """Each distinct failure of this document, with every line of it that relies on what failed."""
        found: dict[tuple[str, str, str], dict] = {}
        for problem, position in self.problems:
            entry = found.setdefault((problem.kind, problem.source, problem.message), {
                "kind": problem.kind, "document": self.document, "source": problem.source,
                "message": problem.message, "lines": [], "command": self.machine.command,
                **({"table": problem.table, "row": problem.row, "column": problem.column}
                   if problem.table else {}),
                **({"node": problem.node} if problem.node else {}),
            })
            if position is not None and self.output is not None:
                line = self.line(position)
                if line not in entry["lines"]:
                    entry["lines"].append(line)
        return list(found.values())

    def substitute(self, marker: str) -> tuple[str, str, str]:
        """The value a marker stands for, the source it came from and where in it."""
        kind, *arguments = _fields(marker)
        unknown = self.malformed(f"{{{{{marker}}}}} is no marker")
        if kind == "dated":
            return self.marker_dated(marker, *arguments)
        if kind == "quote" and arguments[:1] in (["coincidence"], ["dated"]):
            # What declares the anchor stands first; the anchor itself follows.
            taken = 2 if arguments[0] == "coincidence" else 3
            if arguments[0] == "dated":
                try:
                    self.reading(marker, arguments[1:3])
                except Problem as problem:
                    problem.written = arguments[-2] if len(arguments) > taken + 1 else None
                    raise
            elif len(arguments) < taken or not arguments[1].strip():
                raise unknown
            return self.substitute("|".join(["quote", *marker.split("|")[1 + taken:]]))
        if kind == "quote":
            wanted = QUOTED.get(arguments[0]) if arguments else None
            if wanted is not None and len(arguments) > wanted and arguments[wanted - 1] == "fw":
                wanted += DRAWN
                if len(arguments) == wanted + 1 and arguments[wanted - 2] not in DRAWABLE:
                    raise self.malformed(f"{{{{{marker}}}}} draws its figure from a firmware line's "
                                         f"{arguments[wanted - 2]}, which is no figure")
            if wanted is None or len(arguments) != wanted + 1:
                raise unknown
        elif kind == "pin":
            if len(arguments) < 2 or arguments[1] not in PINNABLE or len(arguments) - 2 not in FIELDS[arguments[1]]:
                raise unknown
            if arguments[1] == "fw" and arguments[-1] == "line":
                raise self.malformed(f"{{{{{marker}}}}} pins a line number, which is regenerated")
        elif kind == "authored":
            # A figure and its reason, then any number of file and sentence pairs.
            if len(arguments) < 2 or len(arguments) % 2:
                raise unknown
        elif kind not in FIELDS or len(arguments) not in FIELDS[kind]:
            raise unknown
        if not all(argument.strip() for argument in arguments):
            raise unknown
        return getattr(self, f"marker_{kind.replace('-', '_')}")(*arguments)

    def reading(self, marker: str, declared: list[str]) -> None:
        """Hold a dated reading to its date and the rows it was read against."""
        date = declared[0] if declared else ""
        if not _is_date(date):
            raise Problem(
                "dated-date", self.template,
                f"the dated reading at line {self.line_at} of {self.template} has no date: write it as "
                "{{dated|YYYY-MM-DD|TABLE:ROW|PASSAGE}}",
            )
        for reference in (declared[1] if len(declared) > 1 else "").split("+"):
            name, _, identifier = reference.partition(":")
            table = self.sources.tables().found.get(name)
            if table is None or identifier not in table.by_id:
                raise Problem(
                    "dated-row", self.template,
                    f"the dated reading at line {self.line_at} of {self.template} names {reference!r}, which is "
                    "no row of a table: write the row it was read against as TABLE:ROW",
                    table=name or None, row=identifier or None,
                )

    def marker_dated(self, marker: str, *arguments: str):
        """A passage kept as written: never a substitution, and outside the restatement rule."""
        passage = arguments[-1] if arguments else ""
        try:
            self.reading(marker, list(arguments[:2]))
        except Problem as problem:
            problem.written = passage
            raise
        if "{{" in passage:
            inner = re.search(r"\{\{(?:(?!\{\{|\}\}).)*(?:\}\})?", passage, re.DOTALL).group(0)
            raise Problem(
                "dated-marker", self.template,
                f"the dated reading at line {self.line_at} of {self.template} holds the marker {inner}: a "
                "passage is written as it stands, so type what was read or close the reading before the marker",
                written=passage,
            )
        if len(arguments) != 3 or not passage.strip():
            raise self.malformed(f"{{{{{marker}}}}} is no marker")
        return passage, self.template, "dated reading"

    def marker_coincidence(self, figure: str, rows: str):
        return figure, self.template, "coincidence"

    def marker_pin(self, figure: str, kind: str, *arguments: str):
        try:
            value, source, locator = getattr(self, f"marker_{kind}")(*arguments)
        except Problem as problem:
            problem.written = figure
            raise
        if not _same(figure, value):
            raise Problem(
                "pin-differs", source,
                f'the pinned figure "{figure}" no longer holds: {source} ({locator}) now gives "{value}", '
                "so what the document works out or argues from it must be read again",
                written=figure,
            )
        return figure, source, locator

    def quoted_file(self, written: str, line: int | None = None) -> str:
        """The path of the prose file a quote names, relative to the machine's folder. A
        note with a template is such a file; a record document is not."""
        path = posixpath.normpath(posixpath.join(self.machine.folder, written))
        where = f" at line {line}" if line else ""
        if written.startswith("/") or not path.startswith(self.machine.folder + "/"):
            raise self.malformed(f"a quote{where} names {written}, which is no file of the machine's folder")
        if path in self.machine.documents or path.startswith(self.machine.templates):
            raise self.malformed(
                f"a quote{where} names {written}, a generated document or a template, which is no source"
            )
        return path

    def marker_quote(self, kind: str, *arguments: str):
        drawn = QUOTED[kind] - 2
        if arguments[drawn] == "fw":
            path, symbol, field, unit = arguments[drawn + 1:drawn + 1 + DRAWN]
            number, _, _ = self.marker_fw(path, symbol, field)
            arguments = (*arguments[:drawn], f"{number} {unit}", *arguments[drawn + 1 + DRAWN:])
        if kind == "row":
            channel, column, figure, sentence = arguments
            source, locator = self.machine.enumeration, f'row "{channel}", column {column}'
            where = f"the {column} cell of row {channel!r} of {source}"
            if self.document == source:
                raise self.malformed("the enumeration cannot draw from its own rows")
            if self.note:
                raise self.malformed(
                    f"a quote at line {self.line_at} names {source}, a record document, which is no source "
                    "of a note: notes render before it"
                )
            if column == "Count":
                table = self.sources.tables().found.get(CHANNEL_TABLE)
                named = self.channel_named(table, channel) if table else None
                raise Problem(
                    "count-from-prose", self.template,
                    f"the template {self.template} reads a count from the Count cell of row {channel!r} of "
                    f"{source} at line {self.line_at}, which is a prose cell: the count marker reads the "
                    f"channel table's {COUNT_COLUMN} column"
                    + (f"; write {{{{count|{named}}}}}" if named else ""),
                    written=figure,
                )
        else:
            if kind == "file":
                written, heading, figure, sentence = arguments
                source = self.quoted_file(written, self.line_at)
            else:
                heading, figure, sentence = arguments
                source = self.machine.reference
            locator = f'section "{heading}"'
            where = f"{locator} of {source}"
        try:
            text = self.row(channel, column) if kind == "row" else self.sources.section(heading, source)
        except Problem as problem:
            problem.written = figure
            raise
        sentence = " ".join(sentence.split())
        blocks = [" ".join(text.split())] if kind == "row" else _blocks(text)
        bounded = _occurrences(blocks, sentence)
        if not bounded:
            kind, said = "anchor-absent", f"is absent from {where}"
        elif len(bounded) > 1:
            kind, said = "anchor-ambiguous", f"occurs {len(bounded)} times in {where}, not once"
        elif not bounded[0]:
            kind, said = "anchor-unbounded", f"is only part of a sentence, bullet text or cell in {where}"
        elif not _holds(sentence, figure):
            kind, said = "anchor-figure", f'in {where} does not contain the figure "{figure}"'
        else:
            return figure, source, locator
        raise Problem(kind, source, f'the anchored sentence "{sentence}" {said}', written=figure)

    def unknown_field(self, kind: str, field: str) -> Problem:
        return self.malformed(f"a {kind} marker has no field {field}")

    def marker_param(self, path: str, name: str, field: str):
        if field not in ("value", "unit", "kind", "spread", "number", "scaled", "name"):
            raise self.unknown_field("param", field)
        account = self.sources.declaration(path, name)
        wanted = "value" if field in ("number", "scaled") else field
        written = account[wanted]
        if written is None:
            raise Problem(
                "value-absent", path, f"the parameter declaration {path} gives {name} no {wanted}",
            )
        if field == "number":
            with _parsing(path, f"{name} in the parameter declaration"):
                written = _plain(_number(written, path, name))
        if field == "scaled":
            if not (account["unit"] or "").startswith("milli-"):
                raise Problem(
                    "source-malformed", path,
                    f"the parameter declaration {path} is malformed for a citation: {name} is not in a milli- unit",
                )
            with _parsing(path, f"{name} in the parameter declaration"):
                written = _plain(_number(written, path, name) / 1000)
        return written, path, f"{name} {field}"

    def marker_fw(self, path: str, symbol: str, field: str):
        if field not in ("value", "number", "hz", "line", "name", "section"):
            raise self.unknown_field("fw", field)
        if field == "section" and not (path.endswith(".ini") and ":" in symbol):
            raise self.malformed(f"only a section:key of an .ini file has a section, not {symbol} of {path}")
        written, line = self.sources.symbol(path, symbol)
        if field == "section":
            written = symbol.rpartition(":")[0]
        elif field == "name":
            written = symbol
        elif field == "line":
            written = str(line)
        elif field in ("number", "hz"):
            with _parsing(path, f"{symbol} in the firmware source"):
                number = _number(written, path, symbol)
                if field == "hz":
                    if number <= 0:
                        raise Problem("source-malformed", path, f"{symbol} in {path} is malformed: it is no period")
                    number = Decimal(1000) / number
                written = _plain(number)
        return written, path, f"{symbol} {field}"

    def marker_device(self, shown: str, leading: str | None = None):
        leading = leading or shown
        # The name ends at punctuation or the bullet's end: a longer name that
        # begins with it is another thing. A hyphen joins words unless spaced.
        named = re.compile(re.escape(leading) + r"(?=\s*$|\s*[^\w\s-]|\s+-)")
        if not any(named.match(bullet) for bullet in self.sources.fitted()):
            raise Problem(
                "device-not-fitted", self.machine.reference,
                f'the device "{leading}" is not the leading name of a bullet under "{FITTED_HEADING}" '
                f"in {self.machine.reference}",
            )
        return shown, self.machine.reference, f'device "{leading}"'

    def marker_section(self, name: str):
        heading = " ".join(name.split())
        if heading not in self.sources.headings():
            raise Problem(
                "heading-missing", self.machine.reference,
                f'{self.document} cites "§ {heading}", which is no heading of {self.machine.reference}',
            )
        return name, self.machine.reference, SECTION + heading

    def marker_part(self, field: str):
        if field not in ("part", "lcsc", "pins"):
            raise self.unknown_field("part", field)
        return self.sources.part()[field], self.machine.part_record, field

    def row(self, channel: str, column: str) -> str:
        if self.enumeration is None:
            raise Problem(
                "source-missing", self.machine.enumeration,
                f"the enumeration {self.machine.enumeration} could not be rendered, so its row {channel!r} cannot be read",
            )
        found = [row for row in table_rows(_live(self.enumeration)) if row.get("Channel", "").startswith(channel)]
        if len(found) != 1:
            raise Problem(
                "row-missing", self.machine.enumeration,
                f"the enumeration {self.machine.enumeration} has {len(found)} rows whose channel starts {channel!r}, not one",
            )
        if column not in found[0]:
            raise Problem(
                "value-absent", self.machine.enumeration,
                f"the row {channel!r} of the enumeration {self.machine.enumeration} has no column {column!r}",
            )
        return found[0][column]

    def channel_table(self) -> Table:
        found = self.sources.tables().found.get(CHANNEL_TABLE)
        if found is None:
            raise Problem(
                "table-missing", f"{self.machine.tables}{CHANNEL_TABLE}.yaml",
                f"the channel table {self.machine.tables}{CHANNEL_TABLE}.yaml is missing, so a count cannot be read",
            )
        return found

    def channel_named(self, table: Table, written: str) -> str | None:
        """The id of the one row of the channel table whose channel name starts a text."""
        names = []
        for row in table.rows:
            if isinstance(row, dict) and isinstance(row.get("channel"), str) and isinstance(row.get("id"), str):
                shown = MARKER.sub(lambda m: m.group(1).split("|")[1] if m.group(1).startswith("device|") else "",
                                   row["channel"])
                if shown.strip().startswith(written):
                    names.append(row["id"])
        return names[0] if len(names) == 1 else None

    def marker_count(self, rows: str, words: str | None = None):
        total = 0
        terms = rows.split("+")
        if not all(term.strip() for term in terms):
            raise self.malformed(f"a count marker has an empty term: {rows!r}")
        for term in terms:
            if re.fullmatch(r"\s*\d+\s*", term):
                raise Problem(
                    "count-addend", self.template,
                    f"the count marker at line {self.line_at} of {self.template} adds {term.strip()}, a literal, "
                    f"which no row counts: hold the addend in a row and add it in a row of "
                    f"{self.machine.tables}{COMPUTED_TABLE}.yaml or a computed column, substituted with "
                    f"{{{{row|TABLE|ROW|COLUMN}}}}, or declare the figure worked outside the closed operations, "
                    f"{{{{authored|FIGURE|{WORKED}WORKING}}}} ({self.machine.tables}{README}, section "
                    f'"{COMPUTED_SECTION}")',
                )
        table = self.channel_table()
        for term in terms:
            row = table.by_id.get(term)
            if row is None:
                named = self.channel_named(table, term)
                if named:
                    raise Problem(
                        "count-from-prose", self.template,
                        f"the template {self.template} reads a count from a prose cell at line {self.line_at}: "
                        f"{term!r} is a channel name, and the count marker's terms are row ids of "
                        f"{table.path}; write {{{{count|{named}}}}}",
                    )
                raise Problem(
                    "row-missing", table.path,
                    f"the table {table.path} has no row {term!r}, which the count marker at line {self.line_at} "
                    f"of {self.template} names",
                    table=table.name, row=term,
                )
            cell = row.get(COUNT_COLUMN)
            if isinstance(cell, dict):
                cell = cell.get("value")
            if isinstance(cell, bool) or not isinstance(cell, int):
                raise Problem(
                    "value-absent", table.path,
                    f"the {COUNT_COLUMN} cell of row {term!r} of the table {table.path} holds no whole number",
                    table=table.name, row=term, column=COUNT_COLUMN,
                )
            total += cell
        if words is not None:
            if words not in WORDS_FORMS:
                raise self.malformed(f"{{{{count|{rows}|{words}}}}} is no marker: its second field is {words!r}, and the only ones it takes "
                                     f"are {WORDS_FORMS_TEXT}")
            if total >= len(NUMBER_WORDS):
                raise Problem(
                    "words-range", self.template,
                    f"the template {self.template} writes the {WORDS_FIELD} field at line {self.line_at} on the "
                    f"count {total} of {rows!r}, and the number words stop at {NUMBER_WORDS[-1]}: write the "
                    "marker without the field",
                    table=table.name, row=rows, column=COUNT_COLUMN,
                )
            word = NUMBER_WORDS[total]
            return _cased(word, words), table.path, \
                f'row "{rows}", column {COUNT_COLUMN}'
        return str(total), table.path, f'row "{rows}", column {COUNT_COLUMN}'

    def found_row(self, name: str, identifier: str) -> tuple[Table, dict]:
        table = self.sources.tables().found.get(name)
        if table is None:
            path = f"{self.machine.tables}{name}.yaml"
            raise Problem(
                "table-missing", path,
                f"the table {path} is missing, which the marker at line {self.line_at} of {self.template} names",
                table=name,
            )
        row = table.by_id.get(identifier)
        if row is None:
            raise Problem(
                "row-missing", table.path,
                f"the table {table.path} has no row {identifier!r}, which the marker at line {self.line_at} "
                f"of {self.template} names",
                table=name, row=identifier,
            )
        return table, row

    def cell_of(self, table: Table, row: dict, column: str):
        """What a cell holds: its kind of content, its value or pending mark and its bold."""
        if column not in table.columns:
            raise Problem(
                "column-missing", table.path,
                f"the table {table.path} declares no column {column!r}, which the marker at line "
                f"{self.line_at} of {self.template} names",
                table=table.name, row=row.get("id"), column=column,
            )
        kind = table.columns[column]["kind"]
        if kind == "computed":
            result = self.sources.tables().result((table.name, row.get("id"), column))
            if result.state == NONE_WORD:
                return "none", table.columns[column]["none"]
            return ("pending" if result.state == "pending" else "computed"), result.text
        if column not in row:
            raise Problem(
                "value-absent", table.path,
                f"row {row.get('id')!r} of the table {table.path} holds no column {column!r}",
                table=table.name, row=row.get("id"), column=column,
            )
        written = row[column]
        bold = False
        if isinstance(written, dict):
            bold = bool(written.get("bold"))
            provenance = written.get("provenance")
            if isinstance(provenance, dict) and "pending" in provenance:
                mark = f"pending ({provenance.get('pending')}; `{provenance.get('node')}`)"
                mark = ("**pending**" + mark[len("pending"):]) if bold else mark
                held = written.get("value")
                return "pending", f"{held} {mark}" if isinstance(held, str) and held.strip() else mark
            if kind == "figure" and ("param" in written or "fw" in written):
                read = self.sources.tables().figure_text(table.name, row.get("id"), column)
                if read is None:
                    raise Problem(
                        "table-firmware", table.path,
                        f"the cell of row {row.get('id')!r}, column {column!r} of the table {table.path} reads a "
                        "figure from the firmware that cannot be read", table=table.name, row=row.get("id"),
                        column=column)
                return kind, read
            written = written.get("value")
        if written == NONE_WORD:
            return "none", table.columns[column]["none"]
        whole = isinstance(written, int) and not isinstance(written, bool) and written >= 0
        if (kind == "count" and not whole) or (kind != "count" and not isinstance(written, str)):
            raise Problem(
                "table-cell", table.path,
                f"the cell of row {row.get('id')!r}, column {column!r} of the table {table.path} holds "
                f"{written!r}, which a {kind} cell may not: write it as " +
                ("a whole number" if kind == "count" else "text"),
                table=table.name, row=row.get("id"), column=column,
            )
        return kind, written

    def cell_text(self, table: Table, row: dict, column: str, position: int):
        """A cell as it stands in this document, and how it is drawn: the text of a text
        cell is expanded here, its markers read in the context of this document."""
        kind, written = self.cell_of(table, row, column)
        locator = f'row "{row.get("id")}", column {column}'
        here = self.cell(table.name, row.get("id"), column)
        if kind == "text":
            key = (table.name, row.get("id"), column)
            if key in self.stack:
                raise Problem(
                    "table-cycle", table.path,
                    f"the cell of row {row.get('id')!r}, column {column!r} of the table {table.path} "
                    "substitutes itself",
                    table=table.name, row=row.get("id"), column=column,
                )
            self.cells[key] = written
            self.stack.append(key)
            try:
                self.braces(written, lambda said: Problem(
                    "source-malformed", table.path,
                    f"the cell of {table.path}, row {row.get('id')!r}, column {column!r} is malformed: {said}"))
                text = self.expand(written, position)
            finally:
                self.stack.pop()
            self.cell_places.append((position, position + len(text), here))
            return text, table.path, locator, "region"
        if kind == "count":
            return str(written), table.path, locator, "span"
        if kind in ("figure", "computed"):
            return written, table.path, locator, "span"
        self.cell_places.append((position, position + len(str(written)), here))
        if kind == "pending":
            self.mark_places.append((position, position + len(str(written))))
            held = row.get(column)
            if table.columns[column]["kind"] == "figure" and isinstance(held, dict) and "value" in held:
                return str(written), table.path, locator, "span"
        return str(written), table.path, locator, "region"

    def in_words(self, table: Table, row: dict, arguments: list[str], marker: str, text: str) -> str:
        """A count cell's whole number as its English number word, for the words field."""
        column = arguments[2]
        kind = table.columns[column]["kind"]
        if kind != "count" and not (kind == "computed" and self.sources.tables().result(
                (table.name, row.get("id"), column)).whole):
            raise Problem(
                "words-column", self.template,
                f"the template {self.template} writes the {WORDS_FIELD} field at line {self.line_at} on "
                f"column {column!r} of the table {table.path}, which is no count column nor a computed figure "
                "that is a bare whole number",
                table=table.name, row=row.get("id"), column=column,
            )
        if not text.isdecimal():
            raise Problem(
                "value-absent", table.path,
                f"the {column} cell of row {row.get('id')!r} of the table {table.path} holds no whole number "
                f"for the {WORDS_FIELD} field at line {self.line_at} of {self.template}",
                table=table.name, row=row.get("id"), column=column,
            )
        number = int(text)
        if number >= len(NUMBER_WORDS):
            raise Problem(
                "words-range", self.template,
                f"the template {self.template} writes the {WORDS_FIELD} field at line {self.line_at} on "
                f"{number}, the count of row {row.get('id')!r} of the table {table.path}, and the number words "
                f"stop at {NUMBER_WORDS[-1]}: write the marker without the field",
                table=table.name, row=row.get("id"), column=column,
            )
        return _cased(NUMBER_WORDS[number], arguments[3])

    def table_marker(self, marker: str, position: int):
        """What a row marker or a rows marker stands for, with where it was drawn from
        and whether its text binds the figures it holds (a figure cell) or not."""
        kind, *arguments = marker.split("|")
        if len(arguments) != (3, 4)[kind == "row" and len(arguments) == 4] or \
                not all(argument.strip() for argument in arguments):
            raise self.malformed(f"{{{{{marker}}}}} is no marker")
        if len(arguments) == 4 and arguments[3] not in WORDS_FORMS:
            raise self.malformed(f"{{{{{marker}}}}} is no marker: its fourth field is {arguments[3]!r}, and the "
                                 f"only ones a row marker takes are {WORDS_FORMS_TEXT}")
        if kind == "row":
            table, row = self.found_row(arguments[0], arguments[1])
            text, source, locator, how = self.cell_text(table, row, arguments[2], position)
            if len(arguments) == 4:
                text = self.in_words(table, row, arguments, marker, text)
            return text, source, locator, how
        table = self.sources.tables().found.get(arguments[0])
        if table is None:
            self.found_row(arguments[0], "")
        wanted = []
        for condition in arguments[1].split(";"):
            column, equals, alternatives = condition.partition("=")
            if not equals or column not in table.columns:
                raise self.malformed(f"{{{{{marker}}}}} selects by {condition!r}, which is no column=value of "
                                     f"{table.path}")
            wanted.append((column, alternatives.split(",")))
        chosen = [row for row in table.rows if isinstance(row, dict) and all(
            self.plain(table, row, column) in alternatives for column, alternatives in wanted)]
        if not chosen:
            raise Problem(
                "row-missing", table.path,
                f"the table {table.path} has no row where {arguments[1]}, which the marker at line "
                f"{self.line_at} of {self.template} selects",
                table=table.name,
            )
        lines = []
        length = position
        for row in chosen:
            opening = "| "
            line = [opening]
            length += len(opening)
            for index, group in enumerate(arguments[2].split(";")):
                if index:
                    line.append(" | ")
                    length += 3
                parts = group.split("+")
                shown = []
                for part in parts:
                    kind_of, _ = self.cell_of(table, row, part)
                    if kind_of == "none" and len(parts) > 1:
                        continue
                    if shown:
                        line.append(" ")
                        length += 1
                    text, source, locator, how = self.cell_text(table, row, part, length)
                    (self.spans if how == "span" else self.regions).append((length, length + len(text), source, locator))
                    line.append(text)
                    length += len(text)
                    shown.append(part)
            line.append(" |")
            length += 2
            lines.append("".join(line))
            length += 1
        return "\n".join(lines), table.path, f"rows where {arguments[1]}", "none"

    def plain(self, table: Table, row: dict, column: str) -> str:
        if table.columns[column]["kind"] == "computed":
            return self.cell_of(table, row, column)[1]
        written = row.get(column)
        written = written.get("value") if isinstance(written, dict) else written
        return str(written)

    def marker_path(self, shown: str, target: str | None = None):
        target = target or shown
        trailing = shown.rstrip("/")
        if not (target.rstrip("/") == trailing or target.rstrip("/").endswith("/" + trailing)):
            raise self.malformed(f"the path marker writes {shown}, which is not {target} or its trailing part")
        folder = posixpath.dirname(self.document)
        for candidate in (target, posixpath.join(folder, target)):
            if self.sources.cited(candidate):
                return shown, candidate, "cited path"
        raise Problem("path-missing", target, f"the cited path {target} does not exist")

    def marker_authored(self, figure: str, reason: str, *coincidences: str):
        try:
            self.declared(figure, reason)
        except Problem as problem:
            problem.written = figure
            raise
        return figure, self.template, f"authored {reason}"

    def marker_rests_on(self, name: str, label: str, column: str):
        """A judgement that rests on a bounded figure: it renders nothing, and names the figure so that a bound
        that stops holding names the line."""
        tables = self.sources.tables()
        place = (name, label, column)
        where = f"the judgement marker at line {self.line_at} of {self.template}"
        if not tables.exists(place):
            raise Problem("rests-on-absent", self.template,
                          f"{where} names {':'.join(place)}, which is no figure of a table: name the computed figure "
                          "or the row's figure cell the judgement rests on", table=name, row=label, column=column)
        if not tables.bounds_of(place):
            raise Problem("rests-on-unbound", self.template,
                          f"{where} names {':'.join(place)}, which carries no bound: give the figure the bound that "
                          "guards the judgement", table=name, row=label, column=column)
        self.judgements.append((place, self.line_at))
        return "", tables.found[name].path, "judgement"

    def declared(self, figure: str, reason: str) -> None:
        """Whether a text may be declared authored for a reason, as far as the text
        itself tells; what the sources state is held against it where it stands."""
        if reason in REMOVED_REASONS:
            raise Problem(
                "reason-removed", self.template,
                f'the figure "{figure}" of {self.document} is declared authored with the reason "{reason}", which '
                "is no longer one: a figure that is a sum, product or larger-of over rows is a computed figure, a "
                f"row of {self.machine.tables}{COMPUTED_TABLE}.yaml or a computed column, substituted with "
                f"{{{{row|TABLE|ROW|COLUMN}}}}; any other working is declared worked outside the closed operations, "
                f"{{{{authored|{figure}|{WORKED}WORKING}}}}, naming the working ({self.machine.tables}{README}, "
                f'section "{COMPUTED_SECTION}")',
            )
        if reason.startswith(WORKED.strip()) and not reason.startswith(WORKED):
            raise Problem(
                "reason-working", self.template,
                f'the figure "{figure}" of {self.document} is declared worked outside the closed operations and '
                f'names no working: write "{WORKED}" and what the working is',
            )
        if reason.startswith(WORKED):
            working = reason[len(WORKED):].strip()
            if not working:
                raise Problem(
                    "reason-working", self.template,
                    f'the figure "{figure}" of {self.document} is declared worked outside the closed operations and '
                    f'names no working: write "{WORKED}" and what the working is',
                )
            spaced = " ".join(working.split())
            if re.search(r"\blookups?\b", spaced, re.IGNORECASE):
                head = spaced[:len(LOOKUP)]
                operand = spaced[len(LOOKUP):].split()[0] if spaced[len(LOOKUP):].split() else ""
                if head.lower() != LOOKUP or len(operand.split(":")) != 3 or not all(operand.split(":")):
                    raise Problem(
                        "reason-working", self.template,
                        f'the figure "{figure}" of {self.document} is declared a stepped lookup and names no operand: '
                        f'write "{WORKED}{LOOKUP}TABLE:ROW:COLUMN" and what it is read in',
                    )
                working = LOOKUP + spaced[len(LOOKUP):]
            if working.startswith(LOOKUP):
                reference = working[len(LOOKUP):].split()[0] if working[len(LOOKUP):].split() else ""
                problem = self.sources.tables().lookup_problem(
                    reference, f'the stepped lookup "{figure}" of {self.document}')
                if problem:
                    raise Problem(problem.kind, self.template, problem.message)
                self.worked_lookups.append((tuple(reference.split(":")), figure, self.line_at))
        elif reason not in REASONS:
            raise Problem(
                "reason-unknown", self.template,
                f'the figure "{figure}" of {self.document} is declared authored with the reason '
                f'"{reason}", which is none of {", ".join(REASONS)} and {WORKED}WORKING',
            )
        # A bare number is a figure only by the unit it shares where it stands,
        # which is looked for once the document is rendered.
        if not whole_figures(figure) and not figure.isdecimal():
            raise self.no_figure(figure)
        if reason == "rail" and figure not in RAIL_SPELLINGS:
            raise Problem(
                "rail-not-listed", self.template,
                f'the figure "{figure}" of {self.document} is declared a supply rail and is not '
                f'one of the listed rail spellings: {", ".join(RAIL_SPELLINGS)}',
            )

    def no_figure(self, held: str) -> Problem:
        return self.malformed(
            f'the authored marker holds "{held}", which is not one figure with a unit, decimal '
            "or currency amount, nor a range of them"
        )

    def verify_anchored_units(self) -> None:
        """A figure anchored in prose is written with the unit its sentence gives
        that number, a unit written after the marker included. A number the
        sentence gives no unit is not compared."""
        if not self.anchors:
            return
        standing = figures(self.output, self.document.endswith(".csv"))
        for start, end, source, _ in self.spans:
            sentence = self.anchors.get(start)
            if sentence is None:
                continue
            said = figures(sentence)
            for figure in standing:
                if not (figure.unit and start <= figure.held[0] and figure.held[1] <= end):
                    continue
                units = {found.unit for found in said if found.number == figure.number and found.unit}
                if units and figure.unit not in units:
                    self.problems.append((Problem(
                        "anchor-unit", source,
                        f'the anchored figure "{self.output[figure.start:figure.end]}" at line '
                        f"{self.line(start)} of {self.document} is read in {figure.unit}, and its sentence "
                        f'"{sentence}" gives {figure.number} in {", ".join(sorted(units))}',
                    ), start))

    def verify_authored(self) -> None:
        """No figure declared authored, a listed rail aside, is one a source states,
        unless it names the coinciding sentence of every source that does. Its unit
        is the one it has where it stands, so that a unit or the end of a range
        written outside the marker still counts."""
        declared = [span for span in self.spans if span[3].startswith("authored ")]
        if not declared:
            return
        standing = figures(self.output, self.document.endswith(".csv"))
        for start, end, _, locator in declared:
            reason = locator.removeprefix("authored ")
            figure = self.output[start:end]
            said = f'the figure "{figure}" at line {self.line(start)} of {self.document}'
            named = self.coincidences[start]
            parts = [f for f in standing if f.start < end and start < f.end] or whole_figures(figure)
            if not parts:
                self.problems.append((self.no_figure(figure), start))
                continue
            try:
                stating = {} if reason == "rail" else self.stating(parts)
            except Problem as problem:
                self.problems.append((problem, start))
                continue
            if named and not stating:
                self.problems.append((Problem(
                    "coincidence-unneeded", self.template,
                    f"{said} is declared authored ({reason}) and names a coincidence, and no source "
                    "it is held against states it: name none",
                ), start))
                continue
            #: For each source named, the numbers its named sentences hold; None
            #: where a pair of it failed, which is reported and not doubled.
            held: dict[str, set[tuple[str, str]] | None] = {}
            for written, sentence in named:
                try:
                    source, keys = self.coincidence(said, written, sentence, stating)
                    if held.setdefault(source, set()) is not None:
                        held[source] |= keys
                except Problem as problem:
                    self.problems.append((problem, start))
                    with contextlib.suppress(Problem):
                        held[self.coincidence_path(written, stating)] = None
            for source, keys in held.items():
                for key in sorted(stating.get(source, set()) - keys) if keys is not None else ():
                    self.problems.append((Problem(
                        "figure-stated-by-source", source,
                        f"{said} is declared authored ({reason}) and no sentence named for {source} "
                        f"holds {self.spelled(parts, key)}, which that file states at "
                        f"{self.stated_at(source, key)}: name its sentence too",
                    ), start))
            unnamed = [source for source in stating if source not in held]
            if unnamed:
                self.problems.append((Problem(
                    "figure-stated-by-source", unnamed[0],
                    f"{said} is declared authored ({reason}) and {', '.join(unnamed)} "
                    f"state{'s' if len(unnamed) == 1 else ''} it: anchor it to the source that states "
                    "it, or, where what a source says is about another matter, name that sentence "
                    "as a coincidence",
                ), start))

    def stating(self, parts: list[Figure]) -> dict[str, set[tuple[str, str]]]:
        """Each source of the machine that states one of some figures, with those it
        states, the declared configuration first."""
        stated = self.sources.stated()
        found: dict[str, set[tuple[str, str]]] = {}
        for part in parts:
            for source in stated.get(part.key, ()):
                found.setdefault(source, set()).add(part.key)
        reference = self.machine.reference
        return {source: found[source] for source in sorted(found, key=lambda path: (path != reference, path))}

    def coincidence_path(self, written: str, stating: dict) -> str:
        """The path of a file a coincidence names, relative to the machine's folder:
        a prose file of that folder, or a source outside it that states the
        figure, a parameter declaration or the controller part record."""
        path = posixpath.normpath(posixpath.join(self.machine.folder, written))
        if not written.startswith("/") and path in stating and not path.startswith(self.machine.folder + "/"):
            return path
        return self.quoted_file(written)

    def spelled(self, parts: list[Figure], key: tuple[str, str]) -> str:
        """One of a figure's numbers with its unit, as a message names it."""
        number, unit = next(part.key for part in parts if part.key == key)
        return f"{number} {unit}".rstrip()

    def stated_at(self, source: str, key: tuple[str, str]) -> str:
        """The lines of a source that state a number, as a message names them."""
        text = self.sources.content(source).decode("utf-8")
        if source.endswith(".md"):
            text = _live(text, keep_lines=True)
        lines = sorted({text.count("\n", 0, f.start) + 1 for f in figures(text) if f.key == key})
        return f"line{'s' if len(lines) > 1 else ''} {', '.join(map(str, lines))}"

    def coincidence(
        self, said: str, written: str, sentence: str, stating: dict,
    ) -> tuple[str, set[tuple[str, str]]]:
        """The source a coincidence names and which of the numbers it states the
        sentence holds, once the sentence is found to be there and to hold one."""
        path = self.coincidence_path(written, stating)
        if path.startswith(self.machine.folder + "/"):
            text = self.sources.prose(path)
        else:
            text = self.sources.text(path, "the source")
        if path not in stating:
            raise Problem(
                "coincidence-file", path,
                f"{said} names a coincidence in {path}, which is no source that states it",
            )
        bounded = _occurrences(_blocks(text), sentence)
        if len(bounded) != 1 or not bounded[0]:
            if not bounded:
                why = "is absent from"
            elif len(bounded) > 1:
                why = f"occurs {len(bounded)} times, not once, in"
            else:
                why = "is only part of a sentence, bullet text or cell in"
            raise Problem(
                "coincidence-absent", path,
                f'{said} names as a coincidence the sentence "{sentence}", which {why} {path}',
            )
        keys = {found.key for found in figures(sentence)} & stating[path]
        if not keys:
            raise Problem(
                "coincidence-figure", path,
                f'{said} names as a coincidence the sentence "{sentence}" of {path}, which does not '
                "hold the figure",
            )
        return path, keys

    def verify_figures(self) -> None:
        """No figure of class F stands in the document outside a marker. The
        document is read whole, so that a unit or a range running past a marker is
        seen, and a figure is bound when a marker holds its number. A marker's
        text binds only where it was held against a source or declared: a device
        written other than by its leading name does not."""
        bound = []
        for start, end, _, locator in self.spans:
            if locator == "coincidence":
                continue  # A record document's figure is declared authored, with a reason.
            if locator.startswith("device|"):
                fields = locator.split("|")[1:]
                if fields[0] != fields[-1]:
                    continue
            bound.append((start, end))
        for found in figures(self.output, self.document.endswith(".csv")):
            low, high = found.held
            if any(start <= low and high <= end for start, end in bound):
                continue
            written = " ".join(self.output[found.start:found.end].split())
            self.problems.append((Problem(
                "figure-undeclared", self.template,
                f'the figure "{written}" stands outside a marker at line {self.line(found.start)} of '
                f"{self.document}: bind it to a source or declare it with the authored marker in "
                f"{self.template}",
            ), found.start))

    def restated(self, position: int, kind: str, said: str, places: list, written: str) -> None:
        """One failure of the restatement rule, in the table cell it was typed in or
        at the template line it came from."""
        cell = self.cell_at(position)
        if cell:
            document, lines = cell["file"], []
            where = f"the cell of {cell['file']}, row {cell['row']!r}, column {cell['column']!r}"
        else:
            document, lines = self.template, [self.template_line(position)]
            where = f"{self.template} line {lines[0]}"
        table, row, column = places[0] if places else (None, None, None)
        self.net.append({
            "kind": kind, "document": document, "source": self.machine.tables + f"{table}.yaml",
            "message": f"{where}: {said}", "lines": lines, "command": self.machine.command,
            "table": table, "row": row, "column": column, "figure": written,
            **({"cell": cell} if cell else {}),
        })

    def verify_restatement(self) -> None:
        """No figure a row holds stands outside a marker that substitutes it, and none is
        pinned, anchored or declared authored, unless it is a declared coincidence or a dated reading."""
        held = self.sources.held()
        records = self.document.endswith(".csv")
        standing = figures(self.output, records, integers=True)
        for start, rows in self.excused.items():
            end = next((e for s, e, _, _ in self.spans if s == start), start)
            keys = {figure.key for figure in standing if start <= figure.held[0] and figure.held[1] <= end}
            keys |= {figure.key for figure in figures(self.output[start:end], integers=True)}
            if start in self.anchors:
                keys |= self.anchored_keys(start, end, standing)
            for reference in rows:
                if not self.sources.row_keys(reference) & keys:
                    name, _, identifier = reference.partition(":")
                    self.restated(
                        start, "coincidence-row",
                        f'the coincidence declared on "{self.output[start:end]}" names {reference}, which holds '
                        "no such figure: name a row that holds the number, or remove the declaration",
                        [(name, identifier, None)], self.output[start:end])
        if not held:
            return
        dated = [(start, entry["end"]) for start, entry in self.dated.items()]
        spans = []
        for start, end, source, locator in self.spans:
            if locator.startswith("device|"):
                fields = locator.split("|")[1:]
                if fields[0] != fields[-1]:
                    continue
            spans.append((start, end, locator))

        def excused(start: int, key) -> bool:
            return any(key in self.sources.row_keys(reference) for reference in self.excused.get(start, ()))

        for start in self.anchors:
            end = next((e for s, e, _ in spans if s == start), None)
            if end is None or start in self.dated:
                continue
            for key in sorted(self.anchored_keys(start, end, standing), key=str):
                if key in held and not excused(start, key):
                    self.refuse(start, "anchored-figure", self.output[start:end], held[key])
        for figure in standing:
            places = held.get(figure.key)
            if not places:
                continue
            low, high = figure.held
            if any(start <= low and high <= end for start, end in dated):
                continue
            covering = [(start, locator) for start, end, locator in spans if start <= low and high <= end]
            if any(start in self.anchors for start, _ in covering):
                continue  # Judged above, as the anchor it is.
            if any(excused(start, figure.key) for start, _ in covering):
                continue
            declared = [locator for _, locator in covering if locator.startswith("authored ")]
            if declared:
                if declared[0] == "authored rail" and not self.note:
                    continue
            elif any(locator != "coincidence" and start not in self.pinned for start, locator in covering):
                continue  # Substituted or a name; a pin only holds a typed figure to its source.
            written = " ".join(self.output[figure.start:figure.end].split())
            self.refuse(low, "restated-figure", written, places)

    def anchored_keys(self, start: int, end: int, standing: list[Figure]) -> set:
        """The figures an anchor writes, each with the unit it has where it stands, or,
        where it stands bare, the unit its sentence gives that number."""
        keys = {figure.key for figure in standing
                if start <= figure.held[0] and figure.held[1] <= end and figure.unit is not None}
        if not keys:
            written = _normal(self.output[start:end].strip())
            keys = {figure.key for figure in figures(self.anchors[start]) if figure.number == written}
            keys |= {figure.key for figure in figures(self.output[start:end], integers=True)}
        return keys

    def refuse(self, position: int, kind: str, written: str, places: list) -> None:
        rows = ", ".join(f"{table}:{row} ({column})" for table, row, column in places)
        table, row, column = places[0]
        substitution = f"{{{{row|{table}|{row}|{column}}}}}"
        reference = f"{table}:{row}"
        if kind == "anchored-figure":
            fix = (f"substitute the row, {substitution}, in place of the anchor, or declare the anchor a "
                   f"coincidence, {{{{quote|coincidence|{reference}|...}}}}, or a dated reading, "
                   f"{{{{quote|dated|YYYY-MM-DD|{reference}|...}}}}")
            said = f'the anchored figure "{written}" is one {rows} holds'
        else:
            coincidence = (f"{{{{authored|{written}|REASON|row|{reference}}}}}" if not self.note
                           else f"{{{{coincidence|{written}|{reference}}}}}")
            fix = (f"substitute the row, {substitution}, or declare it a coincidence, {coincidence}, or a dated "
                   f"reading, {{{{dated|YYYY-MM-DD|{reference}|PASSAGE}}}}")
            said = f'"{written}" restates a figure {rows} holds'
        self.restated(position, kind, f"{said}: {fix}", places, written)

    def marker_pending(self, marker: str):
        """A pending mark written in a template or a text cell: what is awaited and where it is read, and
        the node of the work that will settle it, rendered as `pending (WORDS; `NODE-ID`)`."""
        parts = marker.split("|")
        if len(parts) != 3:
            raise self.malformed(f"{{{{{marker}}}}} is no marker: a pending mark is {{{{pending|WORDS|NODE-ID}}}}")
        words, node = parts[1].strip(), parts[2].strip()
        place = {}
        source = self.template
        if self.stack:
            table, row, column = self.stack[-1]
            source = self.sources.tables().found[table].path
            place = {"table": table, "row": row, "column": column}
        where = (f"the cell of {source}, row {place['row']!r}, column {place['column']!r}" if place
                 else f"line {self.line_at} of {self.template}")
        if not words:
            raise Problem("pending-words-empty", source,
                          f"the pending mark at {where} says in no words what is awaited, and names "
                          f"{node or 'no node'}", node=node or None, **place)
        if not node:
            raise Problem("pending-node-missing", source,
                          f"the pending mark at {where} names no graph node for the work", **place)
        problem = self.sources.mark_problem(node, "the node of the work that will settle the mark")
        if problem is not None:
            kind, said = problem
            raise Problem(kind, source, f"the pending mark at {where}: {said}", node=node, **place)
        return f"pending ({words}; `{node}`)", source, f"pending|{node}"

    def verify_unmarked(self, template: str, source: str, what: str, place: dict) -> None:
        """No wording states a figure pending or not established outside a pending mark: every marker is
        read as a mark or as a substitution and set aside."""
        wording = MARKER.sub(lambda match: re.sub(r"[^\n]", " ", match.group(0)), template)
        for match in UNMARKED_PENDING.finditer(wording):
            line = wording.count("\n", 0, match.start()) + 1
            self.problems.append((Problem(
                "pending-unmarked", source,
                f"{what} states a figure is {match.group(0).lower()} outside a pending mark at line {line}: "
                "write it as {{pending|WORDS|NODE-ID}}, naming what is awaited, where it is read and the node "
                "of the work that will settle it, or say what is known without the word",
                **place), None))

    def verify_beside(self) -> None:
        """No figure stands in the sentence or cell of a pending mark, unless the mark is in a text cell of
        a row whose provenance is an inferred or project-assumption grade with its basis."""
        tables = self.sources.tables()
        for start, end in self.mark_places:
            cell = self.cell_at(start)
            row = tables.found[cell["file"][len(self.machine.tables):-len(".yaml")]].by_id.get(cell["row"]) \
                if cell else None
            if row is not None and Tables.provisional(row, "stated"):
                continue
            low = max([match.end() for match in SENTENCE_END.finditer(self.output, 0, start)] or [0])
            after = SENTENCE_END.search(self.output, end)
            high = after.start() if after else len(self.output)
            around = self.output[low:high]
            for other, stop in self.mark_places:
                if low <= other < high:
                    around = around[:other - low] + " " * (stop - other) + around[stop - low:]
            found = figures(around, records=self.document.endswith(".csv"))
            if found:
                written = " ".join(around[found[0].start:found[0].end].split())
                mark = self.output[start:end]
                node = re.search(r"`([^`]+)`\)$", mark)
                self.problems.append((Problem(
                    "pending-figure", cell["file"] if cell else self.template,
                    f"the figure \"{written}\" stands beside the pending mark {mark!r}: a figure beside a mark "
                    "passes only as a table row whose provenance is the grade inferred or project assumption with "
                    "its basis; end the mark with the figure's value, or state the figure apart from the mark",
                    node=node.group(1) if node else None,
                    **({"table": cell["file"][len(self.machine.tables):-len(".yaml")], "row": cell["row"],
                        "column": cell["column"]} if cell else {})), start))

    def marker_external(self, name: str):
        if figures(name):
            raise self.malformed(f"the external marker holds a figure, {name}, which is no name")
        folder = posixpath.dirname(self.document)
        extension = posixpath.splitext(name)[1][1:].lower()
        if "/" in name or extension in FILE_EXTENSIONS or any(
            [self.sources.occupied(candidate) for candidate in (name, posixpath.join(folder, name))]
        ):
            raise self.malformed(f"the external marker names a path of the repository, {name}: it takes the path marker")
        if name in self.sources.known():
            raise self.malformed(f"the external marker names a known declaration name or symbol, {name}")
        return name, self.template, "external name"

    def cited_ids(self):
        """Each id the document names, as the whole token it stands in, with where
        it starts and whether a line's end cuts it."""
        taken = 0
        found = []
        for match in ID_START.finditer(self.output):
            if match.start() < taken:
                continue
            start = match.start()
            end = ID_BODY.match(self.output, match.end()).end()
            if start and self.output[start - 1].isupper() and not self.sources.reads_as_id(
                self.output[start:end]
            ):
                continue  # A word of capitals that happens to end in a type prefix.
            while start and (self.output[start - 1].isalnum() or self.output[start - 1] in "_-"):
                start -= 1
            taken = end
            found.append((start, taken, False))
        covered = [(start, end) for start, end, _ in found]
        for match in SHORT_ID.finditer(self.output):
            if not any(start <= match.start() < end for start, end in covered):
                found.append((match.start(), match.end(), True))
        for start, end, short in sorted(found):
            yield start, self.output[start:end], short, SPLIT_AFTER.match(self.output, end) is not None

    def verify_ids(self) -> None:
        """Every node id the document names resolves to an active node, a bare .Cn after an id included."""
        parent = None
        cited: dict[tuple[str, bool], list[int]] = {}
        for start, token, short, split in self.cited_ids():
            if short:
                if not parent:
                    continue
                token = parent + token
            else:
                parent = token.split(".")[0]
            cited.setdefault((token, split), []).append(start)
        for (identifier, split), positions in cited.items():
            try:
                if split:
                    raise Problem(
                        "node-unresolved", identifier,
                        f"the cited node id {identifier} does not resolve: it is split across a line break",
                    )
                status = self.sources.node(identifier).get("status")
                if status != "active":
                    path = self.sources.node_path(identifier)
                    raise Problem(
                        "node-inactive", identifier,
                        f"the cited node id {identifier} is not active: {path} gives its status as {status}",
                    )
            except Problem as problem:
                self.problems.extend((problem, position) for position in positions)

    def verify_sections(self) -> None:
        """Every cited section of the declared configuration is written with its marker."""
        cited_section = re.compile(
            re.escape(posixpath.basename(self.machine.reference)) + CITED_SECTION
        )
        marked = {span[0] for span in self.spans if span[3].startswith((SECTION, "section|"))}
        for match in cited_section.finditer(self.output):
            position = match.end()
            while position in marked:
                end = next(span[1] for span in self.spans if span[0] == position)
                chained = CHAINED_SECTION.match(self.output, end)
                if chained is None:
                    break
                position = chained.end()
            else:
                cited = " ".join(self.output[position:position + 50].split())
                self.problems.append((
                    self.malformed(f'it cites "§ {cited}" of {self.machine.reference} without a section marker'),
                    position,
                ))


def render_all(sources: Sources) -> list[Renderer]:
    """The note templates, which render first and which the record documents may anchor
    into, then the record documents."""
    enumeration = None
    rendered = [sources.note(path) for path in sorted(sources.note_templates())]
    for document in sources.machine.documents:
        renderer = Renderer(sources, document, enumeration).render()
        if document == sources.machine.enumeration:
            enumeration = renderer.output
        rendered.append(renderer)
    return rendered


def _add_once(errors: list[dict], found: list[dict]) -> None:
    for error in found:
        if error not in errors:
            errors.append(error)


def differences(committed: str, renderer: Renderer) -> list[dict]:
    """Where the committed text parts from the rendered one, and what each difference was drawn from.

    A difference that falls in a substituted value names that value's source;
    one in the authored wording names the template.
    """
    new = renderer.output
    old_lines, new_lines = committed.splitlines(True), new.splitlines(True)
    offsets = [0]
    for line in new_lines:
        offsets.append(offsets[-1] + len(line))
    found: list[dict] = []
    seen = set()
    outer = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in outer.get_opcodes():
        if tag == "equal":
            continue
        old = re.findall(r"\w+|\W", "".join(old_lines[i1:i2]))
        fresh = re.findall(r"\w+|\W", "".join(new_lines[j1:j2]))
        starts = [offsets[j1]]
        for token in fresh:
            starts.append(starts[-1] + len(token))
        inner = difflib.SequenceMatcher(None, old, fresh, autojunk=False)
        for what, a1, a2, b1, b2 in inner.get_opcodes():
            if what == "equal":
                continue
            start, end = starts[b1], starts[b2]
            if start < end:
                touched = [span for span in renderer.spans + renderer.regions if span[0] < end and start < span[1]]
            else:
                touched = [span for span in renderer.spans + renderer.regions if span[0] <= start <= span[1]]
            drawn = [(span[2], span[3]) for span in touched] or [(renderer.template, "authored wording")]
            line = new.count("\n", 0, start) + 1
            for source, locator in drawn:
                if (line, source, locator) in seen:
                    continue
                seen.add((line, source, locator))
                found.append({
                    "line": line,
                    "source": source,
                    "locator": locator,
                    "committed": "".join(old[max(a1 - 6, 0):a2 + 6]),
                    "regenerated": "".join(fresh[max(b1 - 6, 0):b2 + 6]),
                })
    return found


def note_errors(sources: Sources) -> list[dict]:
    """The restatement rule over every note that has no template and that the register
    does not declare, which is read as a file."""
    machine = sources.machine
    errors: list[dict] = []
    try:
        held = sources.held()
        exempt = sources.register()
        templated = sources.note_templates()
        paths = [path for path in sources.notes_on_file() if path not in exempt and path not in templated]
    except Problem:
        return errors  # What cannot be read is reported where it is read.
    for path in paths:
        try:
            text = sources.content(path).decode("utf-8")
        except (OSError, UnicodeDecodeError) as error:
            errors.append({
                "kind": "source-unreadable", "document": path, "source": path,
                "message": f"the note {path} cannot be read ({type(error).__name__})",
                "lines": [], "command": machine.command,
            })
            continue
        for figure in figures(text, integers=True):
            places = held.get(figure.key)
            if not places:
                continue
            line = text.count("\n", 0, figure.start) + 1
            written = " ".join(text[figure.start:figure.end].split())
            table, row, column = places[0]
            rows = ", ".join(f"{t}:{r} ({c})" for t, r, c in places)
            fix = (f"make the note a template, {machine.template(path)}, and substitute the row, "
                   f"{{{{row|{table}|{row}|{column}}}}}, or declare it a coincidence or a dated reading there, "
                   f"or declare the note in {machine.register}")
            if posixpath.dirname(path) != machine.folder:
                fix = (f"remove the figure or write one no row holds (a note below the machine's folder has no "
                       f"template), or declare the note in {machine.register}")
            errors.append({
                "kind": "restated-figure", "document": path, "source": machine.tables + table + ".yaml",
                "message": f'{path} line {line}: "{written}" restates a figure {rows} holds: {fix}',
                "lines": [line], "command": machine.command,
                "table": table, "row": row, "column": column, "figure": written,
            })
    return errors


def run(root: str, write: bool, folder: str = DEFAULT_MACHINE) -> dict:
    """Render every document and compare it with the committed one, writing it when asked.

    Nothing is written when any source fails, so a regeneration never leaves
    some documents new and others old.
    """
    return _compare(Sources(root, Machine(folder)), write)


def _compare(sources: Sources, write: bool) -> dict:
    """The report of `run` over sources that remember what it consulted."""
    machine = sources.machine
    rendered = render_all(sources)
    failed = any(renderer.problems or renderer.net for renderer in rendered)
    report = {"verdict": "pass", "command": machine.command, "documents": [],
              "errors": table_errors(sources) + note_errors(sources)}
    failed = failed or bool(report["errors"])
    pending = []
    bounds = bound_errors(sources, rendered)
    report["errors"] += bounds
    failed = failed or bool(bounds)
    for renderer in rendered:
        entry = {"document": renderer.document, "template": renderer.template, "status": "current",
                 "differences": [], "command": machine.command}
        report["documents"].append(entry)
        report["errors"].extend(renderer.failures())
        _add_once(report["errors"], renderer.net)
        if renderer.problems or renderer.net:
            entry["status"] = "error"
            continue
        committed = None
        try:
            committed = sources.content(renderer.document)
        except FileNotFoundError:
            pass
        except OSError as error:
            report["errors"].append({
                "kind": "source-unreadable", "document": renderer.document, "source": renderer.document,
                "message": f"the committed document {renderer.document} cannot be read "
                           f"({error.strerror or error})",
                "lines": [], "command": machine.command,
            })
            entry["status"] = "error"
            failed = True
            continue
        fresh = renderer.output.encode("utf-8")
        if committed == fresh:
            continue
        if committed is None:
            entry["status"] = "missing"
            entry["differences"] = [{
                "line": 1, "source": renderer.template, "locator": "the whole document",
                "committed": "", "regenerated": "",
            }]
        else:
            entry["status"] = "differs"
            entry["differences"] = differences(committed.decode("utf-8", "replace"), renderer)
        pending.append((entry, sources.full(renderer.document), fresh))
    if write and not failed:
        for entry, path, fresh in pending:
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as handle:
                    handle.write(fresh)
                entry["status"] = "written"
            except OSError as error:
                entry["status"] = "error"
                failed = True
                report["errors"].append({
                    "kind": "document-unwritable", "document": entry["document"],
                    "source": entry["document"],
                    "message": f"the document {entry['document']} cannot be written "
                               f"({error.strerror or error})",
                    "lines": [], "command": machine.command,
                })
    if failed or (pending and not write):
        report["verdict"] = "fail"
    return report


def bound_errors(sources: Sources, rendered: list["Renderer"]) -> list[dict]:
    """Each bound that no longer holds, naming the figure, the bound, every line whose judgement marker names the
    figure and every stepped lookup read on it."""
    try:
        tables = sources.tables()
    except Problem:
        return []
    errors = []
    for broken in tables.broken:
        place = (broken["table"], broken["row"], broken["column"])
        judgements = [{"document": renderer.template, "line": line}
                      for renderer in rendered for named, line in renderer.judgements if named == place]
        judgements = [entry for number, entry in enumerate(judgements) if entry not in judgements[:number]]
        lookups = [":".join(cell) for cell, reference in tables.lookups if tuple(str(reference).split(":")) == place]
        lookups += [f'"{figure}" at {renderer.template} line {line}'
                    for renderer in rendered for named, figure, line in renderer.worked_lookups if named == place]
        path = tables.found[broken["table"]].path
        message = (f"the table {path}, row {broken['row']!r}, column {broken['column']!r}: the figure "
                   f"{broken['figure']}, {broken['value']}, is bounded {broken['bound']} ({broken['against']}), "
                   "and the bound no longer holds")
        if judgements:
            message += "; the judgements that rest on it, at " + ", ".join(
                f"{entry['document']} line {entry['line']}" for entry in judgements) + ", are to be read again"
        else:
            message += "; no judgement marker names it"
        if lookups:
            message += "; the stepped lookups read on it have left their step: " + ", ".join(lookups)
        message += ": correct the figure or the bound, and the judgement that rests on it"
        errors.append({"kind": "bound-broken", "document": path, "source": path, "message": message, "lines": [],
                       "command": sources.machine.command, "table": broken["table"], "row": broken["row"],
                       "column": broken["column"], "figure": broken["figure"], "bound": broken["bound"],
                       "judgements": judgements, "lookups": lookups})
    return errors


def table_errors(sources: Sources) -> list[dict]:
    """Each failure of the table form, once, as the report holds it: the failure
    is the table's, not any one document's."""
    try:
        problems = sources.tables().problems
    except Problem as problem:
        problems = [problem]
    return [
        {"kind": problem.kind, "document": problem.source, "source": problem.source,
         "message": problem.message, "lines": [], "command": sources.machine.command,
         **({"table": problem.table, "row": problem.row, "column": problem.column} if problem.table else {}),
         **({"node": problem.node} if problem.node else {})}
        for problem in problems
    ]


def authored(root: str, folder: str = DEFAULT_MACHINE) -> dict:
    """Every figure each document declares authored, with its reason and line, and
    what failed in the documents, which a reader of the list must see."""
    sources = Sources(root, Machine(folder))
    report = {"verdict": "pass", "command": Machine(folder).command, "documents": [],
              "errors": table_errors(sources)}
    rendered = render_all(sources)
    report["errors"] += note_errors(sources) + bound_errors(sources, rendered)
    for renderer in rendered:
        if renderer.note:
            report["errors"].extend(renderer.failures())
            _add_once(report["errors"], renderer.net)
            continue
        listed = [
            {"line": renderer.line(start), "figure": renderer.output[start:end],
             "reason": locator.removeprefix("authored "),
             "coincidences": [{"file": file, "sentence": sentence}
                              for file, sentence in renderer.coincidences[start]]}
            for start, end, _, locator in renderer.spans if locator.startswith("authored ")
        ] if renderer.output is not None else []
        report["documents"].append({"document": renderer.document, "authored": listed})
        report["errors"].extend(renderer.failures())
        _add_once(report["errors"], renderer.net)
    if report["errors"]:
        report["verdict"] = "fail"
    return report


def authored_text(report: dict) -> str:
    lines = []
    for entry in report["documents"]:
        lines.append(f"{entry['document']}: {len(entry['authored'])} figure(s) declared authored")
        for item in entry["authored"]:
            lines.append(f"    line {item['line']}: {item['figure']} ({item['reason']})")
            lines += [f"        coincides with {named['file']}: \"{named['sentence']}\""
                      for named in item["coincidences"]]
    if report["errors"]:
        lines.append(as_text("check", {**report, "documents": []}))
    return "\n".join(lines)


def figure_report(root: str, folder: str = DEFAULT_MACHINE) -> dict:
    """For a reviewer: the figures each note template, dated record and generated note
    leaves outside a marker, with the rows that hold them verbatim, and every dated reading.
    Nothing here is a failure of the check; only a source that cannot be read is."""
    sources = Sources(root, Machine(folder))
    machine = sources.machine
    report = {"verdict": "pass", "command": machine.command, "files": [], "dated_readings": [], "computed": [],
              "errors": table_errors(sources)}
    try:
        rendered = render_all(sources)
        held = sources.held()
        exempt = sources.register()
        tables = sources.tables()
    except Problem as problem:
        report["errors"].append({"kind": problem.kind, "document": problem.source, "source": problem.source,
                                 "message": problem.message, "lines": [], "command": machine.command})
        report["verdict"] = "fail"
        return report

    def entry(figure: Figure, text: str, line: int) -> dict:
        return {"line": line, "figure": " ".join(text[figure.start:figure.end].split()),
                "rows": [f"{table}:{row}" for table, row, _ in held.get(figure.key, ())]}

    def outside(figure: Figure) -> bool:
        # A parted whole number reads as a figure whether or not a row holds it.
        return figure.unit is not None or figure.grouped or figure.key in held

    for renderer in rendered:
        report["errors"].extend(renderer.failures())
        if renderer.output is None:
            continue
        report["dated_readings"] += [
            {"file": renderer.template, "line": reading["line"], "date": reading["date"],
             "rows": reading["rows"], "passage": reading["passage"],
             **({"cell": reading["cell"]} if "cell" in reading else {})}
            for _, reading in sorted(renderer.dated.items())
        ]
        if not renderer.note:
            continue
        text = renderer.output
        marked = [(start, end) for start, end, _, _ in renderer.spans]
        marked += [(start, reading["end"]) for start, reading in renderer.dated.items()]
        listed, substituted = [], []
        for figure in figures(text, integers=True):
            low, high = figure.held
            if not any(start <= low and high <= end for start, end in marked):
                if outside(figure):
                    cell = renderer.cell_at(low)
                    listed.append({**entry(figure, text, renderer.template_line(figure.start)),
                                   **({"cell": cell} if cell else {})})
                continue
            for start, end, source, locator in renderer.spans:
                if start <= low and high <= end and source.startswith(machine.tables) and start not in renderer.anchors:
                    named = re.match(r'row "(.*)", column', locator)
                    table = posixpath.basename(source).removesuffix(".yaml")
                    substituted.append({"line": renderer.template_line(figure.start),
                                        "figure": " ".join(text[figure.start:figure.end].split()),
                                        "rows": [f"{table}:{named.group(1)}"] if named else [table]})
        report["files"].append({"file": renderer.template, "note": renderer.document, "kind": "note template",
                                "figures": listed, "substituted": substituted})
    report["errors"] += bound_errors(sources, rendered)
    for place in tables.computed_places():
        result = tables.results.get(place)
        if isinstance(result, Computed) and result.state != NONE_WORD:
            report["computed"].append({
                "figure": ":".join(place), "rendered": result.text,
                "grade": "pending" if result.state == "pending" else result.grade, "inputs": result.inputs})
    for path, (kind, tool) in sorted(exempt.items()):
        try:
            text = sources.said(path)
        except (OSError, UnicodeDecodeError) as error:
            report["errors"].append({
                "kind": "source-unreadable", "document": path, "source": path,
                "message": f"the note {path} cannot be read ({type(error).__name__})",
                "lines": [], "command": machine.command})
            continue
        found = {"file": path, "kind": "dated record" if kind == DATED_RECORD else "generated note"}
        if kind == GENERATED_NOTE:
            found["tool"] = tool
        found["figures"] = [entry(figure, text, text.count("\n", 0, figure.start) + 1)
                            for figure in figures(text, integers=True) if outside(figure)]
        report["files"].append(found)
    if report["errors"]:
        report["verdict"] = "fail"
    return report


def _in_cell(item: dict) -> str:
    cell = item.get("cell")
    return f"  in the cell of {cell['file']}, row {cell['row']!r}, column {cell['column']!r}" if cell else ""


def figure_report_text(report: dict) -> str:
    lines = []
    for found in report["files"]:
        tool = f", written by {found['tool']}" if "tool" in found else ""
        lines.append(f"{found['file']} ({found['kind']}{tool}): {len(found['figures'])} figure(s) outside a marker")
        for item in found["figures"]:
            held = f"  held by {', '.join(item['rows'])}" if item["rows"] else ""
            lines.append(f"    line {item['line']}: {item['figure']}{held}{_in_cell(item)}")
        for item in found.get("substituted", ()):
            lines.append(f"    line {item['line']}: {item['figure']} substituted from {', '.join(item['rows'])}")
    for reading in report["dated_readings"]:
        lines.append(f"dated reading of {reading['date']} at {reading['file']} line {reading['line']}, against "
                     f"{', '.join(reading['rows'])}: {' '.join(reading['passage'].split())!r}{_in_cell(reading)}")
    for item in report.get("computed", ()):
        lines.append(f"computed figure {item['figure']}: {item['rendered']}, {item['grade']}, from "
                     f"{', '.join(item['inputs']) or 'no input'}")
    if not report["files"] and not report["dated_readings"] and not report.get("computed"):
        lines.append("No note template, dated record, generated note or dated reading.")
    if report["errors"]:
        lines.append(as_text("check", {**report, "documents": []}))
    return "\n".join(lines)


def reads(root: str, folder: str = DEFAULT_MACHINE) -> tuple[list[str], dict]:
    """Every file and folder the check's verdict depends on, a folder ending in a slash,
    and the report.

    It is what the check itself consults, run here over the same sources: the
    files whose content it reads and the paths whose existence it asks after.
    The listing is whole only when the report holds no error: a source that
    fails may hide what would have been consulted after it, or a cited path may
    be gone.
    """
    sources = Sources(root, Machine(folder))
    compared = _compare(sources, write=False)
    report = {"verdict": "fail" if compared["errors"] else "pass", "command": compared["command"],
              "documents": [], "errors": compared["errors"]}
    machine = sources.machine
    listed = sources.consulted | set(machine.documents) | set(sources.note_templates().values()) | {
        # The program, its tests and the tests over the real machine record, and what selects the check though no marker
        # may draw on it: a new template, the configuration, the register and the part record.
        machine.templates, GENERATOR, TESTS, RECORD_TESTS, machine.reference, machine.part_record,
        PARAMETER_FOLDER, machine.register,
    }
    return sorted(listed), report


def as_text(action: str, report: dict) -> str:
    lines = []
    for error in report["errors"]:
        lines.append(f"ERROR [{error['kind']}] {error['document']}")
        lines.append(f"    source: {error['source']}")
        if error["lines"]:
            lines.append(f"    relied on at line(s): {', '.join(str(line) for line in error['lines'])}")
        lines.append(f"    {error['message']}")
        lines.append(f"    once the source is put right, regenerate with: {error['command']}")
    for entry in report["documents"]:
        if entry["status"] in ("current", "error"):
            continue
        said = {"differs": "DIFFERS from regenerated output", "missing": "is MISSING",
                "written": "was REGENERATED"}[entry["status"]]
        lines.append(f"{entry['document']} {said}")
        lines.append(f"    template: {entry['template']}")
        for difference in entry["differences"]:
            lines.append(f"    line {difference['line']}: from {difference['source']} ({difference['locator']})")
            if entry["status"] != "missing":
                lines.append(f"        was:         {difference['committed']!r}")
                lines.append(f"        regenerated: {difference['regenerated']!r}")
        lines.append(f"    regenerate with: {entry['command']}")
    if action == "check":
        if report["verdict"] == "pass":
            lines.append(f"PASSED: {len(report['documents'])} document(s) match regenerated output.")
        else:
            lines.append(f"FAILED: the component documents do not match their sources. Regenerate with: {report['command']}")
    else:
        if report["verdict"] == "pass":
            written = sum(entry["status"] == "written" for entry in report["documents"])
            lines.append(f"PASSED: {written} of {len(report['documents'])} document(s) regenerated; the rest were current.")
        elif any(entry["status"] == "written" for entry in report["documents"]):
            lines.append(f"FAILED: not every document could be regenerated. Run again: {report['command']}")
        else:
            lines.append(f"FAILED: nothing was written. Put the sources right, then run: {report['command']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        epilog="A known declaration name or firmware symbol in a template's own wording is "
               "refused, backticked or not; a backticked name that is not known is refused as "
               "unresolved when it is words joined by hyphens or underscores in one case, or a "
               "word of mixed case holding an underscore or followed by (). Other backticked "
               "words of mixed case are not detected unless known. An unbackticked name that "
               "is not known cannot be detected.",
    )
    parser.add_argument("action", choices=("regenerate", "check", "reads", "authored"))
    parser.add_argument("--root", default=os.getcwd(), help="the repository root (default: here)")
    parser.add_argument("--machine", default=DEFAULT_MACHINE,
                        help="the machine record's folder, from the repository root (default: %(default)s)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--report", action="store_true",
                        help="with regenerate or check: print the figures the note templates, dated records and "
                             "generated notes leave outside a marker, and every dated reading; writes nothing")
    arguments = parser.parse_args(argv)
    if arguments.report and arguments.action not in ("regenerate", "check"):
        parser.error("--report goes with regenerate or check")
    if arguments.report:
        report = figure_report(arguments.root, arguments.machine)
        print(json.dumps(report, indent=2) if arguments.format == "json" else figure_report_text(report))
    elif arguments.action == "reads":
        listed, report = reads(arguments.root, arguments.machine)
        # A listing that cannot be whole is not printed: a part of it must not be
        # read as the whole.
        if arguments.format == "json":
            print(json.dumps(report if report["errors"] else {**report, "reads": listed}, indent=2))
        elif report["errors"]:
            print(as_text("check", report), file=sys.stderr)
        else:
            print("\n".join(listed))
    elif arguments.action == "authored":
        report = authored(arguments.root, arguments.machine)
        print(json.dumps(report, indent=2) if arguments.format == "json" else authored_text(report))
    else:
        report = run(arguments.root, write=arguments.action == "regenerate", folder=arguments.machine)
        print(json.dumps(report, indent=2) if arguments.format == "json" else as_text(arguments.action, report))
    for message in sorted({e["message"] for e in report["errors"] if e["kind"] == "tool-missing"})[:1]:
        print(f"{MISSING_TOOL} {message}", file=sys.stderr)
    return 0 if report["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
