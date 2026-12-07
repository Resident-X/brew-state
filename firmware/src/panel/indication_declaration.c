/*
 * Reading the indication table into the record behind indication_declaration.h,
 * holding it whole, one to one with the conditions and distinct, and answering
 * what the panel shows for a set of active conditions.
 *
 * It is compiled outside src/control for the reason the other declaration
 * loaders are: reading a declaration reaches the standard library's number
 * conversion and through it errno, which is a different symbol on a host and
 * on the target, and the control logic is required to be byte-identical across
 * the two.
 *
 * This is the one parser of the table and it runs every check. Every build that
 * embeds the table compiles it for the host and runs it on the table before
 * anything is compiled (tools/check_indication_table.py), the host test loads
 * the declaration the target carries through it, and the target loads the same
 * bytes through it before its control path starts; a second checker
 * would sooner or later accept a slightly different table than the one the
 * machine runs.
 *
 * Nothing here says how any condition is shown. The loader knows the words
 * the table is written in and what makes a table admissible; every key,
 * timing, sound and dial behaviour comes out of the table.
 *
 * The table is assembled aside and copied out only once all of it is admitted,
 * so a refusal leaves the caller with what it had.
 */
#include "indication_declaration.h"

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* The longest figure a line may carry, terminator included. */
#define FIGURE_TEXT_MAX 32

/* The longest any timing may be, in milliseconds: a minute. */
#define TIMING_HIGH_MS 60000L

/* The most beeps a sound may play before it ends or repeats. */
#define BEEPS_HIGH 16L

/* The highest rank an entry may hold. */
#define RANK_HIGH 1000L

static const char *const ORIGIN_WORDS[] = PLANT_ORIGIN_KIND_WORDS;
static const char *const CONDITION_WORDS[] = INDICATION_CONDITION_WORDS;
static const char *const KEY_WORDS[] = INDICATION_KEY_WORDS;
static const char *const CLASS_WORDS[] = INDICATION_CLASS_WORDS;
static const char *const SOUND_WORDS[] = INDICATION_SOUND_WORDS;
static const char *const REPEAT_WORDS[] = INDICATION_REPEAT_WORDS;
static const char *const DIALS_WORDS[] = INDICATION_DIALS_WORDS;

#define COUNT_OF(array) (sizeof(array) / sizeof((array)[0]))

_Static_assert(COUNT_OF(ORIGIN_WORDS) == (size_t)PLANT_ORIGIN_KIND_COUNT,
               "every origin kind declares a word");
_Static_assert(COUNT_OF(CONDITION_WORDS) == (size_t)INDICATION_CONDITION_COUNT,
               "every condition declares a word, and no word belongs to no condition");
_Static_assert(COUNT_OF(KEY_WORDS) == (size_t)INDICATION_KEY_COUNT,
               "every key declares a word, and no word belongs to no key");
_Static_assert(COUNT_OF(CLASS_WORDS) == (size_t)INDICATION_CLASS_COUNT,
               "every class declares a word, and no word belongs to no class");
_Static_assert(COUNT_OF(SOUND_WORDS) == (size_t)INDICATION_SOUND_COUNT,
               "every sound declares a word, and no word belongs to no sound");
_Static_assert(COUNT_OF(REPEAT_WORDS) == (size_t)INDICATION_REPEAT_COUNT,
               "every repeat declares a word, and no word belongs to no repeat");
_Static_assert(COUNT_OF(DIALS_WORDS) == (size_t)INDICATION_DIALS_COUNT,
               "every dial behaviour declares a word, and no word belongs to none");
_Static_assert((size_t)INDICATION_KEY_COUNT < 32u, "every key has a bit of its own");

/* The fields of a rhythm, of a sound and of an entry, in the order checked. */
typedef enum { RHYTHM_ON = 0, RHYTHM_OFF, RHYTHM_FIELD_COUNT } rhythm_field_t;
static const char *const RHYTHM_FIELDS[] = {"on", "off"};
_Static_assert(COUNT_OF(RHYTHM_FIELDS) == (size_t)RHYTHM_FIELD_COUNT, "rhythm fields");

typedef enum {
    SOUND_BEEPS = 0,
    SOUND_ON,
    SOUND_OFF,
    SOUND_REPEAT,
    SOUND_FIELD_COUNT
} sound_field_t;
static const char *const SOUND_FIELDS[] = {"beeps", "on", "off", "repeat"};
_Static_assert(COUNT_OF(SOUND_FIELDS) == (size_t)SOUND_FIELD_COUNT, "sound fields");

typedef enum {
    ENTRY_RANK = 0,
    ENTRY_CLASS,
    ENTRY_KEYS,
    ENTRY_RHYTHM,
    ENTRY_SOUND,
    ENTRY_DIALS,
    ENTRY_FIELD_COUNT
} entry_field_t;
static const char *const ENTRY_FIELDS[] = {"rank", "class", "keys", "rhythm", "sound", "dials"};
_Static_assert(COUNT_OF(ENTRY_FIELDS) == (size_t)ENTRY_FIELD_COUNT, "entry fields");

#define TIMING_UNIT "ms"
#define BEEPS_UNIT "beeps"

/* Everything read so far, before the whole is known to be admissible. */
typedef struct {
    indication_table_t table;
    bool rhythm_given[INDICATION_RHYTHM_MAX][RHYTHM_FIELD_COUNT];
    bool sound_given[INDICATION_SOUND_COUNT][SOUND_FIELD_COUNT];
    bool entry_given[INDICATION_CONDITION_COUNT][ENTRY_FIELD_COUNT];
    /* The rhythm and sound each entry names, resolved once all are read. */
    char entry_rhythm[INDICATION_CONDITION_COUNT][INDICATION_NAME_MAX];
    char entry_sound[INDICATION_CONDITION_COUNT][INDICATION_NAME_MAX];
    uint32_t entry_line[INDICATION_CONDITION_COUNT][ENTRY_FIELD_COUNT];
} staging_t;

static bool is_blank(char c)
{
    return c == ' ' || c == '\t' || c == '\r' || c == '\v' || c == '\f';
}

static void trim(const char **begin, const char **end)
{
    while (*begin < *end && is_blank(**begin)) {
        (*begin)++;
    }
    while (*end > *begin && is_blank(*(*end - 1))) {
        (*end)--;
    }
}

static bool spans_word(const char *begin, const char *end, const char *word)
{
    const size_t length = (size_t)(end - begin);
    return strlen(word) == length && memcmp(word, begin, length) == 0;
}

/* The index of [begin, end) among `count` words, or `count` when it is none. */
static size_t word_index(const char *begin, const char *end, const char *const *words,
                         size_t count)
{
    size_t at = 0u;
    while (at < count && !spans_word(begin, end, words[at])) {
        at++;
    }
    return at;
}

static void copy_name(char *into, size_t size, const char *from, size_t length)
{
    size_t copied = length;
    if (copied > size - 1u) {
        copied = size - 1u;
    }
    if (from != NULL && copied > 0u) {
        memcpy(into, from, copied);
    }
    into[copied] = '\0';
}

static bool report(indication_declaration_error_t *error, indication_declaration_fault_t fault,
                   uint32_t line, const char *name, size_t name_length, const char *other,
                   size_t other_length)
{
    error->fault = fault;
    error->line = line;
    copy_name(error->name, sizeof(error->name), name, name_length);
    copy_name(error->other, sizeof(error->other), other, other_length);
    return false;
}

static bool report_words(indication_declaration_error_t *error,
                         indication_declaration_fault_t fault, uint32_t line, const char *name,
                         const char *other)
{
    return report(error, fault, line, name, name == NULL ? 0u : strlen(name), other,
                  other == NULL ? 0u : strlen(other));
}

/*
 * Whether the annotation at [begin, end), which starts with the marker, is a
 * kind from the declared vocabulary followed by an account. What the account
 * says is a review question, not this reader's.
 */
static bool origin_is_admissible(const char *begin, const char *end)
{
    const char *cursor = begin + 1;
    while (cursor < end && is_blank(*cursor)) {
        cursor++;
    }
    const char *kind_end = cursor;
    while (kind_end < end && !is_blank(*kind_end)) {
        kind_end++;
    }
    if (kind_end == cursor ||
        word_index(cursor, kind_end, ORIGIN_WORDS, COUNT_OF(ORIGIN_WORDS)) ==
            COUNT_OF(ORIGIN_WORDS)) {
        return false;
    }
    const char *account_begin = kind_end;
    const char *account_end = end;
    trim(&account_begin, &account_end);
    return account_begin != account_end;
}

/* Read [begin, end) as a whole number, refusing anything after it. */
static bool parse_whole(const char *begin, const char *end, long *value)
{
    char text[FIGURE_TEXT_MAX];
    const size_t length = (size_t)(end - begin);
    if (length == 0u || length >= sizeof(text)) {
        return false;
    }
    memcpy(text, begin, length);
    text[length] = '\0';
    if (text[0] != '-' && (text[0] < '0' || text[0] > '9')) {
        return false;
    }
    errno = 0;
    char *stop = NULL;
    const long read = strtol(text, &stop, 10);
    if (errno != 0 || stop == text || *stop != '\0') {
        return false;
    }
    *value = read;
    return true;
}

/* One line, split into its name's three parts and its value. */
typedef struct {
    uint32_t line;
    const char *name_begin;
    const char *name_end;
    const char *group_begin; /* rhythm, sound or entry */
    const char *group_end;
    const char *what_begin; /* the rhythm, sound or condition */
    const char *what_end;
    const char *field_begin;
    const char *field_end;
    const char *value_begin;
    const char *value_end;
} line_t;

/*
 * Read a figure line's value: a whole number, its unit, and an origin.
 * Refuses naming the line's field.
 */
static bool read_figure(const line_t *line, const char *unit, long low, long high, uint32_t *value,
                        indication_declaration_error_t *error)
{
    const size_t name_length = (size_t)(line->name_end - line->name_begin);
    const char *origin = line->value_begin;
    while (origin < line->value_end && *origin != PLANT_ORIGIN_MARKER) {
        origin++;
    }
    if (origin == line->value_end || !origin_is_admissible(origin, line->value_end)) {
        return report(error, INDICATION_DECLARATION_ORIGIN, line->line, line->name_begin,
                      name_length, NULL, 0u);
    }

    const char *figure_begin = line->value_begin;
    const char *figure_end = origin;
    trim(&figure_begin, &figure_end);
    if (figure_begin == figure_end) {
        return report(error, INDICATION_DECLARATION_NOT_WHOLE, line->line, line->name_begin,
                      name_length, NULL, 0u);
    }

    const char *unit_begin = figure_end;
    while (unit_begin > figure_begin && !is_blank(*(unit_begin - 1))) {
        unit_begin--;
    }
    const char *number_end = unit_begin;
    while (number_end > figure_begin && is_blank(*(number_end - 1))) {
        number_end--;
    }
    if (number_end == figure_begin || !spans_word(unit_begin, figure_end, unit)) {
        return report(error, INDICATION_DECLARATION_UNIT_MISMATCH, line->line, line->name_begin,
                      name_length, unit_begin, (size_t)(figure_end - unit_begin));
    }

    long figure = 0;
    if (!parse_whole(figure_begin, number_end, &figure)) {
        return report(error, INDICATION_DECLARATION_NOT_WHOLE, line->line, line->name_begin,
                      name_length, figure_begin, (size_t)(number_end - figure_begin));
    }
    if (figure < low || figure > high) {
        return report(error, INDICATION_DECLARATION_OUT_OF_RANGE, line->line, line->name_begin,
                      name_length, NULL, 0u);
    }
    *value = (uint32_t)figure;
    return true;
}

/* Index of a rhythm by name, adding it when it is new. */
static bool rhythm_slot(staging_t *staging, const line_t *line, size_t *slot,
                        indication_declaration_error_t *error)
{
    const size_t length = (size_t)(line->what_end - line->what_begin);
    for (size_t at = 0u; at < staging->table.rhythm_count; at++) {
        if (spans_word(line->what_begin, line->what_end, staging->table.rhythms[at].name)) {
            *slot = at;
            return true;
        }
    }
    if (length >= INDICATION_NAME_MAX) {
        return report(error, INDICATION_DECLARATION_NAME_TOO_LONG, line->line, line->name_begin,
                      (size_t)(line->name_end - line->name_begin), NULL, 0u);
    }
    if (staging->table.rhythm_count == INDICATION_RHYTHM_MAX) {
        return report(error, INDICATION_DECLARATION_TOO_MANY_RHYTHMS, line->line,
                      line->what_begin, length, NULL, 0u);
    }
    *slot = staging->table.rhythm_count++;
    copy_name(staging->table.rhythms[*slot].name, INDICATION_NAME_MAX, line->what_begin,
              length);
    return true;
}

static bool unknown_field(const line_t *line, indication_declaration_error_t *error)
{
    return report(error, INDICATION_DECLARATION_UNKNOWN_FIELD, line->line, line->name_begin,
                  (size_t)(line->name_end - line->name_begin), NULL, 0u);
}

static bool defined_twice(const line_t *line, indication_declaration_error_t *error)
{
    return report(error, INDICATION_DECLARATION_DEFINED_TWICE, line->line, line->name_begin,
                  (size_t)(line->name_end - line->name_begin), NULL, 0u);
}

static bool read_rhythm_line(staging_t *staging, const line_t *line,
                             indication_declaration_error_t *error)
{
    const size_t field = word_index(line->field_begin, line->field_end, RHYTHM_FIELDS,
                                    COUNT_OF(RHYTHM_FIELDS));
    if (field == COUNT_OF(RHYTHM_FIELDS)) {
        return unknown_field(line, error);
    }
    size_t slot = 0u;
    if (!rhythm_slot(staging, line, &slot, error)) {
        return false;
    }
    if (staging->rhythm_given[slot][field]) {
        return defined_twice(line, error);
    }
    indication_rhythm_t *rhythm = &staging->table.rhythms[slot];
    uint32_t *into = (field == RHYTHM_ON) ? &rhythm->on_ms : &rhythm->off_ms;
    /* A key that is never lit shows nothing, so on is at least a millisecond. */
    if (!read_figure(line, TIMING_UNIT, (field == RHYTHM_ON) ? 1L : 0L, TIMING_HIGH_MS, into,
                     error)) {
        return false;
    }
    staging->rhythm_given[slot][field] = true;
    return true;
}

static bool read_sound_line(staging_t *staging, const line_t *line,
                            indication_declaration_error_t *error)
{
    const size_t sound = word_index(line->what_begin, line->what_end, SOUND_WORDS,
                                    COUNT_OF(SOUND_WORDS));
    const size_t field = word_index(line->field_begin, line->field_end, SOUND_FIELDS,
                                    COUNT_OF(SOUND_FIELDS));
    if (sound == COUNT_OF(SOUND_WORDS) || field == COUNT_OF(SOUND_FIELDS)) {
        return unknown_field(line, error);
    }
    if (staging->sound_given[sound][field]) {
        return defined_twice(line, error);
    }
    indication_sound_t *into = &staging->table.sounds[sound];
    switch ((sound_field_t)field) {
    case SOUND_BEEPS:
        if (!read_figure(line, BEEPS_UNIT, 1L, BEEPS_HIGH, &into->beeps, error)) {
            return false;
        }
        break;
    case SOUND_ON:
        if (!read_figure(line, TIMING_UNIT, 1L, TIMING_HIGH_MS, &into->on_ms, error)) {
            return false;
        }
        break;
    case SOUND_OFF:
        if (!read_figure(line, TIMING_UNIT, 0L, TIMING_HIGH_MS, &into->off_ms, error)) {
            return false;
        }
        break;
    case SOUND_REPEAT:
    default: {
        const size_t repeat = word_index(line->value_begin, line->value_end, REPEAT_WORDS,
                                         COUNT_OF(REPEAT_WORDS));
        if (repeat == COUNT_OF(REPEAT_WORDS)) {
            return report(error, INDICATION_DECLARATION_UNKNOWN_VALUE, line->line,
                          line->name_begin, (size_t)(line->name_end - line->name_begin),
                          line->value_begin, (size_t)(line->value_end - line->value_begin));
        }
        into->repeat = (indication_repeat_t)repeat;
        break;
    }
    }
    staging->sound_given[sound][field] = true;
    return true;
}

/* Read a comma-separated list of keys into a set of bits. */
static bool read_keys(const line_t *line, uint32_t *keys, indication_declaration_error_t *error)
{
    const size_t name_length = (size_t)(line->name_end - line->name_begin);
    uint32_t set = 0u;
    const char *cursor = line->value_begin;
    while (true) {
        const char *item_end = cursor;
        while (item_end < line->value_end && *item_end != ',') {
            item_end++;
        }
        const char *item_begin = cursor;
        const char *item_trimmed_end = item_end;
        trim(&item_begin, &item_trimmed_end);
        const size_t key = word_index(item_begin, item_trimmed_end, KEY_WORDS,
                                      COUNT_OF(KEY_WORDS));
        if (key == COUNT_OF(KEY_WORDS) || (set & (1u << key)) != 0u) {
            return report(error, INDICATION_DECLARATION_UNKNOWN_KEY, line->line,
                          line->name_begin, name_length, item_begin,
                          (size_t)(item_trimmed_end - item_begin));
        }
        set |= 1u << key;
        if (item_end == line->value_end) {
            break;
        }
        cursor = item_end + 1;
    }
    *keys = set;
    return true;
}

static bool read_entry_line(staging_t *staging, const line_t *line,
                            indication_declaration_error_t *error)
{
    const size_t condition = word_index(line->what_begin, line->what_end, CONDITION_WORDS,
                                        COUNT_OF(CONDITION_WORDS));
    if (condition == COUNT_OF(CONDITION_WORDS)) {
        return report(error, INDICATION_DECLARATION_UNKNOWN_CONDITION, line->line,
                      line->what_begin, (size_t)(line->what_end - line->what_begin), NULL, 0u);
    }
    const size_t field = word_index(line->field_begin, line->field_end, ENTRY_FIELDS,
                                    COUNT_OF(ENTRY_FIELDS));
    if (field == COUNT_OF(ENTRY_FIELDS)) {
        return unknown_field(line, error);
    }
    if (staging->entry_given[condition][field]) {
        return report_words(error, INDICATION_DECLARATION_CONDITION_WITH_TWO_ENTRIES, line->line,
                            CONDITION_WORDS[condition], NULL);
    }

    const size_t name_length = (size_t)(line->name_end - line->name_begin);
    const size_t value_length = (size_t)(line->value_end - line->value_begin);
    indication_entry_t *entry = &staging->table.entries[condition];
    switch ((entry_field_t)field) {
    case ENTRY_RANK: {
        long rank = 0;
        if (!parse_whole(line->value_begin, line->value_end, &rank)) {
            return report(error, INDICATION_DECLARATION_NOT_WHOLE, line->line,
                          line->name_begin, name_length, line->value_begin, value_length);
        }
        if (rank < 1L || rank > RANK_HIGH) {
            return report(error, INDICATION_DECLARATION_OUT_OF_RANGE, line->line,
                          line->name_begin, name_length, NULL, 0u);
        }
        entry->rank = (uint32_t)rank;
        break;
    }
    case ENTRY_CLASS: {
        const size_t class_of = word_index(line->value_begin, line->value_end, CLASS_WORDS,
                                           COUNT_OF(CLASS_WORDS));
        if (class_of == COUNT_OF(CLASS_WORDS)) {
            return report(error, INDICATION_DECLARATION_UNKNOWN_CLASS, line->line,
                          line->name_begin, name_length, line->value_begin, value_length);
        }
        entry->class_of = (indication_class_t)class_of;
        break;
    }
    case ENTRY_KEYS:
        if (!read_keys(line, &entry->keys, error)) {
            return false;
        }
        break;
    case ENTRY_RHYTHM:
        if (value_length >= INDICATION_NAME_MAX) {
            return report(error, INDICATION_DECLARATION_NAME_TOO_LONG, line->line,
                          line->name_begin, name_length, NULL, 0u);
        }
        if (value_length == 0u) {
            return report(error, INDICATION_DECLARATION_UNDEFINED_RHYTHM, line->line,
                          line->name_begin, name_length, line->value_begin, value_length);
        }
        copy_name(staging->entry_rhythm[condition], INDICATION_NAME_MAX, line->value_begin,
                  value_length);
        break;
    case ENTRY_SOUND:
        if (value_length >= INDICATION_NAME_MAX) {
            return report(error, INDICATION_DECLARATION_NAME_TOO_LONG, line->line,
                          line->name_begin, name_length, NULL, 0u);
        }
        if (value_length == 0u) {
            return report(error, INDICATION_DECLARATION_UNDEFINED_SOUND, line->line,
                          line->name_begin, name_length, line->value_begin, value_length);
        }
        copy_name(staging->entry_sound[condition], INDICATION_NAME_MAX, line->value_begin,
                  value_length);
        break;
    case ENTRY_DIALS:
    default: {
        const size_t dials = word_index(line->value_begin, line->value_end, DIALS_WORDS,
                                        COUNT_OF(DIALS_WORDS));
        if (dials == COUNT_OF(DIALS_WORDS)) {
            return report(error, INDICATION_DECLARATION_UNKNOWN_VALUE, line->line,
                          line->name_begin, name_length, line->value_begin, value_length);
        }
        entry->dials = (indication_dials_t)dials;
        break;
    }
    }
    staging->entry_given[condition][field] = true;
    staging->entry_line[condition][field] = line->line;
    return true;
}

/* Split a line's name into group.what.field; false when it has no such shape. */
static bool split_name(line_t *line)
{
    const char *first = line->name_begin;
    while (first < line->name_end && *first != '.') {
        first++;
    }
    const char *last = line->name_end;
    while (last > line->name_begin && *(last - 1) != '.') {
        last--;
    }
    if (first == line->name_end || last - 1 <= first) {
        return false;
    }
    line->group_begin = line->name_begin;
    line->group_end = first;
    line->what_begin = first + 1;
    line->what_end = last - 1;
    line->field_begin = last;
    line->field_end = line->name_end;
    return line->group_begin != line->group_end && line->what_begin != line->what_end &&
           line->field_begin != line->field_end;
}

static bool read_line(staging_t *staging, line_t *line, indication_declaration_error_t *error)
{
    if (!split_name(line)) {
        return unknown_field(line, error);
    }
    for (const char *at = line->name_begin; at < line->name_end; at++) {
        if (is_blank(*at)) {
            return report(error, INDICATION_DECLARATION_MALFORMED, line->line, line->name_begin,
                          (size_t)(line->name_end - line->name_begin), NULL, 0u);
        }
    }
    if (spans_word(line->group_begin, line->group_end, "rhythm")) {
        return read_rhythm_line(staging, line, error);
    }
    if (spans_word(line->group_begin, line->group_end, "sound")) {
        return read_sound_line(staging, line, error);
    }
    if (spans_word(line->group_begin, line->group_end, "entry")) {
        return read_entry_line(staging, line, error);
    }
    return unknown_field(line, error);
}

/* Write "<group>.<what>.<field>" into `into` for a missing-field refusal. */
static bool missing(indication_declaration_error_t *error, const char *group, const char *what,
                    const char *field)
{
    char name[INDICATION_FIELD_NAME_MAX];
    (void)snprintf(name, sizeof(name), "%s.%s.%s", group, what, field);
    return report_words(error, INDICATION_DECLARATION_MISSING_FIELD, 0u, name, NULL);
}

/*
 * A sound as the buzzer plays it: `tones` tones of `tone_ms`, `gap_ms` apart,
 * once or repeating. Two sounds are alike when they are heard alike, whatever
 * fields they were declared with.
 */
typedef struct {
    indication_repeat_t repeat;
    uint32_t tones;
    uint32_t tone_ms;
    uint32_t gap_ms;
} heard_t;

/*
 * What is heard of a sound. Beeps with no gap between them run together into
 * one tone, and the gap after the last beep of a sound played once is never
 * heard. A repeating sound starts again one gap after its last beep, so with
 * every gap the same it is one beep and one gap over and over, whatever its
 * count; with no gap it is one unbroken tone, whatever its beeps.
 */
static heard_t heard(const indication_sound_t *sound)
{
    heard_t is = {sound->repeat, sound->beeps, sound->on_ms, sound->off_ms};
    if (sound->repeat == INDICATION_REPEAT_REPEATING) {
        is.tones = 1u;
        if (sound->off_ms == 0u) {
            is.tone_ms = 0u;
        }
        return is;
    }
    if (sound->off_ms == 0u) {
        is.tones = 1u;
        is.tone_ms = sound->beeps * sound->on_ms;
    }
    if (is.tones == 1u) {
        is.gap_ms = 0u;
    }
    return is;
}

static bool sounds_alike(const indication_sound_t *a, const indication_sound_t *b)
{
    const heard_t first = heard(a);
    const heard_t second = heard(b);
    return first.repeat == second.repeat && first.tones == second.tones &&
           first.tone_ms == second.tone_ms && first.gap_ms == second.gap_ms;
}

/*
 * Whether two rhythms look alike on a lit key. A rhythm with no off time is
 * steady whatever its on time, so two steady rhythms look the same.
 */
static bool rhythms_alike(const indication_rhythm_t *a, const indication_rhythm_t *b)
{
    if (a->off_ms == 0u || b->off_ms == 0u) {
        return a->off_ms == b->off_ms;
    }
    return a->on_ms == b->on_ms && a->off_ms == b->off_ms;
}

static bool check_whole(staging_t *staging, indication_declaration_error_t *error)
{
    indication_table_t *table = &staging->table;

    for (size_t sound = 0u; sound < INDICATION_SOUND_COUNT; sound++) {
        for (size_t field = 0u; field < SOUND_FIELD_COUNT; field++) {
            if (!staging->sound_given[sound][field]) {
                return missing(error, "sound", SOUND_WORDS[sound], SOUND_FIELDS[field]);
            }
        }
    }
    for (size_t rhythm = 0u; rhythm < table->rhythm_count; rhythm++) {
        for (size_t field = 0u; field < RHYTHM_FIELD_COUNT; field++) {
            if (!staging->rhythm_given[rhythm][field]) {
                return missing(error, "rhythm", table->rhythms[rhythm].name,
                               RHYTHM_FIELDS[field]);
            }
        }
    }

    for (size_t condition = 0u; condition < INDICATION_CONDITION_COUNT; condition++) {
        bool any = false;
        for (size_t field = 0u; field < ENTRY_FIELD_COUNT; field++) {
            any = any || staging->entry_given[condition][field];
        }
        if (!any) {
            return report_words(error, INDICATION_DECLARATION_CONDITION_WITHOUT_ENTRY, 0u,
                                CONDITION_WORDS[condition], NULL);
        }
        for (size_t field = 0u; field < ENTRY_FIELD_COUNT; field++) {
            if (!staging->entry_given[condition][field]) {
                return missing(error, "entry", CONDITION_WORDS[condition], ENTRY_FIELDS[field]);
            }
        }
    }

    for (size_t condition = 0u; condition < INDICATION_CONDITION_COUNT; condition++) {
        indication_entry_t *entry = &table->entries[condition];
        const char *rhythm_name = staging->entry_rhythm[condition];
        size_t rhythm = 0u;
        while (rhythm < table->rhythm_count &&
               strcmp(table->rhythms[rhythm].name, rhythm_name) != 0) {
            rhythm++;
        }
        if (rhythm == table->rhythm_count) {
            return report_words(error, INDICATION_DECLARATION_UNDEFINED_RHYTHM,
                                staging->entry_line[condition][ENTRY_RHYTHM],
                                CONDITION_WORDS[condition], rhythm_name);
        }
        entry->rhythm = rhythm;

        const char *sound_name = staging->entry_sound[condition];
        if (strcmp(sound_name, INDICATION_SOUND_NONE_WORD) == 0) {
            entry->sounds = false;
            entry->sound = INDICATION_SOUND_READY;
        } else {
            size_t sound = 0u;
            while (sound < INDICATION_SOUND_COUNT && strcmp(SOUND_WORDS[sound], sound_name) != 0) {
                sound++;
            }
            if (sound == INDICATION_SOUND_COUNT) {
                return report_words(error, INDICATION_DECLARATION_UNDEFINED_SOUND,
                                    staging->entry_line[condition][ENTRY_SOUND],
                                    CONDITION_WORDS[condition], sound_name);
            }
            entry->sounds = true;
            entry->sound = (indication_sound_id_t)sound;
        }
    }

    for (size_t a = 0u; a < INDICATION_CONDITION_COUNT; a++) {
        for (size_t b = a + 1u; b < INDICATION_CONDITION_COUNT; b++) {
            if (table->entries[a].rank == table->entries[b].rank) {
                return report_words(error, INDICATION_DECLARATION_RANK_SHARED,
                                    staging->entry_line[b][ENTRY_RANK], CONDITION_WORDS[a],
                                    CONDITION_WORDS[b]);
            }
        }
    }

    for (size_t a = 0u; a < INDICATION_SOUND_COUNT; a++) {
        for (size_t b = a + 1u; b < INDICATION_SOUND_COUNT; b++) {
            if (sounds_alike(&table->sounds[a], &table->sounds[b])) {
                return report_words(error, INDICATION_DECLARATION_SOUNDS_ALIKE, 0u,
                                    SOUND_WORDS[a], SOUND_WORDS[b]);
            }
        }
    }

    const uint32_t all_keys = (1u << (uint32_t)INDICATION_KEY_COUNT) - 1u;
    for (size_t condition = 0u; condition < INDICATION_CONDITION_COUNT; condition++) {
        const indication_entry_t *entry = &table->entries[condition];
        if (entry->keys == all_keys && entry->class_of != INDICATION_CLASS_DISCONNECT) {
            return report_words(error, INDICATION_DECLARATION_ALL_KEYS_OUTSIDE_DISCONNECT,
                                staging->entry_line[condition][ENTRY_KEYS],
                                CONDITION_WORDS[condition], NULL);
        }
    }

    for (size_t a = 0u; a < INDICATION_CONDITION_COUNT; a++) {
        for (size_t b = a + 1u; b < INDICATION_CONDITION_COUNT; b++) {
            const indication_entry_t *first = &table->entries[a];
            const indication_entry_t *second = &table->entries[b];
            if (first->keys == second->keys &&
                rhythms_alike(&table->rhythms[first->rhythm], &table->rhythms[second->rhythm])) {
                return report_words(error, INDICATION_DECLARATION_ENTRIES_ALIKE, 0u,
                                    CONDITION_WORDS[a], CONDITION_WORDS[b]);
            }
        }
    }

    return true;
}

bool indication_declaration_load(const char *text, size_t length, indication_table_t *table,
                                 indication_declaration_error_t *error)
{
    if (error == NULL) {
        return false;
    }
    memset(error, 0, sizeof(*error));
    if (text == NULL || table == NULL) {
        return report(error, INDICATION_DECLARATION_MALFORMED, 0u, NULL, 0u, NULL, 0u);
    }

    static staging_t staging;
    memset(&staging, 0, sizeof(staging));

    const char *cursor = text;
    const char *limit = text + length;
    uint32_t line_number = 0u;
    bool any = false;

    while (cursor < limit) {
        const char *line_begin = cursor;
        const char *line_end = line_begin;
        while (line_end < limit && *line_end != '\n') {
            line_end++;
        }
        cursor = (line_end < limit) ? line_end + 1 : limit;
        line_number++;

        trim(&line_begin, &line_end);
        if (line_begin == line_end || *line_begin == '#') {
            continue;
        }
        any = true;

        const char *separator = line_begin;
        while (separator < line_end && *separator != '=') {
            separator++;
        }
        line_t line;
        memset(&line, 0, sizeof(line));
        line.line = line_number;
        line.name_begin = line_begin;
        line.name_end = separator;
        trim(&line.name_begin, &line.name_end);
        line.value_begin = (separator < line_end) ? separator + 1 : line_end;
        line.value_end = line_end;
        trim(&line.value_begin, &line.value_end);
        if (separator == line_end || line.name_begin == line.name_end ||
            line.value_begin == line.value_end) {
            return report(error, INDICATION_DECLARATION_MALFORMED, line_number, line_begin,
                          (size_t)(line_end - line_begin), NULL, 0u);
        }
        if (!read_line(&staging, &line, error)) {
            return false;
        }
    }

    if (!any) {
        return report(error, INDICATION_DECLARATION_EMPTY, 0u, NULL, 0u, NULL, 0u);
    }
    if (!check_whole(&staging, error)) {
        return false;
    }

    *table = staging.table;
    error->fault = INDICATION_DECLARATION_OK;
    return true;
}

/* What each refusal is called in words, in the order the faults are declared. */
static const char *const FAULT_WORDS[] = {
    "admitted",
    "the table is empty",
    "a line is not `name = value`",
    "a field nothing in the table reads",
    "a field the table reads is missing",
    "a rhythm or sound field is defined twice",
    "an entry names a rhythm the table does not define",
    "an entry names a sound that is not defined",
    "an entry lights a key that is not a key, or one twice",
    "an entry's class is not a class",
    "a value is not one of its words",
    "a figure is not in its unit",
    "a figure is out of range",
    "a figure or rank is not a whole number",
    "a name is longer than the table admits",
    "a figure carries no origin with an account",
    "the table names too many rhythms",
    "an entry names a condition the firmware cannot raise",
    "a condition the firmware can raise has no entry",
    "a condition has more than one entry",
    "two entries share a rank",
    "two sounds are heard alike",
    "two entries light the same keys with the same timings",
    "an entry outside the disconnect class lights every key",
};
_Static_assert(COUNT_OF(FAULT_WORDS) ==
                   (size_t)INDICATION_DECLARATION_ALL_KEYS_OUTSIDE_DISCONNECT + 1u,
               "every refusal is described");

void indication_declaration_describe(const indication_declaration_error_t *error, char *buffer,
                                     size_t size)
{
    if (buffer == NULL || size == 0u) {
        return;
    }
    if (error == NULL || (size_t)error->fault >= COUNT_OF(FAULT_WORDS)) {
        (void)snprintf(buffer, size, "indication table refused for no stated reason");
        return;
    }
    const char *what = FAULT_WORDS[error->fault];
    char where[32] = "";
    if (error->line != 0u) {
        (void)snprintf(where, sizeof(where), " at line %lu", (unsigned long)error->line);
    }
    if (error->other[0] != '\0') {
        (void)snprintf(buffer, size, "indication table refused%s: %s: %s, %s", where, what,
                       error->name, error->other);
    } else if (error->name[0] != '\0') {
        (void)snprintf(buffer, size, "indication table refused%s: %s: %s", where, what,
                       error->name);
    } else {
        (void)snprintf(buffer, size, "indication table refused%s: %s", where, what);
    }
}

bool indication_show(const indication_table_t *table, const bool active[INDICATION_CONDITION_COUNT],
                     indication_showing_t *showing)
{
    if (table == NULL || active == NULL || showing == NULL) {
        return false;
    }
    memset(showing, 0, sizeof(*showing));
    showing->dials = INDICATION_DIALS_REST;

    size_t owner = INDICATION_CONDITION_COUNT;
    for (size_t condition = 0u; condition < INDICATION_CONDITION_COUNT; condition++) {
        if (active[condition] &&
            (owner == INDICATION_CONDITION_COUNT ||
             table->entries[condition].rank > table->entries[owner].rank)) {
            owner = condition;
        }
    }
    if (owner == INDICATION_CONDITION_COUNT) {
        return true;
    }

    const indication_entry_t *entry = &table->entries[owner];
    const indication_rhythm_t *rhythm = &table->rhythms[entry->rhythm];
    showing->shown = true;
    showing->condition = (indication_condition_t)owner;
    showing->keys = entry->keys;
    showing->on_ms = rhythm->on_ms;
    showing->off_ms = rhythm->off_ms;
    showing->sounds = entry->sounds;
    showing->sound_id = entry->sound;
    if (entry->sounds) {
        showing->sound = table->sounds[entry->sound];
    }
    showing->dials = entry->dials;
    return true;
}
